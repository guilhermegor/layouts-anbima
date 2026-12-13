"""Read the ANBIMA position file 5.0 (ISO 20022 ``semt.003.001.04``) into the shared model.

The statement is wrapped in the ``head.001.001.01`` business application header, with ANBIMA's
``BalanceForSubAccountBrazil`` extension. The root element varies between issuers
(``PosicaoAtivosCarteira`` in the ANBIMA XSD, ``GalgoAssBalStmt`` in the Galgo system), so
elements are found by local name, whatever their namespace.

References
----------
ANBIMA, *Manual de Preenchimento — Arquivo de Posição 5.0*, and the XSDs
``semt.003.001.04.xsd``, ``head.001.001.01.xsd`` and ``SchemaBalanceForSubAccountBrazil.xsd``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import ROUND_DOWN, Decimal
from itertools import chain
from operator import attrgetter
import re
from typing import TypeVar
import warnings
from xml.etree.ElementTree import (  # noqa: S405 -- building only; parsing uses defusedxml
    Element,
    SubElement,
    register_namespace,
)

from layouts_anbima._internal.utils.anbima_values import (
    to_cnpj,
    to_date,
    to_decimal,
    to_holder_id,
    to_text,
)
from layouts_anbima._internal.utils.typing import type_checker
from layouts_anbima.portfolio import Portfolio
from layouts_anbima.position import Position


T = TypeVar("T")
STR_REPORT_TAG = "SctiesBalAcctgRpt"
STR_VERSION = "5.0"
STR_LEVEL_1_TABLE = "TABELA NIVEL 1"
STR_POSITION_PRICE_TYPE = "MRKT"
TUPLE_CODE_PRIORITY = ("TICKER", "BVMF", "CETI", "SELC", "CODIGOINTERNO", "CONTRATO BTC")
TUPLE_PORTFOLIO_CNPJ = ("CNPJ", "CNPJTITULAR")
TUPLE_FALSE_BOOLEANS = ("false", "0")
DICT_FILE_TYPES = {"POSICAOCARTEIRA": "carteira", "POSICAOFUNDO": "fundo"}
TUPLE_REPORT_CHILDREN = (
    "Pgntn",
    "StmtGnlDtls",
    "AcctOwnr",
    "SfkpgAcct",
    "AcctSvcr",
    "BalForAcct",
    "SubAcctDtls",
    "AcctBaseCcyTtlAmts",
    "SplmtryData",
)
TUPLE_SUB_ACCOUNT_CHILDREN = ("SfkpgAcct", "ActvtyInd", "BalForSubAcct", "SplmtryData")
DICT_SIDES = {"LONG": "C", "SHRT": "V"}
DICT_SIDES_INVERSE = {str_side: str_code for str_code, str_side in DICT_SIDES.items()}
DICT_NAMESPACES = {
    "anbima": "http://www.anbima.com.br/SchemaPosicaoAtivos",
    "doc": "urn:iso:std:iso:20022:tech:xsd:semt.003.001.04",
    "hdr": "urn:iso:std:iso:20022:tech:xsd:head.001.001.01",
}
TUPLE_POSITION_ORDER = (
    "FinInstrmId",
    "FinInstrmAttrbts",
    "AggtBal",
    "PricDtls",
    "AcctBaseCcyAmts",
)
TUPLE_INSTRUMENT_ORDER = ("ISIN", "OthrId", "Desc")
DICT_CURRENCY = {"Amt": {"Ccy": "BRL"}}
DICT_GROUP_ORDER = {"AggtBal": ("ShrtLngInd", "Qty"), "PricDtls": ("Tp", "Val", "ValTp")}
DICT_ALIASES = {
    "AggtBal/Qty/Qty/Qty/Unit": "AggtBal/Qty/Qty/Qty/FaceAmt",
    "AggtBal/Qty/Qty/Qty/FaceAmt": "AggtBal/Qty/Qty/Qty/Unit",
    "FinInstrmAttrbts/MtrtyDt": "FinInstrmAttrbts/XpryDt",
    "FinInstrmAttrbts/XpryDt": "FinInstrmAttrbts/MtrtyDt",
    "PricDtls/Val/Amt": "PricDtls/Tp/Cd",
    "PricDtls/Tp/Cd": "PricDtls/Val/Amt",
}
STR_OTHER_ID = "OthrId:"
INT_AMOUNT_INTEGER_DIGITS = 13
INT_AMOUNT_DECIMALS = 5


@type_checker
def local_name(str_tag: str) -> str:
    """Return the tag without its ``{namespace}``.

    Parameters
    ----------
    str_tag : str
        Element tag, possibly namespaced.

    Returns
    -------
    str
        The local name.
    """
    return str_tag.rpartition("}")[2]


@type_checker
def is_50(element_root: Element) -> bool:
    """Return whether the document holds at least one 5.0 statement.

    Parameters
    ----------
    element_root : xml.etree.ElementTree.Element
        Document root, whatever its name.

    Returns
    -------
    bool
        ``True`` when a ``SctiesBalAcctgRpt`` element is found.
    """
    return any(
        local_name(element_node.tag) == STR_REPORT_TAG for element_node in element_root.iter()
    )


@type_checker
def read_50(element_root: Element) -> list[Portfolio]:
    """Read every statement (``SctiesBalAcctgRpt``) of a 5.0 file.

    Parameters
    ----------
    element_root : xml.etree.ElementTree.Element
        The document root, whatever its name.

    Returns
    -------
    list of Portfolio
        One portfolio per statement, in file order; the pages of one paginated fund (same
        CNPJ and date, ``Pgntn/PgNb`` 1..n) are merged into one, at the first page's place.

    Raises
    ------
    ValueError
        When the pages of a fund are not 1..n or its last page is not flagged ``LastPgInd``.
    """
    return [
        _merge_pages(list_pages) for list_pages in _group_pages(_read_items(element_root)).values()
    ]


@type_checker
def _reports(element_root: Element) -> list[Element]:
    """Return every statement element of the document, in file order.

    Parameters
    ----------
    element_root : xml.etree.ElementTree.Element
        The document root.

    Returns
    -------
    list of xml.etree.ElementTree.Element
        The ``SctiesBalAcctgRpt`` elements.
    """
    return [
        element_node
        for element_node in element_root.iter()
        if local_name(element_node.tag) == STR_REPORT_TAG
    ]


@type_checker
def _read_items(element_root: Element) -> list[tuple[object, tuple[int, bool | None], Portfolio]]:
    """Read every statement with its page and the key that groups the pages of one fund.

    Parameters
    ----------
    element_root : xml.etree.ElementTree.Element
        The document root.

    Returns
    -------
    list of tuple
        ``(group key, (PgNb, LastPgInd), portfolio)`` in file order.
    """
    return [
        _read_item(element_report, int_index=int_index)
        for int_index, element_report in enumerate(_reports(element_root))
    ]


@type_checker
def _read_item(
    element_report: Element, *, int_index: int
) -> tuple[object, tuple[int, bool | None], Portfolio]:
    """Read one statement; an unpaginated one is a single, complete page.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        A ``SctiesBalAcctgRpt`` element.
    int_index : int
        Position of the statement in the file.

    Returns
    -------
    tuple
        ``(group key, (PgNb, LastPgInd), portfolio)``. Only a statement in a multi-page set
        with a CNPJ is grouped (by CNPJ and date); any other is alone in its group.
    """
    tuple_page = _page(element_report)
    portfolio = _read_report(element_report)
    obj_key = (
        (portfolio.cnpj, portfolio.data_posicao)
        if tuple_page not in {None, (1, True)} and portfolio.cnpj is not None
        else int_index
    )
    return obj_key, tuple_page or (1, True), portfolio


@type_checker
def _group_pages(
    list_items: list[tuple[object, tuple[int, bool | None], Portfolio]],
) -> dict[object, list[tuple[tuple[int, bool | None], Portfolio]]]:
    """Group ``(page, portfolio)`` pairs by their key, keeping the first appearance order.

    Parameters
    ----------
    list_items : list of tuple
        Output of the item reader.

    Returns
    -------
    dict
        Pages by group key.
    """
    dict_groups: dict[object, list[tuple[tuple[int, bool | None], Portfolio]]] = {}
    for obj_key, tuple_page, portfolio in list_items:
        dict_groups.setdefault(obj_key, []).append((tuple_page, portfolio))
    return dict_groups


@type_checker
def _page(element_report: Element) -> tuple[int, bool | None] | None:
    """Return ``(PgNb, LastPgInd)`` of a statement, or ``None`` when it is not paginated.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        A ``SctiesBalAcctgRpt`` element.

    Returns
    -------
    tuple of (int, bool) or None
        ``(PgNb, LastPgInd)``, ``PgNb`` 1 when only the flag is given and the flag ``None``
        when absent; ``None`` when the statement has neither.
    """
    str_number = _text(element_report, str_path="Pgntn/PgNb")
    str_last = _text(element_report, str_path="Pgntn/LastPgInd")
    if str_number is None and str_last is None:
        return None
    return int(str_number or 1), None if str_last is None else str_last in {"true", "1"}


@type_checker
def _merge_pages(list_pages: list[tuple[tuple[int, bool | None], Portfolio]]) -> Portfolio:
    """Merge the pages of one fund into a single portfolio.

    Parameters
    ----------
    list_pages : list of tuple
        ``(page, portfolio)`` pairs of one fund and date, in file order.

    Returns
    -------
    Portfolio
        The first page's header, completed by the first filled value of each header field on
        the other pages, with the positions of every page in page order.

    Raises
    ------
    ValueError
        When the page numbers are not 1..n or only the last page is not flagged ``LastPgInd``.
    """
    list_sorted = sorted(list_pages, key=lambda tuple_item: tuple_item[0][0])
    _check_numbers(list_sorted)
    _check_last(list_sorted)
    return _combine(tuple(portfolio for _, portfolio in list_sorted))


@type_checker
def _check_numbers(list_pages: list[tuple[tuple[int, bool | None], Portfolio]]) -> None:
    """Require the page numbers to be 1..n.

    Parameters
    ----------
    list_pages : list of tuple
        Pages sorted by number.

    Raises
    ------
    ValueError
        When a page is missing or repeated.
    """
    list_numbers = [tuple_item[0][0] for tuple_item in list_pages]
    if list_numbers != list(range(1, len(list_pages) + 1)):
        raise ValueError(f"Pgntn/PgNb of one statement is {list_numbers}, expected 1..n")


@type_checker
def _is_last(bool_flag: bool | None, *, int_pages: int) -> bool:
    """Return whether a page is flagged last; an absent flag counts only for a lone page.

    Parameters
    ----------
    bool_flag : bool or None
        ``LastPgInd`` of the page.
    int_pages : int
        How many pages the fund has.

    Returns
    -------
    bool
        The flag, or ``int_pages == 1`` when it is absent.
    """
    return int_pages == 1 if bool_flag is None else bool_flag


@type_checker
def _check_last(list_pages: list[tuple[tuple[int, bool | None], Portfolio]]) -> None:
    """Require ``LastPgInd`` on the final page only.

    Parameters
    ----------
    list_pages : list of tuple
        Pages sorted by number.

    Raises
    ------
    ValueError
        When the last page is not flagged, or an earlier one is; a lone page with no flag counts
        as last, one flagged ``false`` does not.
    """
    list_last = [
        _is_last(tuple_item[0][1], int_pages=len(list_pages)) for tuple_item in list_pages
    ]
    if list_last != [False] * (len(list_last) - 1) + [True]:
        raise ValueError(f"Pgntn/LastPgInd of pages 1..{len(list_last)} is {list_last}")


@type_checker
def _combine(tuple_portfolios: tuple[Portfolio, ...]) -> Portfolio:
    """Join pages: first page's header, gaps filled from later pages, positions concatenated.

    Parameters
    ----------
    tuple_portfolios : tuple of Portfolio
        Pages in page order.

    Returns
    -------
    Portfolio
        The merged portfolio.
    """
    return replace(
        tuple_portfolios[0],
        tipo_carteira=_first_filled(tuple_portfolios, fn_get=attrgetter("tipo_carteira")),
        nome=_first_filled(tuple_portfolios, fn_get=attrgetter("nome")),
        patrimonio_liquido=_first_filled(
            tuple_portfolios, fn_get=attrgetter("patrimonio_liquido")
        ),
        valor_cota=_first_filled(tuple_portfolios, fn_get=attrgetter("valor_cota")),
        posicoes=tuple(chain.from_iterable(portfolio.posicoes for portfolio in tuple_portfolios)),
    )


@type_checker
def _first_filled(
    tuple_portfolios: tuple[Portfolio, ...], *, fn_get: Callable[[Portfolio], T | None]
) -> T | None:
    """Return the first value of a portfolio attribute that is not ``None``.

    Parameters
    ----------
    tuple_portfolios : tuple of Portfolio
        Pages in page order.
    fn_get : callable
        Reads the attribute from a portfolio.

    Returns
    -------
    T or None
        The first filled value, or ``None``.
    """
    return next(
        (
            obj_value
            for portfolio in tuple_portfolios
            if (obj_value := fn_get(portfolio)) is not None
        ),
        None,
    )


@type_checker
def _find(element_parent: Element | None, *, str_path: str) -> Element | None:
    """Find a descendant by a ``/``-separated path of local names, in any namespace.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element or None
        Where to search; ``None`` finds nothing.
    str_path : str
        Path of local names, e.g. ``FinInstrmId/ISIN``.

    Returns
    -------
    xml.etree.ElementTree.Element or None
        The first match, or ``None``.
    """
    str_query = "./" + "/".join(f"{{*}}{str_step}" for str_step in str_path.split("/"))
    return None if element_parent is None else element_parent.find(str_query)


@type_checker
def _text(element_parent: Element | None, *, str_path: str) -> str | None:
    """Return the stripped text at ``str_path``.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element or None
        Where to search; ``None`` finds nothing.
    str_path : str
        Path of local names.

    Returns
    -------
    str or None
        The text; ``None`` when the element is missing or blank.
    """
    element_found = _find(element_parent, str_path=str_path)
    return None if element_found is None else to_text(element_found.text)


@type_checker
def _first_text(element_parent: Element | None, *, tuple_paths: tuple[str, ...]) -> str | None:
    """Return the text of the first path that is filled.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element or None
        Where to search.
    tuple_paths : tuple of str
        Candidate paths, in priority order.

    Returns
    -------
    str or None
        The first filled text, or ``None``.
    """
    return next(
        (
            str_text
            for str_path in tuple_paths
            if (str_text := _text(element_parent, str_path=str_path)) is not None
        ),
        None,
    )


@type_checker
def _other_ids(element_instrument: Element | None) -> dict[str, str]:
    """Map each ``OthrId`` type (``Tp/Prtry`` or ``Tp/Cd``) to its ``Id``; the first one wins.

    Parameters
    ----------
    element_instrument : xml.etree.ElementTree.Element or None
        A ``FinInstrmId`` element; ``None`` gives no ids.

    Returns
    -------
    dict[str, str]
        Identifier by type.
    """
    list_elements = [] if element_instrument is None else element_instrument.findall("./{*}OthrId")
    list_pairs = [
        (
            _first_text(element_other, tuple_paths=("Tp/Prtry", "Tp/Cd")),
            _text(element_other, str_path="Id"),
        )
        for element_other in list_elements
    ]
    return dict(
        reversed([(str_tipo, str_id) for str_tipo, str_id in list_pairs if str_tipo and str_id])
    )


@type_checker
def _first_id(dict_ids: dict[str, str], *, tuple_keys: tuple[str, ...]) -> str | None:
    """Return the identifier of the first type present.

    Parameters
    ----------
    dict_ids : dict[str, str]
        Identifier by type.
    tuple_keys : tuple of str
        Types in priority order.

    Returns
    -------
    str or None
        The first identifier found, or ``None``.
    """
    return next((dict_ids[str_key] for str_key in tuple_keys if str_key in dict_ids), None)


@type_checker
def _signed_amount(element_parent: Element, *, str_path: str) -> Decimal | None:
    """Return ``<path>/Amt``, negated when ``<path>/Sgn`` is ``false`` or ``0``.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        Where to search.
    str_path : str
        Path of the amount group.

    Returns
    -------
    decimal.Decimal or None
        The signed amount; ``None`` when it is missing.
    """
    decimal_amount = to_decimal(
        _text(element_parent, str_path=f"{str_path}/Amt"), str_field=str_path
    )
    bool_negative = _text(element_parent, str_path=f"{str_path}/Sgn") in TUPLE_FALSE_BOOLEANS
    return decimal_amount.copy_negate() if bool_negative and decimal_amount else decimal_amount


@type_checker
def _read_report(element_report: Element) -> Portfolio:
    """Read one statement: its header (``BalForAcct``) and its sub-account positions.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        A ``SctiesBalAcctgRpt`` element.

    Returns
    -------
    Portfolio
        The portfolio with its positions.

    Raises
    ------
    ValueError
        When the statement has no ``StmtGnlDtls/StmtDtTm``, or has an unknown structure.

    Notes
    -----
    A ``StmtDtTm/DtTm`` with a UTC offset keeps the calendar date as written (its first 10
    characters), without converting to UTC.
    """
    str_data = _first_text(
        element_report, tuple_paths=("StmtGnlDtls/StmtDtTm/Dt", "StmtGnlDtls/StmtDtTm/DtTm")
    )
    dt_posicao = to_date(str_data, str_field="StmtDtTm")
    if dt_posicao is None:
        raise ValueError(f"<{STR_REPORT_TAG}> has no StmtGnlDtls/StmtDtTm")
    _check_structure(element_report)
    element_header = _find(element_report, str_path="BalForAcct")
    dict_ids = _other_ids(_find(element_header, str_path="FinInstrmId"))
    str_arquivo = dict_ids.get("TIPOARQUIVO")
    str_tipo = DICT_FILE_TYPES.get(str_arquivo or "", str_arquivo)
    str_cnpj = to_holder_id(
        _first_id(dict_ids, tuple_keys=TUPLE_PORTFOLIO_CNPJ)
        or _text(element_report, str_path="AcctOwnr/PrtryId/Id"),
        bool_person=str_tipo == "carteira",
    )
    return Portfolio(
        versao=STR_VERSION,
        tipo_carteira=str_tipo,
        cnpj=str_cnpj,
        nome=_text(element_header, str_path="FinInstrmId/Desc"),
        data_posicao=dt_posicao,
        patrimonio_liquido=_signed_amount(
            element_report, str_path="AcctBaseCcyTtlAmts/TtlHldgsValOfStmt"
        ),
        valor_cota=_nav(element_header),
        posicoes=tuple(
            _read_position(element_balance)
            for element_balance in element_report.findall("./{*}SubAcctDtls/{*}BalForSubAcct")
        ),
    )


@type_checker
def _unknown_children(element_parent: Element, *, tuple_known: tuple[str, ...]) -> list[str]:
    """Return the local names of the children of a node that are not in the known set.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        Node whose children are checked.
    tuple_known : tuple of str
        Accepted local names.

    Returns
    -------
    list of str
        The unknown names, in document order.
    """
    return [
        local_name(element_child.tag)
        for element_child in element_parent
        if local_name(element_child.tag) not in tuple_known
    ]


@type_checker
def _unknown_in_sub_accounts(element_report: Element) -> list[str]:
    """Return the unknown children found under every ``SubAcctDtls`` of a statement.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        A ``SctiesBalAcctgRpt`` element.

    Returns
    -------
    list of str
        The unknown local names, in document order.
    """
    return list(
        chain.from_iterable(
            _unknown_children(element_sub, tuple_known=TUPLE_SUB_ACCOUNT_CHILDREN)
            for element_sub in element_report.findall("./{*}SubAcctDtls")
        )
    )


@type_checker
def _check_structure(element_report: Element) -> None:
    """Refuse a statement whose content the reader would drop without a trace.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        A ``SctiesBalAcctgRpt`` element.

    Raises
    ------
    ValueError
        When a child of the statement or of a ``SubAcctDtls`` is not a known element, or the
        statement has more than one ``BalForAcct``.
    """
    list_unknown = _unknown_children(element_report, tuple_known=TUPLE_REPORT_CHILDREN)
    list_unknown += _unknown_in_sub_accounts(element_report)
    if list_unknown:
        raise ValueError(f"unknown 5.0 element <{list_unknown[0]}> under <{STR_REPORT_TAG}>")
    _check_single_header(element_report)


@type_checker
def _check_single_header(element_report: Element) -> None:
    """Require at most one ``BalForAcct``, since only the first is read.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        A ``SctiesBalAcctgRpt`` element.

    Raises
    ------
    ValueError
        When the statement has more than one ``BalForAcct``.
    """
    if len(element_report.findall("./{*}BalForAcct")) > 1:
        raise ValueError(f"<{STR_REPORT_TAG}> has more than one BalForAcct")


@type_checker
def _nav(element_header: Element | None) -> Decimal | None:
    """Return the ``NAVL`` price of the fund header (the quota value).

    Parameters
    ----------
    element_header : xml.etree.ElementTree.Element or None
        The ``BalForAcct`` header; ``None`` gives no price.

    Returns
    -------
    decimal.Decimal or None
        The quota value, or ``None``.
    """
    list_prices = [] if element_header is None else element_header.findall("./{*}PricDtls")
    return next(
        (
            to_decimal(_text(element_price, str_path="Val/Amt"), str_field="PricDtls/NAVL")
            for element_price in list_prices
            if _text(element_price, str_path="Tp/Cd") == "NAVL"
        ),
        None,
    )


@type_checker
def _position_code(dict_ids: dict[str, str], *, str_bloco: str) -> str | None:
    """Return the trading code of a position.

    Parameters
    ----------
    dict_ids : dict[str, str]
        ``OthrId`` values by type.
    str_bloco : str
        ANBIMA level-1 code.

    Returns
    -------
    str or None
        The first id by priority; for a quota with a CNPJ, that CNPJ without its mask.
    """
    if str_bloco == "SHAR" and "CNPJ" in dict_ids:
        return to_cnpj(dict_ids["CNPJ"])
    return _first_id(dict_ids, tuple_keys=TUPLE_CODE_PRIORITY)


@type_checker
def _level_1(dict_ids: dict[str, str]) -> str:
    """Return the position's ``TABELA NIVEL 1`` code; ``OTHR`` with a warning when it is absent.

    Parameters
    ----------
    dict_ids : dict[str, str]
        ``OthrId`` values by type.

    Returns
    -------
    str
        The code as written, or ``OTHR`` (the ANBIMA catch-all) when the file gives none.
    """
    if STR_LEVEL_1_TABLE not in dict_ids:
        warnings.warn(
            f"position has no {STR_LEVEL_1_TABLE}; its type is inferred as OTHR",
            UserWarning,
            stacklevel=2,
        )
        return "OTHR"
    return dict_ids[STR_LEVEL_1_TABLE]


@type_checker
def _read_position(element_balance: Element) -> Position:
    """Read one ``BalForSubAcct``.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.

    Returns
    -------
    Position
        The normalised position.
    """
    dict_ids = _other_ids(_find(element_balance, str_path="FinInstrmId"))
    str_bloco = _level_1(dict_ids)
    str_quantidade = _text(element_balance, str_path="AggtBal/Qty/Qty/Qty/Unit")
    str_nominal = _text(element_balance, str_path="AggtBal/Qty/Qty/Qty/FaceAmt")
    str_date_tag, str_vencimento = next(
        (
            (str_path.rpartition("/")[2], str_text)
            for str_path in ("FinInstrmAttrbts/MtrtyDt", "FinInstrmAttrbts/XpryDt")
            if (str_text := _text(element_balance, str_path=str_path)) is not None
        ),
        ("MtrtyDt", None),
    )
    return Position(
        tipo=str_bloco,
        bloco=str_bloco,
        codigo=_position_code(dict_ids, str_bloco=str_bloco),
        isin=_text(element_balance, str_path="FinInstrmId/ISIN"),
        cnpj=to_cnpj(dict_ids.get("CNPJ")),
        quantidade=to_decimal(str_quantidade, str_field="AggtBal/Qty/Unit"),
        valor_nominal=to_decimal(str_nominal, str_field="AggtBal/Qty/FaceAmt"),
        preco_unitario=to_decimal(_market_price(element_balance), str_field="PricDtls"),
        valor=_signed_amount(element_balance, str_path="AcctBaseCcyAmts/HldgVal"),
        lado=DICT_SIDES.get(_text(element_balance, str_path="AggtBal/ShrtLngInd") or ""),
        vencimento=to_date(str_vencimento, str_field=str_date_tag),
        campos={**_leaf_fields(element_balance), **_currencies(element_balance)},
    )


@type_checker
def _market_element(element_balance: Element) -> Element | None:
    """Return the position's ``PricDtls`` entry with ``Tp/Cd`` ``MRKT``.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.

    Returns
    -------
    xml.etree.ElementTree.Element or None
        The entry; ``None`` when there is none, never another type's.
    """
    return next(
        (
            element_price
            for element_price in element_balance.findall("./{*}PricDtls")
            if _text(element_price, str_path="Tp/Cd") == STR_POSITION_PRICE_TYPE
        ),
        None,
    )


@type_checker
def _market_price(element_balance: Element) -> str | None:
    """Return the amount of the position's ``MRKT`` ``PricDtls`` entry.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.

    Returns
    -------
    str or None
        The amount text, or ``None``.
    """
    return _text(_market_element(element_balance), str_path="Val/Amt")


@type_checker
def _currencies(element_balance: Element) -> dict[str, str]:
    """Return the ``Ccy`` of the market price and of the holding value, when present.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.

    Returns
    -------
    dict[str, str]
        ``PricDtls[MRKT]/Val/Amt@Ccy`` and ``AcctBaseCcyAmts/HldgVal/Amt@Ccy``, for ``campos``.
    """
    list_pairs = [
        (
            "PricDtls[MRKT]/Val/Amt@Ccy",
            _find(_market_element(element_balance), str_path="Val/Amt"),
        ),
        (
            "AcctBaseCcyAmts/HldgVal/Amt@Ccy",
            _find(element_balance, str_path="AcctBaseCcyAmts/HldgVal/Amt"),
        ),
    ]
    return {
        str_key: element_amount.attrib["Ccy"]
        for str_key, element_amount in list_pairs
        if element_amount is not None and "Ccy" in element_amount.attrib
    }


@type_checker
def _leaf_fields(element_balance: Element) -> dict[str, str]:
    """Flatten every leaf under a position into ``A/B/C`` paths.

    ``OthrId`` entries are keyed ``OthrId:<type>``; a path seen again gets ``#2``, ``#3``...

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.

    Returns
    -------
    dict[str, str]
        Raw field text by path.
    """
    dict_ids = _other_ids(_find(element_balance, str_path="FinInstrmId"))
    dict_fields = {f"OthrId:{str_tipo}": str_id for str_tipo, str_id in dict_ids.items()}
    cls_seen: Counter[str] = Counter()
    for str_path, str_text in _leaves(element_balance, str_prefix=""):
        cls_seen[str_path] += 1
        dict_fields[_numbered(str_path, int_seen=cls_seen[str_path])] = str_text
    return dict_fields


@type_checker
def _numbered(str_path: str, *, int_seen: int) -> str:
    """Return the path, suffixed ``#n`` from its second occurrence on.

    Parameters
    ----------
    str_path : str
        Leaf path.
    int_seen : int
        How many times the path has been seen, this one included.

    Returns
    -------
    str
        The unique key.
    """
    return str_path if int_seen == 1 else f"{str_path}#{int_seen}"


@type_checker
def _leaves(element_node: Element, *, str_prefix: str) -> list[tuple[str, str]]:
    """Return the ``(path, text)`` leaves under a node, skipping ``OthrId``.

    Parameters
    ----------
    element_node : xml.etree.ElementTree.Element
        Node to walk.
    str_prefix : str
        Path of the node; empty at the position itself.

    Returns
    -------
    list of tuple of (str, str)
        Leaves in document order.
    """
    return [
        tuple_leaf
        for element_child in element_node
        if local_name(element_child.tag) != "OthrId"
        for tuple_leaf in _child_leaves(element_child, str_prefix=str_prefix)
    ]


@type_checker
def _child_leaves(element_child: Element, *, str_prefix: str) -> list[tuple[str, str]]:
    """Return the leaves of one child: itself when it is a leaf, else its subtree.

    Parameters
    ----------
    element_child : xml.etree.ElementTree.Element
        Child node.
    str_prefix : str
        Path of its parent.

    Returns
    -------
    list of tuple of (str, str)
        Leaves in document order.
    """
    str_path = f"{str_prefix}/{local_name(element_child.tag)}".lstrip("/")
    if len(element_child):
        return _leaves(element_child, str_prefix=str_path)
    return [(str_path, (element_child.text or "").strip())]


@type_checker
def build_50_root(cls_portfolio: Portfolio) -> Element:
    """Build the 5.0 document of one portfolio: business header plus one statement.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio to write.

    Returns
    -------
    xml.etree.ElementTree.Element
        The ``PosicaoAtivosCarteira`` root, with the ISO 20022 namespaces.

    Raises
    ------
    ValueError
        When a position's ``lado`` has no 5.0 side, or a ``Decimal`` is not finite.
    """
    for str_prefix, str_uri in DICT_NAMESPACES.items():
        register_namespace(str_prefix, str_uri)
    element_root = Element(_qualified("anbima", str_name="PosicaoAtivosCarteira"))
    element_header = SubElement(element_root, _qualified("hdr", str_name="AppHdr"))
    _write_leaves(element_header, list_leaves=_header_leaves(cls_portfolio), str_prefix="hdr")
    element_report = SubElement(
        SubElement(element_root, _qualified("doc", str_name="Document")),
        _qualified("doc", str_name="SctiesBalAcctgRpt"),
    )
    _write_statement(element_report, cls_portfolio=cls_portfolio)
    return element_root


@type_checker
def _qualified(str_prefix: str, *, str_name: str) -> str:
    """Return the ``{namespace}name`` tag of a prefix in ``DICT_NAMESPACES``.

    Parameters
    ----------
    str_prefix : str
        ``anbima``, ``doc`` or ``hdr``.
    str_name : str
        Local name.

    Returns
    -------
    str
        The Clark-notation tag.
    """
    return f"{{{DICT_NAMESPACES[str_prefix]}}}{str_name}"


@type_checker
def _amount_text(decimal_value: Decimal) -> str:
    """Format a financial amount for the 5.0 schema: 5 decimal places, 13 integer digits.

    Excess decimal places are cut (``ROUND_DOWN``), never rounded up.

    Parameters
    ----------
    decimal_value : decimal.Decimal
        The amount.

    Returns
    -------
    str
        Positional text with at most 5 decimal places.

    Raises
    ------
    ValueError
        When the number is not finite or its integer part has more than 13 digits.
    """
    str_text = _decimal_text(decimal_value)
    if len(str_text.lstrip("-").partition(".")[0]) > INT_AMOUNT_INTEGER_DIGITS:
        raise ValueError(
            f"{decimal_value} has more than {INT_AMOUNT_INTEGER_DIGITS} integer digits"
        )
    return _decimal_text(
        decimal_value.quantize(Decimal(1).scaleb(-INT_AMOUNT_DECIMALS), rounding=ROUND_DOWN)
        if len(str_text.partition(".")[2]) > INT_AMOUNT_DECIMALS
        else decimal_value
    )


@type_checker
def _iso_date(date_value: date) -> str:
    """Format a date as ``YYYY-MM-DD``, dropping the time of a ``datetime``.

    Parameters
    ----------
    date_value : datetime.date
        The date; a ``datetime`` (a ``date`` subclass) keeps only its date part.

    Returns
    -------
    str
        The ISO date.
    """
    return date(date_value.year, date_value.month, date_value.day).isoformat()


@type_checker
def _decimal_text(decimal_value: Decimal) -> str:
    """Format a finite ``Decimal`` in positional notation.

    Parameters
    ----------
    decimal_value : decimal.Decimal
        The number.

    Returns
    -------
    str
        Positional text, never an exponent.

    Raises
    ------
    ValueError
        When the number is ``NaN`` or infinite.
    """
    if not decimal_value.is_finite():
        raise ValueError(f"cannot write a non-finite Decimal: {decimal_value}")
    return format(decimal_value, "f")


@type_checker
def _step(element_parent: Element, *, str_name: str, str_prefix: str) -> Element:
    """Return the child with that name, creating it when absent.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        The parent.
    str_name : str
        Local name of the child.
    str_prefix : str
        Namespace prefix of the child.

    Returns
    -------
    xml.etree.ElementTree.Element
        The first such child.
    """
    str_tag = _qualified(str_prefix, str_name=str_name)
    element_found = element_parent.find(str_tag)
    return SubElement(element_parent, str_tag) if element_found is None else element_found


@type_checker
def _put(element_parent: Element, *, str_path: str, str_text: str, str_prefix: str) -> None:
    """Set the text at a ``/``-separated path, creating the steps that are missing.

    A path ending ``#n`` (a leaf the reader saw again) is appended as a new element.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        Where the path starts.
    str_path : str
        Local names, e.g. ``AggtBal/ShrtLngInd``.
    str_text : str
        Text of the last element.
    str_prefix : str
        Namespace prefix of every step.
    """
    str_clean, _, str_repeat = str_path.partition("#")
    *list_steps, str_last = str_clean.split("/")
    for str_step in list_steps:
        element_parent = _step(element_parent, str_name=str_step, str_prefix=str_prefix)
    element_leaf = (
        SubElement(element_parent, _qualified(str_prefix, str_name=str_last))
        if str_repeat
        else _step(element_parent, str_name=str_last, str_prefix=str_prefix)
    )
    element_leaf.text = str_text
    element_leaf.attrib.update(DICT_CURRENCY.get(str_last, {}))


@type_checker
def _write_leaves(
    element_parent: Element, *, list_leaves: list[tuple[str, str]], str_prefix: str = "doc"
) -> None:
    """Write every ``(path, text)`` leaf under a parent.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        Where the paths start.
    list_leaves : list of tuple of (str, str)
        Leaves, in order.
    str_prefix : str
        Namespace prefix of every step.
    """
    for str_path, str_text in list_leaves:
        _put(element_parent, str_path=str_path, str_text=str_text, str_prefix=str_prefix)


@type_checker
def _present(dict_values: dict[str, str | None]) -> dict[str, str]:
    """Keep the entries that have a value.

    Parameters
    ----------
    dict_values : dict[str, str or None]
        Candidate text by key.

    Returns
    -------
    dict[str, str]
        The entries whose value is neither ``None`` nor empty.
    """
    return {str_key: str_text for str_key, str_text in dict_values.items() if str_text}


@type_checker
def _present_leaves(
    str_value: str | None, *, tuple_paths: tuple[str, ...]
) -> list[tuple[str, str]]:
    """Return a ``(path, value)`` leaf per path, none when the value is missing or empty.

    Parameters
    ----------
    str_value : str or None
        The text, e.g. a CNPJ.
    tuple_paths : tuple of str
        Where to write it.

    Returns
    -------
    list of tuple of (str, str)
        The leaves.
    """
    return [(str_path, str_value) for str_path in tuple_paths if str_value]


@type_checker
def _amount_leaves(str_path: str, *, decimal_value: Decimal | None) -> list[tuple[str, str]]:
    """Return ``<path>/Amt`` (absolute) and ``<path>/Sgn``, the inverse of reading.

    Parameters
    ----------
    str_path : str
        Path of the amount group.
    decimal_value : decimal.Decimal or None
        The signed amount; ``Sgn`` is ``false`` when it is negative. ``None`` gives no leaves.

    Returns
    -------
    list of tuple of (str, str)
        The two leaves, or none.
    """
    return (
        []
        if decimal_value is None
        else [
            (f"{str_path}/Amt", _amount_text(abs(decimal_value))),
            (f"{str_path}/Sgn", "false" if decimal_value < 0 else "true"),
        ]
    )


@type_checker
def _party_leaves(cls_portfolio: Portfolio) -> list[tuple[str, str]]:
    """Return the business header's ``Fr`` and ``To`` parties that the portfolio has.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio; its administrator is ``Fr`` and its manager ``To``.

    Returns
    -------
    list of tuple of (str, str)
        One CNPJ leaf per known party.
    """
    return [
        (f"{str_tag}/OrgId/Id/OrgId/Othr/Id", str_cnpj)
        for str_tag, str_cnpj in (
            ("Fr", cls_portfolio.cnpj_administrador),
            ("To", cls_portfolio.cnpj_gestor),
        )
        if str_cnpj
    ]


@type_checker
def _header_leaves(cls_portfolio: Portfolio) -> list[tuple[str, str]]:
    """Return the ``head.001.001.01`` business application header leaves.

    ``Fr`` and ``To`` are left out when the portfolio lacks the CNPJ.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio.

    Returns
    -------
    list of tuple of (str, str)
        Leaves in schema order.
    """
    str_date = _iso_date(cls_portfolio.data_posicao)
    str_kind = "FD" if cls_portfolio.tipo_carteira == "fundo" else "CT"
    return [
        *_party_leaves(cls_portfolio),
        ("BizMsgIdr", f"{str_kind}{cls_portfolio.cnpj or ''}_{str_date.replace('-', '')}"),
        ("MsgDefIdr", "semt.003.001.04"),
        ("BizSvc", "ARQUIVO DE POSICAO 5.00"),
        ("CreDt", f"{str_date}T00:00:00Z"),
    ]


@type_checker
def _statement_leaves(cls_portfolio: Portfolio) -> list[tuple[str, str]]:
    """Return the statement's pagination, general details and owner leaves.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio.

    Returns
    -------
    list of tuple of (str, str)
        Leaves in schema order.
    """
    return [
        ("Pgntn/PgNb", "1"),
        ("Pgntn/LastPgInd", "true"),
        ("StmtGnlDtls/StmtDtTm/Dt", _iso_date(cls_portfolio.data_posicao)),
        ("StmtGnlDtls/Frqcy/Cd", "DAIL"),
        ("StmtGnlDtls/UpdTp/Cd", "COMP"),
        ("StmtGnlDtls/StmtBsis/Cd", "TRAD"),
        ("StmtGnlDtls/ActvtyInd", "true"),
        ("StmtGnlDtls/AudtdInd", "false"),
        ("StmtGnlDtls/SubAcctInd", "true"),
        *_present_leaves(cls_portfolio.cnpj, tuple_paths=("AcctOwnr/PrtryId/Id", "SfkpgAcct/Id")),
    ]


@type_checker
def _write_statement(element_report: Element, *, cls_portfolio: Portfolio) -> None:
    """Write one ``SctiesBalAcctgRpt``: general details, fund header, positions and total.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        The statement element.
    cls_portfolio : Portfolio
        The portfolio.
    """
    _write_leaves(element_report, list_leaves=_statement_leaves(cls_portfolio))
    _write_account(element_report, cls_portfolio=cls_portfolio)
    _write_subaccounts(element_report, cls_portfolio=cls_portfolio)
    _write_leaves(
        element_report,
        list_leaves=_amount_leaves(
            "AcctBaseCcyTtlAmts/TtlHldgsValOfStmt", decimal_value=cls_portfolio.patrimonio_liquido
        ),
    )


@type_checker
def _write_subaccounts(element_report: Element, *, cls_portfolio: Portfolio) -> None:
    """Write one ``SubAcctDtls`` with its ``BalForSubAcct`` per position.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        The statement element.
    cls_portfolio : Portfolio
        The portfolio.
    """
    list_leaves = [
        *_present_leaves(cls_portfolio.cnpj, tuple_paths=("SfkpgAcct/Id",)),
        ("ActvtyInd", "true"),
    ]
    for cls_position in cls_portfolio.posicoes:
        element_sub = SubElement(element_report, _qualified("doc", str_name="SubAcctDtls"))
        _write_leaves(element_sub, list_leaves=list_leaves)
        _write_balance(
            SubElement(element_sub, _qualified("doc", str_name="BalForSubAcct")),
            cls_position=cls_position,
        )


@type_checker
def _write_account(element_report: Element, *, cls_portfolio: Portfolio) -> None:
    """Write the ``BalForAcct`` header: the fund's ids, name and quota value (``NAVL``).

    A managed portfolio is flagged ``TIPOARQUIVO = POSICAOCARTEIRA``, the marker the reader
    looks for.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        The statement element.
    cls_portfolio : Portfolio
        The portfolio.
    """
    element_account = SubElement(element_report, _qualified("doc", str_name="BalForAcct"))
    _write_other_ids(
        _step(element_account, str_name="FinInstrmId", str_prefix="doc"),
        dict_ids=_present(
            {
                "CNPJ": cls_portfolio.cnpj,
                "TIPOARQUIVO": "POSICAOCARTEIRA"
                if cls_portfolio.tipo_carteira == "carteira"
                else None,
            }
        ),
    )
    list_quota = (
        []
        if cls_portfolio.valor_cota is None
        else [
            ("PricDtls/Tp/Cd", "NAVL"),
            ("PricDtls/Val/Amt", _amount_text(cls_portfolio.valor_cota)),
        ]
    )
    _write_leaves(
        element_account,
        list_leaves=[
            *_present_leaves(cls_portfolio.nome, tuple_paths=("FinInstrmId/Desc",)),
            *list_quota,
        ],
    )


@type_checker
def _write_other_ids(element_instrument: Element, *, dict_ids: dict[str, str]) -> None:
    """Append an ``OthrId`` (``Id`` and ``Tp/Prtry``) per identifier to a ``FinInstrmId``.

    Parameters
    ----------
    element_instrument : xml.etree.ElementTree.Element
        The ``FinInstrmId`` element.
    dict_ids : dict[str, str]
        Identifier by type, e.g. ``TICKER``.
    """
    for str_type, str_id in dict_ids.items():
        element_other = SubElement(element_instrument, _qualified("doc", str_name="OthrId"))
        _write_leaves(element_other, list_leaves=[("Id", str_id), ("Tp/Prtry", str_type)])


@type_checker
def _side_text(str_lado: str) -> str:
    """Return the ``ShrtLngInd`` of a side, the inverse of ``DICT_SIDES``.

    Parameters
    ----------
    str_lado : str
        ``C`` or ``V``.

    Returns
    -------
    str
        ``LONG`` or ``SHRT``.

    Raises
    ------
    ValueError
        When the side has no 5.0 equivalent (``D``, 4.01 only).
    """
    try:
        return DICT_SIDES_INVERSE[str_lado]
    except KeyError:
        raise ValueError(f"lado {str_lado!r} has no 5.0 side (ShrtLngInd)") from None


@type_checker
def _text_or_none(decimal_value: Decimal | None) -> str | None:
    """Format a ``Decimal`` in positional notation, passing ``None`` through.

    Parameters
    ----------
    decimal_value : decimal.Decimal or None
        The number.

    Returns
    -------
    str or None
        The text, or ``None``.
    """
    return None if decimal_value is None else _decimal_text(decimal_value)


@type_checker
def _defaults(cls_position: Position) -> dict[str, str]:
    """Return the fields a position's normalised values fill, when ``campos`` lacks them.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    dict[str, str]
        Text by ``A/B/C`` path or ``OthrId:<type>``, for the values that are set.
    """
    str_maturity = "FinInstrmAttrbts/" + ("XpryDt" if cls_position.is_derivativo else "MtrtyDt")
    return _present(
        {
            f"{STR_OTHER_ID}{STR_LEVEL_1_TABLE}": cls_position.tipo,
            "FinInstrmId/ISIN": cls_position.isin,
            f"{STR_OTHER_ID}CNPJ": cls_position.cnpj,
            "AggtBal/Qty/Qty/Qty/Unit": _text_or_none(cls_position.quantidade),
            "PricDtls/Tp/Cd": (
                None if cls_position.preco_unitario is None else STR_POSITION_PRICE_TYPE
            ),
            "PricDtls/Val/Amt": (
                None
                if cls_position.preco_unitario is None
                else _amount_text(cls_position.preco_unitario)
            ),
            str_maturity: (
                None if cls_position.vencimento is None else _iso_date(cls_position.vencimento)
            ),
        }
    )


@type_checker
def _forced(cls_position: Position) -> dict[str, str]:
    """Return the fields written from ``valor`` and ``lado``, which win over ``campos``.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    dict[str, str]
        The signed amount and the side, for what is set.

    Raises
    ------
    ValueError
        When ``lado`` has no 5.0 side.
    """
    return {
        **dict(_amount_leaves("AcctBaseCcyAmts/HldgVal", decimal_value=cls_position.valor)),
        **_present(
            {
                "AggtBal/ShrtLngInd": (
                    None if cls_position.lado is None else _side_text(cls_position.lado)
                )
            }
        ),
    }


@type_checker
def _code_default(dict_fields: dict[str, str], *, cls_position: Position) -> dict[str, str]:
    """Return the trading code under the first ``TUPLE_CODE_PRIORITY`` type, if it is needed.

    Parameters
    ----------
    dict_fields : dict[str, str]
        Fields to write so far.
    cls_position : Position
        The position.

    Returns
    -------
    dict[str, str]
        Empty when there is no code, a priority id is already there, or it is a quota (whose
        code is its CNPJ); else the one entry.
    """
    bool_has = any(f"{STR_OTHER_ID}{str_key}" in dict_fields for str_key in TUPLE_CODE_PRIORITY)
    bool_quota = cls_position.tipo == "SHAR" and f"{STR_OTHER_ID}CNPJ" in dict_fields
    return (
        {}
        if bool_has or bool_quota or cls_position.codigo is None
        else {f"{STR_OTHER_ID}{TUPLE_CODE_PRIORITY[0]}": cls_position.codigo}
    )


@type_checker
def _position_fields(cls_position: Position) -> dict[str, str]:
    """Return the text to write for a position, by ``campos`` key.

    The raw ``campos`` of a 5.0 position (``bloco`` equal to ``tipo``) are the base, and the
    normalised fields fill what they lack, an alias (``MtrtyDt`` for ``XpryDt``) counting as
    present; ``valor`` and ``lado`` always win, since the sign and the side are written from
    them. A position from another layout starts with no raw fields.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    dict[str, str]
        Text by ``A/B/C`` path or ``OthrId:<type>``.

    Raises
    ------
    ValueError
        When ``lado`` has no 5.0 side.
    """
    dict_base = dict(cls_position.campos) if cls_position.bloco == cls_position.tipo else {}
    set_covered = set(dict_base) | set(map(DICT_ALIASES.get, dict_base))
    dict_fields = {
        **dict_base,
        **{
            str_key: str_text
            for str_key, str_text in _defaults(cls_position).items()
            if str_key not in set_covered
        },
    }
    dict_fields |= _code_default(dict_fields, cls_position=cls_position)
    return dict_fields | _forced(cls_position)


@type_checker
def _id_entries(dict_fields: dict[str, str]) -> dict[str, str]:
    """Return the ``OthrId:<type>`` fields as identifier by type.

    Parameters
    ----------
    dict_fields : dict[str, str]
        Fields of a position.

    Returns
    -------
    dict[str, str]
        Identifier by type.
    """
    return {
        str_key.removeprefix(STR_OTHER_ID): str_text
        for str_key, str_text in dict_fields.items()
        if str_key.startswith(STR_OTHER_ID)
    }


@type_checker
def _plain_leaves(dict_fields: dict[str, str]) -> list[tuple[str, str]]:
    """Return the fields that are plain ``A/B/C`` leaves, not ``OthrId:<type>``.

    Parameters
    ----------
    dict_fields : dict[str, str]
        Fields of a position.

    Returns
    -------
    list of tuple of (str, str)
        Leaves in field order; ``path@Attr`` entries are attributes, not leaves.
    """
    return [
        (str_key, str_text)
        for str_key, str_text in dict_fields.items()
        if not str_key.startswith(STR_OTHER_ID) and "@" not in str_key
    ]


@type_checker
def _write_balance(element_balance: Element, *, cls_position: Position) -> None:
    """Write one ``BalForSubAcct`` from a position, children in the XSD order.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        The empty ``BalForSubAcct`` element.
    cls_position : Position
        The position.
    """
    dict_fields = _position_fields(cls_position)
    element_instrument = _step(element_balance, str_name="FinInstrmId", str_prefix="doc")
    _write_other_ids(element_instrument, dict_ids=_id_entries(dict_fields))
    _write_leaves(element_balance, list_leaves=_plain_leaves(dict_fields))
    _write_currencies(element_balance, dict_fields=dict_fields)
    _sort_groups(element_balance)
    _sort_children(element_balance, tuple_order=TUPLE_POSITION_ORDER)
    _sort_children(element_instrument, tuple_order=TUPLE_INSTRUMENT_ORDER)


@type_checker
def _write_currencies(element_balance: Element, *, dict_fields: dict[str, str]) -> None:
    """Set the ``Ccy`` the reader kept in ``campos`` (``path@Ccy``) on the amounts written.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        The ``BalForSubAcct`` element, already holding its amounts.
    dict_fields : dict[str, str]
        Fields of the position.
    """
    for str_key in filter(lambda str_key: "@" in str_key, dict_fields):
        str_path, _, str_attr = str_key.partition("@")
        _set_attribute(
            _find(element_balance, str_path=re.sub(r"\[[^\]]*\]", "", str_path)),
            str_attr=str_attr,
            str_value=dict_fields[str_key],
        )


@type_checker
def _set_attribute(element_node: Element | None, *, str_attr: str, str_value: str) -> None:
    """Set an attribute on an element; nothing happens when the element is missing.

    Parameters
    ----------
    element_node : xml.etree.ElementTree.Element or None
        The element.
    str_attr : str
        Attribute name.
    str_value : str
        Attribute value.
    """
    if element_node is not None:
        element_node.set(str_attr, str_value)


@type_checker
def _sort_groups(element_balance: Element) -> None:
    """Order the children of ``AggtBal`` and ``PricDtls`` as the XSD does.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        The ``BalForSubAcct`` element.
    """
    for element_group in element_balance:
        _sort_children(
            element_group, tuple_order=DICT_GROUP_ORDER.get(local_name(element_group.tag), ())
        )


@type_checker
def _sort_children(element_parent: Element, *, tuple_order: tuple[str, ...]) -> None:
    """Order the children by their place in ``tuple_order``, the rest last, keeping ties.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        The parent, reordered in place.
    tuple_order : tuple of str
        Local names in the order the XSD wants.
    """
    list_children = sorted(
        element_parent,
        key=lambda element_child: (
            tuple_order.index(local_name(element_child.tag))
            if local_name(element_child.tag) in tuple_order
            else len(tuple_order)
        ),
    )
    for element_child in list(element_parent):
        element_parent.remove(element_child)
    element_parent.extend(list_children)
