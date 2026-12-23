"""Read the ANBIMA position file 5.0 (ISO 20022 ``semt.003.001.04``) into the shared model.

The statement is wrapped in the ``head.001.001.01`` business application header, with ANBIMA's
``BalanceForSubAccountBrazil`` extension. The root element varies between issuers
(``PosicaoAtivosCarteira`` in the ANBIMA XSD, ``GalgoAssBalStmt`` in the Galgo system), so
elements are found by local name, whatever their namespace.

References
----------
ANBIMA, *Manual de Preenchimento — Arquivo de Posição 5.0*, and the XSDs
``semt.003.001.04.xsd``, ``head.001.001.01.xsd`` and ``SchemaBalanceForSubAccountBrazil.xsd``.

ANBIMA, *Manual de Preenchimento — Arquivo de Posição 5.0*, block 4 (``BalForAcct``, ``[1..n]``,
"Detalhes do Classe, Subclasse ou Carteira Administrada"), printed pages 16 and 27-29: the block
repeats to inform the classes, series and quotas of a fund, "Fundos FIDC com múltiplas series
(Não adaptados) [1..n]" among them; a class with two subclasses sends three. The assets
(``SubAcctDtls``) and the net asset value (``AcctBaseCcyTtlAmts``) occur once per statement.

ANBIMA, *Perguntas e Respostas — Arquivo de Posição 5.0*, question 12: a class with subclasses
reports the subclasses' quotas, and the class quota value is only managerial.

CVM public registry (``registro_fundo_classe.zip``, ``dados.cvm.gov.br``): a FIDC whose position
file carries two ``BalForAcct`` is registered with one class and two subclasses (senior and
subordinated), matching the two blocks.

ANBIMA, *Manual de Preenchimento — Arquivo de Posição 5.0*, block 4 "Identificadores do Fundo e
Carteira Administrada" (printed pages 27-28) and the ``OthrId`` section (printed page 18):
a fund not adapted to CVM 175 is identified by ``CNPJ``, a managed portfolio by ``CNPJTITULAR``
(or ``CPFTITULAR``), a class by ``CNPJCASCA`` (the shell fund) and ``CNPJCLASSE``, a subclass by
the same two plus the CVM code. The 11/28/2024 revision of the manual moved both from ``Cd`` to
``Prtry``. File names follow the same split: ``CL``/``FC`` carry the class CNPJ, ``FD`` the fund
CNPJ (printed page 8).

ANBIMA, *Manual de Preenchimento — Arquivo de Posição 5.0*, block 2 ``AcctOwnr`` (printed pages
14-15): "Administrador, a parte que detém legalmente o fundo ou Carteira" — the administrator, not
the fund, so it is never a fallback for the fund CNPJ.

CVM public registry (``registro_fundo_classe.zip``, ``dados.cvm.gov.br``): ``registro_classe.csv``
keys a class by ``CNPJ_Classe`` and ``registro_fundo.csv`` its shell fund by ``CNPJ_Fundo``, so a
register lookup of a class position is by the class CNPJ: ``CNPJCLASSE`` goes before ``CNPJCASCA``.

Reading rule: the first ``BalForAcct`` is the header of the ``Portfolio``; each further one is a
``Quota`` in ``Portfolio.cotas_adicionais``. Two blocks that cannot be told apart are refused.
The header block keeps what a ``Quota`` keeps: its ISIN (``FinInstrmId/ISIN``) and its quota
count (``AggtBal/Qty``), as ``Portfolio.isin`` and ``Portfolio.quantidade``.

ANBIMA, *Manual de Preenchimento — Arquivo de Posição 5.0*, ``AggtBal`` "Quantidade Total de
Cotas" ``[1..1]`` (printed page 21): the count of the fund, of the class (the managerial count when
it has subclasses) or of the subclass the block describes.

A statement paginated over several pages with several blocks is refused for now (#81).

Header CNPJ precedence: ``CNPJ``, ``CNPJTITULAR``, ``CPFTITULAR``, ``CNPJCLASSE``,
``CNPJCASCA``; none of them
leaves ``Portfolio.cnpj`` empty. ``AcctOwnr`` fills ``cnpj_administrador`` and nothing else.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from itertools import chain
from operator import attrgetter
from typing import TypeVar
import warnings
from xml.etree.ElementTree import Element  # noqa: S405 -- annotation only; parsing uses defusedxml

from layouts_anbima._internal.utils.anbima_values import (
    notional,
    to_cnpj,
    to_date,
    to_decimal,
    to_holder_id,
    to_party_cnpj,
    to_text,
)
from layouts_anbima._internal.utils.typing import type_checker
from layouts_anbima.portfolio import Portfolio
from layouts_anbima.position import Position
from layouts_anbima.quota import Quota


T = TypeVar("T")
STR_REPORT_TAG = "SctiesBalAcctgRpt"
STR_VERSION = "5.0"
STR_LEVEL_1_TABLE = "TABELA NIVEL 1"
STR_POSITION_PRICE_TYPE = "MRKT"
TUPLE_PRICE_PREFERENCE = (STR_POSITION_PRICE_TYPE, "INDC")
TUPLE_CODE_PRIORITY = ("TICKER", "BVMF", "CETI", "SELC", "CODIGOINTERNO", "CONTRATO BTC")
TUPLE_PORTFOLIO_CNPJ = ("CNPJ", "CNPJTITULAR")
TUPLE_PERSON_HOLDER = ("CPFTITULAR",)
TUPLE_ADAPTED_FUND_CNPJ = ("CNPJCLASSE", "CNPJCASCA")
TUPLE_HEADER_ID_KEYS = (*TUPLE_PORTFOLIO_CNPJ, *TUPLE_PERSON_HOLDER, *TUPLE_ADAPTED_FUND_CNPJ)
TUPLE_FALSE_BOOLEANS = ("false", "0")
DICT_FILE_TYPES = {"POSICAOCARTEIRA": "carteira", "POSICAOFUNDO": "fundo"}
TUPLE_REPORT_CHILDREN = (
    "Pgntn",
    "StmtGnlDtls",
    "AcctOwnr",
    "AcctSvcr",
    "SfkpgAcct",
    "IntrmyInf",
    "BalForAcct",
    "SubAcctDtls",
    "AcctBaseCcyTtlAmts",
    "AltrnRptgCcyTtlAmts",
)
TUPLE_SUB_ACCOUNT_CHILDREN = ("AcctOwnr", "SfkpgAcct", "ActvtyInd", "BalForSubAcct")
DICT_SIDES = {"LONG": "C", "SHOR": "V"}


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
        When the pages of a fund are not 1..n or its last page is not flagged ``LastPgInd``, or
        two of its pages name different ISINs on their first ``BalForAcct``.
    """
    list_items = _read_items(element_root)
    _check_first_isins(list_items, list_reports=_reports(element_root))
    return [_merge_pages(list_pages) for list_pages in _group_pages(list_items).values()]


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
        with a CNPJ is grouped (by CNPJ and date); any other is alone.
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
        When the page numbers are not 1..n or only the last page is not flagged ``LastPgInd``,
        or a page has more than one ``BalForAcct``.
    """
    if len(list_pages) > 1 and any(portfolio.cotas_adicionais for _, portfolio in list_pages):
        raise ValueError(
            "paged 5.0 statements with several BalForAcct blocks are not supported yet (see #81)"
        )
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
        cnpj_administrador=_first_filled(
            tuple_portfolios, fn_get=attrgetter("cnpj_administrador")
        ),
        cnpj_casca=_first_filled(tuple_portfolios, fn_get=attrgetter("cnpj_casca")),
        cnpj_classe=_first_filled(tuple_portfolios, fn_get=attrgetter("cnpj_classe")),
        isin=_first_filled(tuple_portfolios, fn_get=attrgetter("isin")),
        quantidade=_first_filled(tuple_portfolios, fn_get=attrgetter("quantidade")),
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
def _other_id_pairs(element_instrument: Element | None) -> list[tuple[str, str]]:
    """List the ``(type, id)`` of every typed ``OthrId``, in document order.

    Parameters
    ----------
    element_instrument : xml.etree.ElementTree.Element or None
        A ``FinInstrmId`` element; ``None`` gives no ids.

    Returns
    -------
    list of tuple of (str, str)
        Every ``OthrId`` that has both a type (``Tp/Prtry`` or ``Tp/Cd``) and an ``Id``.
    """
    list_elements = [] if element_instrument is None else element_instrument.findall("./{*}OthrId")
    list_pairs = [
        (
            _first_text(element_other, tuple_paths=("Tp/Prtry", "Tp/Cd")),
            _text(element_other, str_path="Id"),
        )
        for element_other in list_elements
    ]
    return [(str_tipo, str_id) for str_tipo, str_id in list_pairs if str_tipo and str_id]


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
    return dict(reversed(_other_id_pairs(element_instrument)))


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
def _holder_key(dict_ids: dict[str, str]) -> str | None:
    """Return the type of the identifier that gives the header CNPJ, or ``None``.

    Parameters
    ----------
    dict_ids : dict[str, str]
        Identifier by type.

    Returns
    -------
    str or None
        The first of ``TUPLE_HEADER_ID_KEYS`` present, so ``CPFTITULAR`` marks a person.
    """
    return next((str_key for str_key in TUPLE_HEADER_ID_KEYS if str_key in dict_ids), None)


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
    _check_structure(element_report)
    str_data = _first_text(
        element_report, tuple_paths=("StmtGnlDtls/StmtDtTm/Dt", "StmtGnlDtls/StmtDtTm/DtTm")
    )
    dt_posicao = to_date(str_data, str_field="StmtDtTm")
    if dt_posicao is None:
        raise ValueError(f"<{STR_REPORT_TAG}> has no StmtGnlDtls/StmtDtTm")
    list_headers = element_report.findall("./{*}BalForAcct")
    element_header = list_headers[0] if list_headers else None
    dict_ids = _other_ids(_find(element_header, str_path="FinInstrmId"))
    str_arquivo = dict_ids.get("TIPOARQUIVO")
    str_tipo = DICT_FILE_TYPES.get(str_arquivo or "", str_arquivo)
    str_cnpj = to_holder_id(
        _first_id(dict_ids, tuple_keys=TUPLE_HEADER_ID_KEYS),
        bool_person=str_tipo == "carteira" or _holder_key(dict_ids) in TUPLE_PERSON_HOLDER,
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
        isin=_text(element_header, str_path="FinInstrmId/ISIN"),
        quantidade=_quota_count(element_header),
        cnpj_gestor=to_cnpj(_text(element_report, str_path="AcctSvcr/PrtryId/Id")),
        cnpj_administrador=to_party_cnpj(_text(element_report, str_path="AcctOwnr/PrtryId/Id")),
        cnpj_casca=to_cnpj(dict_ids.get("CNPJCASCA")),
        cnpj_classe=to_cnpj(dict_ids.get("CNPJCLASSE")),
        posicoes=tuple(
            _read_position(element_balance)
            for element_balance in element_report.findall("./{*}SubAcctDtls/{*}BalForSubAcct")
        ),
        cotas_adicionais=tuple(_read_quota(element_extra) for element_extra in list_headers[1:]),
    )


@type_checker
def _read_quota(element_header: Element) -> Quota:
    """Read an extra ``BalForAcct`` (after the first) as a quota series, class or subclass.

    Parameters
    ----------
    element_header : xml.etree.ElementTree.Element
        A ``BalForAcct`` element.

    Returns
    -------
    Quota
        Its ISIN, CNPJ, name, quota value and quota count.
    """
    dict_ids = _other_ids(_find(element_header, str_path="FinInstrmId"))
    return Quota(
        isin=_text(element_header, str_path="FinInstrmId/ISIN"),
        cnpj=to_cnpj(_first_id(dict_ids, tuple_keys=(*TUPLE_PORTFOLIO_CNPJ, "CNPJCLASSE"))),
        nome=_text(element_header, str_path="FinInstrmId/Desc"),
        valor_cota=_nav(element_header),
        quantidade=_quota_count(element_header),
    )


@type_checker
def _quota_count(element_header: Element | None) -> Decimal | None:
    """Return the quota count (``AggtBal/Qty``) of a ``BalForAcct``.

    Parameters
    ----------
    element_header : xml.etree.ElementTree.Element or None
        A ``BalForAcct`` element; ``None`` gives no count.

    Returns
    -------
    decimal.Decimal or None
        The count, or ``None`` when the block has none.
    """
    return to_decimal(
        _text(element_header, str_path="AggtBal/Qty/Qty/Qty/Unit"), str_field="AggtBal/Qty/Unit"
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
        When a child of the statement or of a ``SubAcctDtls`` is not a known element, or two
        ``BalForAcct`` blocks cannot be told apart.
    """
    list_unknown = _unknown_children(element_report, tuple_known=TUPLE_REPORT_CHILDREN)
    list_unknown += _unknown_in_sub_accounts(element_report)
    if list_unknown:
        raise ValueError(
            f"unknown 5.0 element(s) {', '.join(f'<{str_tag}>' for str_tag in list_unknown)}"
            f" under <{STR_REPORT_TAG}>"
        )
    _check_distinct_headers(element_report)


