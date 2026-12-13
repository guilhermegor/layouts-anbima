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
from decimal import Decimal
from xml.etree.ElementTree import Element  # noqa: S405 -- annotation only; parsing uses defusedxml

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


STR_REPORT_TAG = "SctiesBalAcctgRpt"
STR_VERSION = "5.0"
STR_LEVEL_1_TABLE = "TABELA NIVEL 1"
TUPLE_CODE_PRIORITY = ("TICKER", "BVMF", "CETI", "SELC", "CODIGOINTERNO", "CONTRATO BTC")
TUPLE_PORTFOLIO_CNPJ = ("CNPJ", "CNPJTITULAR")
TUPLE_FALSE_BOOLEANS = ("false", "0")
DICT_SIDES = {"LONG": "C", "SHRT": "V"}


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
        One portfolio per statement, in file order.
    """
    return [
        _read_report(element_report)
        for element_report in element_root.iter()
        if local_name(element_report.tag) == STR_REPORT_TAG
    ]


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
        When the statement has no ``StmtGnlDtls/StmtDtTm``.
    """
    str_data = _first_text(
        element_report, tuple_paths=("StmtGnlDtls/StmtDtTm/Dt", "StmtGnlDtls/StmtDtTm/DtTm")
    )
    dt_posicao = to_date(str_data, str_field="StmtDtTm")
    if dt_posicao is None:
        raise ValueError(f"<{STR_REPORT_TAG}> has no StmtGnlDtls/StmtDtTm")
    element_header = _find(element_report, str_path="BalForAcct")
    dict_ids = _other_ids(_find(element_header, str_path="FinInstrmId"))
    str_tipo = "carteira" if dict_ids.get("TIPOARQUIVO") == "POSICAOCARTEIRA" else "fundo"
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
    str_bloco = dict_ids.get(STR_LEVEL_1_TABLE, "OTHR")
    str_quantidade = _first_text(
        element_balance, tuple_paths=("AggtBal/Qty/Qty/Qty/Unit", "AggtBal/Qty/Qty/Qty/FaceAmt")
    )
    str_vencimento = _first_text(
        element_balance, tuple_paths=("FinInstrmAttrbts/MtrtyDt", "FinInstrmAttrbts/XpryDt")
    )
    return Position(
        tipo=str_bloco,
        bloco=str_bloco,
        codigo=_position_code(dict_ids, str_bloco=str_bloco),
        isin=_text(element_balance, str_path="FinInstrmId/ISIN"),
        cnpj=to_cnpj(dict_ids.get("CNPJ")),
        quantidade=to_decimal(str_quantidade, str_field="AggtBal/Qty"),
        preco_unitario=to_decimal(
            _text(element_balance, str_path="PricDtls/Val/Amt"), str_field="PricDtls"
        ),
        valor=_signed_amount(element_balance, str_path="AcctBaseCcyAmts/HldgVal"),
        lado=DICT_SIDES.get(_text(element_balance, str_path="AggtBal/ShrtLngInd") or ""),
        vencimento=to_date(str_vencimento, str_field="MtrtyDt"),
        campos=_leaf_fields(element_balance),
    )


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