@type_checker
def _check_first_isins(
    list_items: list[tuple[object, tuple[int, bool | None], Portfolio]],
    *,
    list_reports: list[Element],
) -> None:
    """Refuse pages of one statement whose first ``BalForAcct`` name different ISINs.

    A page with no ISIN is accepted, as the pages of a fund may not all repeat it.

    Parameters
    ----------
    list_items : list of tuple
        Output of the item reader, one per statement.
    list_reports : list of xml.etree.ElementTree.Element
        The statements, in the same order.

    Raises
    ------
    ValueError
        When two pages of one group carry different non-empty first ISINs.
    """
    set_pairs = {
        (tuple_item[0], str_isin)
        for tuple_item, element_report in zip(list_items, list_reports, strict=True)
        if (str_isin := _text(element_report.find("./{*}BalForAcct"), str_path="FinInstrmId/ISIN"))
    }
    list_keys = [obj_key for obj_key, _ in set_pairs]
    if len(list_keys) != len(set(list_keys)):
        raise ValueError("pages of one statement name different ISINs on their first BalForAcct")


@type_checker
def _block_identity(
    element_header: Element | None,
) -> tuple[str | None, tuple[tuple[str, str], ...], str | None]:
    """Return what tells a ``BalForAcct`` apart: its ISIN and sorted ids, else its name.

    Parameters
    ----------
    element_header : xml.etree.ElementTree.Element or None
        A ``BalForAcct`` element.

    Returns
    -------
    tuple
        ``(ISIN, sorted OthrId pairs, name)``; the name only when the block has neither an
        ISIN nor an id, so a spacing or truncation difference in ``Desc`` is harmless.
        The pairs hold non-empty strings only, so they always sort.
    """
    str_isin = _text(element_header, str_path="FinInstrmId/ISIN")
    tuple_pairs = tuple(sorted(_other_id_pairs(_find(element_header, str_path="FinInstrmId"))))
    str_name = _text(element_header, str_path="FinInstrmId/Desc")
    return str_isin, tuple_pairs, None if str_isin or tuple_pairs else str_name


@type_checker
def _check_distinct_headers(element_report: Element) -> None:
    """Require the ``BalForAcct`` blocks of a statement to differ in ISIN, ids or name.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        A ``SctiesBalAcctgRpt`` element.

    Raises
    ------
    ValueError
        When two ``BalForAcct`` blocks carry the same ISIN and identifiers (or the same name,
        when they have neither).
    """
    list_keys = [
        _block_identity(element_header)
        for element_header in element_report.findall("./{*}BalForAcct")
    ]
    if len(set(list_keys)) != len(list_keys):
        raise ValueError(f"<{STR_REPORT_TAG}> has BalForAcct blocks that cannot be told apart")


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
def _level_1(dict_ids: dict[str, str], *, str_label: str) -> str:
    """Return the position's ``TABELA NIVEL 1`` code; ``OTHR`` with a warning when it is absent.

    Parameters
    ----------
    dict_ids : dict[str, str]
        ``OthrId`` values by type.
    str_label : str
        How to name the position in the warning (its ISIN, else its first identifier).

    Returns
    -------
    str
        The code as written, or ``OTHR`` (the ANBIMA catch-all) when the file gives none.
    """
    if STR_LEVEL_1_TABLE not in dict_ids:
        warnings.warn(
            f"position {str_label} has no {STR_LEVEL_1_TABLE}; its type is inferred as OTHR",
            UserWarning,
            stacklevel=3,
        )
        return "OTHR"
    return dict_ids[STR_LEVEL_1_TABLE]


@type_checker
def _side(element_balance: Element, *, str_label: str) -> str | None:
    """Return the position's side (``C`` or ``V``); ``None`` when it is empty or unrecognised.

    An unrecognised ``ShrtLngInd`` keeps the position as read (``None``) and warns, so a short
    position with a misspelled side code is not silently read as unsigned. An absent
    ``ShrtLngInd`` stays silent.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.
    str_label : str
        How to name the position in the warning (its ISIN, else its first identifier).

    Returns
    -------
    str or None
        The side from ``DICT_SIDES``, else ``None``.

    References
    ----------
    .. [1] ANBIMA, "Manual de Layout de Posicao 5.0", ``ShortLong1Code`` (``SHOR``, ``LONG``);
       XSD oracle: https://www.rtm.net.br/ (``semt.003.001.04_BR``).
    """
    str_raw = _text(element_balance, str_path="AggtBal/ShrtLngInd")
    if str_raw is not None and str_raw not in DICT_SIDES:
        warnings.warn(
            f"position {str_label}: ShrtLngInd {str_raw!r} is not one of {sorted(DICT_SIDES)}; "
            "the side is left empty",
            UserWarning,
            stacklevel=3,
        )
    return DICT_SIDES.get(str_raw or "")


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
    str_isin = _text(element_balance, str_path="FinInstrmId/ISIN")
    str_label = str_isin or next(iter(dict_ids.values()), "?")
    str_bloco = _level_1(dict_ids, str_label=str_label)
    str_quantidade = _text(element_balance, str_path="AggtBal/Qty/Qty/Qty/Unit")
    str_nominal = _text(element_balance, str_path="AggtBal/Qty/Qty/Qty/FaceAmt")
    str_tipo_preco, str_preco = _position_price(_price_entries(element_balance))
    str_date_tag, str_vencimento = next(
        (
            (str_path.rpartition("/")[2], str_text)
            for str_path in ("FinInstrmAttrbts/MtrtyDt", "FinInstrmAttrbts/XpryDt")
            if (str_text := _text(element_balance, str_path=str_path)) is not None
        ),
        ("MtrtyDt", None),
    )
    cls_position = Position(
        tipo=str_bloco,
        bloco=str_bloco,
        codigo=_position_code(dict_ids, str_bloco=str_bloco),
        isin=_text(element_balance, str_path="FinInstrmId/ISIN"),
        cnpj=to_cnpj(dict_ids.get("CNPJ")),
        quantidade=to_decimal(str_quantidade, str_field="AggtBal/Qty/Unit"),
        valor_nominal=to_decimal(str_nominal, str_field="AggtBal/Qty/FaceAmt"),
        preco_unitario=to_decimal(str_preco, str_field="PricDtls"),
        tipo_preco=str_tipo_preco,
        valor=_signed_amount(element_balance, str_path="AcctBaseCcyAmts/HldgVal"),
        lado=_side(element_balance, str_label=str_label),
        vencimento=to_date(str_vencimento, str_field=str_date_tag),
        campos={
            **_leaf_fields(element_balance),
            **_typed_prices(element_balance),
            **_currencies(element_balance),
        },
    )
    fn_exposure = _DICT_EXPOSURE_RULES.get(str_bloco, _valor_exposure)
    return replace(cls_position, exposicao=fn_exposure(element_balance, cls_position=cls_position))


@type_checker
def _valor_exposure(element_balance: Element, *, cls_position: Position) -> Decimal | None:
    """Return the position's ``valor``: the exposure of every class but futures and options.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element (unused; shared signature of the exposure rules).
    cls_position : Position
        The position read from it.

    Returns
    -------
    decimal.Decimal or None
        ``valor``.
    """
    return cls_position.valor


@type_checker
def _contract_size(element_balance: Element) -> Decimal | None:
    """Return the ``CtrctSz`` unit count of a position.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.

    Returns
    -------
    decimal.Decimal or None
        The contract size; ``None`` when the file gives none.
    """
    return to_decimal(
        _text(element_balance, str_path="FinInstrmAttrbts/CtrctSz/Unit"), str_field="CtrctSz"
    )


@type_checker
def _future_exposure(element_balance: Element, *, cls_position: Position) -> Decimal | None:
    """Return a future's notional: quantity times market price times ``CtrctSz``.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.
    cls_position : Position
        The position read from it.

    Returns
    -------
    decimal.Decimal or None
        The notional, negative for a short; ``None`` when any factor is absent, or when the
        only price is a curve price (``INDC``): that is not a market price.
    """
    decimal_market = cls_position.preco_unitario if cls_position.tipo_preco == "MRKT" else None
    return notional(
        (cls_position.quantidade, decimal_market, _contract_size(element_balance)),
        str_lado=cls_position.lado,
    )


@type_checker
def _option_exposure(element_balance: Element, *, cls_position: Position) -> Decimal | None:
    """Return an option's plain notional: quantity times strike times ``CtrctSz`` (1 if absent).

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.
    cls_position : Position
        The position read from it.

    Returns
    -------
    decimal.Decimal or None
        The notional, negative for a short; ``None`` when quantity or strike is absent.
    """
    dict_strikes = {
        str_tag: _text(element_balance, str_path=f"FinInstrmAttrbts/{str_tag}/Val/Amt")
        for str_tag in ("StrkPric", "ExrcPric")
    }
    str_field = next(
        (str_tag for str_tag, str_text in dict_strikes.items() if str_text), "StrkPric"
    )
    decimal_size = _contract_size(element_balance)
    if decimal_size is None:
        decimal_size = Decimal(1)
    return notional(
        (
            cls_position.quantidade,
            to_decimal(dict_strikes[str_field], str_field=str_field),
            decimal_size,
        ),
        str_lado=cls_position.lado,
    )


_DICT_EXPOSURE_RULES = {"FUTU": _future_exposure, "OPTN": _option_exposure}


@type_checker
def _price_entries(element_balance: Element) -> dict[str, Element]:
    """Return the position's ``PricDtls`` entries by their ``Tp/Cd`` price type.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.

    Returns
    -------
    dict[str, xml.etree.ElementTree.Element]
        The first entry of each type (the entries are reversed into the dict so an earlier one
        overwrites a later one); an entry without a type is left out.
    """
    list_typed = [
        (str_type, element_price)
        for element_price in element_balance.findall("./{*}PricDtls")
        if (str_type := _text(element_price, str_path="Tp/Cd")) is not None
    ]
    return dict(reversed(list_typed))


@type_checker
def _position_price(dict_entries: dict[str, Element]) -> tuple[str | None, str | None]:
    """Pick the unit price of the position: ``MRKT``, else ``INDC``.

    Parameters
    ----------
    dict_entries : dict[str, xml.etree.ElementTree.Element]
        ``PricDtls`` entries by price type.

    Returns
    -------
    tuple of (str or None, str or None)
        The price type and its amount text; ``(None, None)`` when neither type carries an
        amount. ``OFFR``, ``BIDE`` and the like never become the position's price.
    """
    return next(
        (
            (str_type, str_amount)
            for str_type in TUPLE_PRICE_PREFERENCE
            if (str_amount := _text(dict_entries.get(str_type), str_path="Val/Amt")) is not None
        ),
        (None, None),
    )


@type_checker
def _typed_prices(element_balance: Element) -> dict[str, str]:
    """Return every priced ``PricDtls`` amount by its price type, for ``campos``.

    The price that is not ``preco_unitario`` (``OFFR``, ``BIDE``...) stays reachable by type
    instead of by its position among the repeated ``PricDtls``.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.

    Returns
    -------
    dict[str, str]
        ``PricDtls[T]/Val/Amt`` and, when the amount has one, ``PricDtls[T]/Val/Amt@Ccy``.
    """
    dict_fields: dict[str, str] = {}
    for str_type, element_price in _price_entries(element_balance).items():
        dict_fields.update(_amount_fields(str_type=str_type, element_price=element_price))
    return dict_fields


@type_checker
def _amount_fields(*, str_type: str, element_price: Element) -> dict[str, str]:
    """Return the ``campos`` entries of one ``PricDtls``: its amount and the amount's currency.

    Parameters
    ----------
    str_type : str
        The entry's price type.
    element_price : xml.etree.ElementTree.Element
        A ``PricDtls`` element.

    Returns
    -------
    dict[str, str]
        ``PricDtls[T]/Val/Amt`` and ``PricDtls[T]/Val/Amt@Ccy`` when it has a currency; empty
        when the entry carries no amount.
    """
    str_amount = _text(element_price, str_path="Val/Amt")
    if str_amount is None:
        return {}
    str_path = f"PricDtls[{str_type}]/Val/Amt"
    dict_attrib = getattr(_find(element_price, str_path="Val/Amt"), "attrib", {})
    return {str_path: str_amount} | {
        f"{str_path}@Ccy": str_ccy for str_ccy in (dict_attrib.get("Ccy"),) if str_ccy
    }


@type_checker
def _currencies(element_balance: Element) -> dict[str, str]:
    """Return the ``Ccy`` of the holding value, when present.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.

    Returns
    -------
    dict[str, str]
        ``AcctBaseCcyAmts/HldgVal/Amt@Ccy``, for ``campos``.
    """
    element_amount = _find(element_balance, str_path="AcctBaseCcyAmts/HldgVal/Amt")
    if element_amount is None or "Ccy" not in element_amount.attrib:
        return {}
    return {"AcctBaseCcyAmts/HldgVal/Amt@Ccy": element_amount.attrib["Ccy"]}


@type_checker
def _leaf_fields(element_balance: Element) -> dict[str, str]:
    """Flatten every leaf under a position into ``A/B/C`` paths.

    ``OthrId`` entries are keyed ``OthrId:<type>``; a key seen again gets ``#2``, ``#3``...

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        A ``BalForSubAcct`` element.

    Returns
    -------
    dict[str, str]
        Raw field text by path.
    """
    list_other = [
        (f"OthrId:{str_tipo}", str_id)
        for str_tipo, str_id in _other_id_pairs(_find(element_balance, str_path="FinInstrmId"))
    ]
    return _number_repeats(list_other) | _number_repeats(_leaves(element_balance, str_prefix=""))


@type_checker
def _number_repeats(list_pairs: list[tuple[str, str]]) -> dict[str, str]:
    """Key ``(path, text)`` pairs by path, suffixing a repeated path ``#2``, ``#3``...

    Parameters
    ----------
    list_pairs : list of tuple of (str, str)
        Paths with their text, in document order.

    Returns
    -------
    dict[str, str]
        Text by unique path.
    """
    cls_seen: Counter[str] = Counter()
    dict_fields: dict[str, str] = {}
    for str_path, str_text in list_pairs:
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
