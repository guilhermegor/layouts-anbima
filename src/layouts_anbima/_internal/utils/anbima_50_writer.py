"""Write the ANBIMA position file 5.0 in the layout of the Galgo / ANBIMA validator.

The document is the ``GalgoAssBalStmt`` envelope (``SchemaPosicaoAtivos_v2.xsd``) holding the
``head.001.001.01`` business header and the ``semt.003.001.04`` statement, with ANBIMA's
``BalanceForSubAccountBrazil`` extension in its own namespace.

The raw ``Position.campos`` of a position read from a 5.0 file keep the document order of its
leaves, so the writer replays them: a leaf that is already filled in the open instance of its
group starts a new instance of the closest repeatable group (``PricDtls``, ``BalBrkdwn``...).

References
----------
ANBIMA, *Manual de Preenchimento — Arquivo de Posição 5.0* and *Q&A Arquivos de Posição 5.0*,
and the XSDs ``SchemaPosicaoAtivos_v2.xsd``, ``semt.003.001.04_BR.xsd``,
``head.001.001.01.xsd`` and ``SchemaBalanceForSubAccountBrazil.xsd``.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_DOWN, Decimal
from functools import reduce
import re
from xml.etree.ElementTree import (  # noqa: S405 -- building only; parsing uses defusedxml
    Element,
    SubElement,
    register_namespace,
)

from layouts_anbima._internal.utils.anbima_50 import (
    DICT_FILE_TYPES,
    DICT_SIDES,
    STR_LEVEL_1_TABLE,
    STR_POSITION_PRICE_TYPE,
    TUPLE_CODE_PRIORITY,
    local_name,
)
from layouts_anbima._internal.utils.typing import type_checker
from layouts_anbima.portfolio import Portfolio
from layouts_anbima.position import Position


DICT_SIDES_INVERSE = {str_side: str_code for str_code, str_side in DICT_SIDES.items()}
DICT_FILE_TYPES_INVERSE = {str_kind: str_file for str_file, str_kind in DICT_FILE_TYPES.items()}
DICT_NAMESPACES = {
    "galgo": "http://www.sistemagalgo.com/SchemaPosicaoAtivos",
    "doc": "urn:iso:std:iso:20022:tech:xsd:semt.003.001.04",
    "hdr": "urn:iso:std:iso:20022:tech:xsd:head.001.001.01",
    "posatbr": "http://www.anbima.com.br/BalanceForSubAccountBrazil",
}
STR_EXTENSION = "BalForSubAcctBrData"
TUPLE_POSITION_ORDER = (
    "FinInstrmId",
    "FinInstrmAttrbts",
    "InvstmtFndsFinInstrmAttrbts",
    "AddtlDerivAttrbts",
    "AggtBal",
    "SfkpgPlc",
    "CorpActnOptnTp",
    "PricDtls",
    "FXDtls",
    "DaysAcrd",
    "AcctBaseCcyAmts",
    "InstrmCcyAmts",
    "AltrnRptgCcyAmts",
    "QtyBrkdwn",
    "BalBrkdwn",
    "AddtlBalBrkdwn",
    "BalAtSfkpgPlc",
    "HldgAddtlDtls",
    "SplmtryData",
)
DICT_GROUP_ORDER = {
    "AggtBal": ("ShrtLngInd", "Qty"),
    "PricDtls": ("Tp", "Val", "ValTp", "SrcOfPric", "QtnDt"),
}
TUPLE_INSTRUMENT_ORDER = ("ISIN", "OthrId", "Desc")
TUPLE_REPEATABLE = (
    "PricDtls",
    "FXDtls",
    "QtyBrkdwn",
    "BalBrkdwn",
    "AddtlBalBrkdwn",
    "AddtlBalBrkdwnDtls",
    "BalAtSfkpgPlc",
    "UndrlygFinInstrmId",
    "SplmtryData",
    "Pens",
)
DICT_ALIASES = {
    "AggtBal/Qty/Qty/Qty/Unit": "AggtBal/Qty/Qty/Qty/FaceAmt",
    "AggtBal/Qty/Qty/Qty/FaceAmt": "AggtBal/Qty/Qty/Qty/Unit",
    "FinInstrmAttrbts/MtrtyDt": "FinInstrmAttrbts/XpryDt",
    "FinInstrmAttrbts/XpryDt": "FinInstrmAttrbts/MtrtyDt",
}
TUPLE_ALTERNATIVES = ("Cd", "Prtry")
TUPLE_ISO_PARENTS = ("Indx", "Prtry")
TUPLE_CURRENCY_LEAVES = ("Amt", "NtnlCcyAndAmt")
STR_CURRENCY = "BRL"
STR_OTHER_ID = "OthrId:"
STR_QUOTA_KIND = "SHAR"
STR_FUND_SCHEME = "Receita Federal do Brasil"
STR_PAR_VALUE = "PARV"
INT_AMOUNT_INTEGER_DIGITS = 13
INT_AMOUNT_DECIMALS = 5
INT_PRICE_DECIMALS = 13
INT_PRICE_TOTAL_DIGITS = 18
INT_CPF_DIGITS = 11


@type_checker
def build_50_root(cls_portfolio: Portfolio) -> Element:
    """Build the 5.0 document of one portfolio: Galgo envelope, business header and statement.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio to write. It needs ``cnpj``, ``patrimonio_liquido`` and ``valor_cota``,
        which the schema makes mandatory in the fund header.

    Returns
    -------
    xml.etree.ElementTree.Element
        The ``GalgoAssBalStmt`` root.

    Raises
    ------
    ValueError
        When ``cnpj``, ``patrimonio_liquido`` or ``valor_cota`` is missing or ``valor_cota`` is
        zero, a ``Decimal`` is not finite or has more than 13 integer digits, or a position's
        ``lado`` has no 5.0 side, or a borrower's side is undecidable.
    """
    _require(cls_portfolio)
    for str_prefix, str_uri in DICT_NAMESPACES.items():
        register_namespace(str_prefix, str_uri)
    element_root = Element(_qualified("galgo", str_name="GalgoAssBalStmt"))
    _write_leaves(
        SubElement(element_root, _qualified("galgo", str_name="GalgoHdr")),
        list_leaves=[("idMsgSender", _message_id(cls_portfolio))],
        str_prefix="galgo",
    )
    element_message = SubElement(element_root, _qualified("galgo", str_name="BsnsMsg"))
    _write_leaves(
        SubElement(element_message, _qualified("hdr", str_name="AppHdr")),
        list_leaves=_header_leaves(cls_portfolio),
        str_prefix="hdr",
    )
    element_report = SubElement(
        SubElement(element_message, _qualified("doc", str_name="Document")),
        _qualified("doc", str_name="SctiesBalAcctgRpt"),
    )
    _write_statement(element_report, cls_portfolio=cls_portfolio)
    return element_root


@type_checker
def _missing(dict_values: dict[str, object]) -> list[str]:
    """Return the keys whose value is ``None`` or an empty string.

    Parameters
    ----------
    dict_values : dict[str, object]
        Values by name.

    Returns
    -------
    list of str
        The names that have no value.
    """
    return [str_key for str_key, value in dict_values.items() if value is None or value == ""]


@type_checker
def _require(cls_portfolio: Portfolio) -> None:
    """Refuse a portfolio that lacks what the 5.0 header makes mandatory.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio.

    Raises
    ------
    ValueError
        When ``cnpj``, ``patrimonio_liquido`` or ``valor_cota`` is missing, or ``valor_cota``
        is zero (the quota count of the header is the net asset value over the quota value).
    """
    list_missing = _missing(
        {
            "cnpj": cls_portfolio.cnpj,
            "patrimonio_liquido": cls_portfolio.patrimonio_liquido,
            "valor_cota": cls_portfolio.valor_cota,
        }
    )
    if list_missing or not cls_portfolio.valor_cota:
        raise ValueError(
            f"write_50 needs cnpj, patrimonio_liquido and a non-zero valor_cota "
            f"(missing or zero: {list_missing or ['valor_cota']})"
        )


@type_checker
def _qualified(str_prefix: str, *, str_name: str) -> str:
    """Return the ``{namespace}name`` tag of a prefix in ``DICT_NAMESPACES``.

    Parameters
    ----------
    str_prefix : str
        A key of ``DICT_NAMESPACES``.
    str_name : str
        Local name.

    Returns
    -------
    str
        The Clark-notation tag.
    """
    return f"{{{DICT_NAMESPACES[str_prefix]}}}{str_name}"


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
def _amount_text(decimal_value: Decimal, *, int_decimals: int = INT_AMOUNT_DECIMALS) -> str:
    """Format a financial amount for the 5.0 schema: 13 integer digits, capped decimal places.

    Excess decimal places are cut (``ROUND_DOWN``), never rounded up. The default cap fits the
    plain amount types; ``PricDtls/Val/Amt`` goes through ``_price_text``.

    Parameters
    ----------
    decimal_value : decimal.Decimal
        The amount.
    int_decimals : int
        Most decimal places kept.

    Returns
    -------
    str
        Positional text with at most ``int_decimals`` decimal places.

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
        decimal_value.quantize(Decimal(1).scaleb(-int_decimals), rounding=ROUND_DOWN)
        if len(str_text.partition(".")[2]) > int_decimals
        else decimal_value
    )


@type_checker
def _price_text(decimal_value: Decimal) -> str:
    """Format ``PricDtls/Val/Amt``: 13 decimal places, 18 digits in total.

    The schema type limits both ``fractionDigits`` (13) and ``totalDigits`` (18), so a large
    integer part leaves fewer decimal places. Excess places are cut (``ROUND_DOWN``).

    Parameters
    ----------
    decimal_value : decimal.Decimal
        The price or quota value.

    Returns
    -------
    str
        Positional text within both limits.

    Raises
    ------
    ValueError
        When the number is not finite or its integer part has more than 13 digits.
    """
    int_integer_digits = max(decimal_value.adjusted() + 1, 1)
    return _amount_text(
        decimal_value,
        int_decimals=min(INT_PRICE_DECIMALS, INT_PRICE_TOTAL_DIGITS - int_integer_digits),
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
def _steps(str_path: str) -> tuple[str, ...]:
    """Split a ``campos`` path into its local names, dropping a ``#n`` suffix.

    Parameters
    ----------
    str_path : str
        Path such as ``PricDtls/Tp/Cd`` or ``PricDtls/Tp/Cd#2``.

    Returns
    -------
    tuple of str
        The local names.
    """
    return tuple(str_path.partition("#")[0].split("/"))


@type_checker
def _prefix(tuple_steps: tuple[str, ...], *, int_index: int, str_base: str) -> str:
    """Return the namespace prefix of one step of a path.

    Everything from ``BalForSubAcctBrData`` on is in ``posatbr``, except the identification of
    an index (``Indx/Prtry/<child>``), which the ANBIMA schema takes from ``semt.003.001.04``.

    Parameters
    ----------
    tuple_steps : tuple of str
        Local names of the path.
    int_index : int
        Position of the step.
    str_base : str
        Prefix of the steps outside the ANBIMA extension.

    Returns
    -------
    str
        A key of ``DICT_NAMESPACES``.
    """
    int_ext = (
        tuple_steps.index(STR_EXTENSION) if STR_EXTENSION in tuple_steps else len(tuple_steps)
    )
    bool_iso_id = tuple_steps[max(int_index - 2, 0) : int_index] == TUPLE_ISO_PARENTS
    return "doc" if bool_iso_id else ("posatbr" if int_index >= int_ext else str_base)


@type_checker
def _tags(tuple_steps: tuple[str, ...], *, str_base: str) -> tuple[str, ...]:
    """Qualify each step of a path with its namespace.

    Parameters
    ----------
    tuple_steps : tuple of str
        Local names of a path.
    str_base : str
        Namespace prefix of the steps outside the ANBIMA extension.

    Returns
    -------
    tuple of str
        Clark-notation tags.
    """
    return tuple(
        _qualified(_prefix(tuple_steps, int_index=int_index, str_base=str_base), str_name=str_name)
        for int_index, str_name in enumerate(tuple_steps)
    )


@type_checker
def _last(element_parent: Element, *, str_tag: str) -> Element | None:
    """Return the last child with a tag, the open instance of a repeated group.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        The parent.
    str_tag : str
        Clark-notation tag.

    Returns
    -------
    xml.etree.ElementTree.Element or None
        The last such child, or ``None``.
    """
    return next(iter(reversed(element_parent.findall(str_tag))), None)


@type_checker
def _slots(element_parent: Element, *, str_tag: str) -> list[Element]:
    """Return the open instance of a tag, or of its alternative when it is ``Cd`` or ``Prtry``.

    ``Cd`` and ``Prtry`` are the two arms of one choice, so either one fills the slot.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        The parent.
    str_tag : str
        Clark-notation tag.

    Returns
    -------
    list of xml.etree.ElementTree.Element
        The last instance of each arm that is present.
    """
    str_name = local_name(str_tag)
    tuple_names = TUPLE_ALTERNATIVES if str_name in TUPLE_ALTERNATIVES else (str_name,)
    list_found = [
        _last(element_parent, str_tag=_alike(str_tag, str_name=str_arm)) for str_arm in tuple_names
    ]
    return [element_found for element_found in list_found if element_found is not None]


@type_checker
def _exists(element_parent: Element, *, tuple_tags: tuple[str, ...]) -> bool:
    """Return whether the open instances already hold the whole path.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        Where the path starts.
    tuple_tags : tuple of str
        Clark-notation tags of the path.

    Returns
    -------
    bool
        ``True`` when every step is found, each in the last instance of its parent.
    """
    list_next = [] if not tuple_tags else _slots(element_parent, str_tag=tuple_tags[0])
    bool_other_arm = bool(list_next) and local_name(list_next[0].tag) != local_name(tuple_tags[0])
    return not tuple_tags or (
        bool(list_next) and (bool_other_arm or _exists(list_next[0], tuple_tags=tuple_tags[1:]))
    )


@type_checker
def _alike(str_tag: str, *, str_name: str) -> str:
    """Return the tag with another local name in the same namespace.

    Parameters
    ----------
    str_tag : str
        Clark-notation tag.
    str_name : str
        New local name.

    Returns
    -------
    str
        The tag of ``str_name`` in the namespace of ``str_tag``.
    """
    return f"{str_tag.rpartition('}')[0]}}}{str_name}"


@type_checker
def _enter(  # noqa: PLR0917 -- functools.reduce calls it with two positional arguments
    element_parent: Element, str_tag: str, /
) -> Element:
    """Return the last child with the tag, creating it when there is none.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        The parent.
    str_tag : str
        Clark-notation tag.

    Returns
    -------
    xml.etree.ElementTree.Element
        The open instance.
    """
    list_found = element_parent.findall(str_tag)
    return list_found[-1] if list_found else SubElement(element_parent, str_tag)


@type_checker
def _fresh_index(tuple_steps: tuple[str, ...]) -> int:
    """Return the step that starts a new instance: the deepest repeatable one, else the leaf.

    Parameters
    ----------
    tuple_steps : tuple of str
        Local names of the path.

    Returns
    -------
    int
        Index into the path.
    """
    return max(
        (
            int_index
            for int_index, str_name in enumerate(tuple_steps)
            if str_name in TUPLE_REPEATABLE
        ),
        default=len(tuple_steps) - 1,
    )


@type_checker
def _walk_fresh(
    element_parent: Element, *, tuple_tags: tuple[str, ...], int_fresh: int
) -> Element:
    """Walk the path, creating a new element at ``int_fresh`` and below.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        Where the path starts.
    tuple_tags : tuple of str
        Clark-notation tags of the path.
    int_fresh : int
        Index of the step that opens a new instance.

    Returns
    -------
    xml.etree.ElementTree.Element
        The last element of the path.
    """
    element_new = SubElement(
        reduce(_enter, tuple_tags[:int_fresh], element_parent), tuple_tags[int_fresh]
    )
    return reduce(_enter, tuple_tags[int_fresh + 1 :], element_new)


@type_checker
def _default_attributes(tuple_steps: tuple[str, ...]) -> dict[str, str]:
    """Return the attributes a leaf gets by default: ``Ccy`` on an amount outside the extension.

    Parameters
    ----------
    tuple_steps : tuple of str
        Local names of the leaf's path.

    Returns
    -------
    dict[str, str]
        ``{"Ccy": "BRL"}`` for an amount, else empty.
    """
    bool_amount = tuple_steps[-1] in TUPLE_CURRENCY_LEAVES and STR_EXTENSION not in tuple_steps
    return {"Ccy": STR_CURRENCY} if bool_amount else {}


@type_checker
def _put(element_parent: Element, *, str_path: str, str_text: str, str_base: str) -> Element:
    """Set the text at a path, replaying the leaves of a repeated group in order.

    Amounts (``Amt``, ``NtnlCcyAndAmt``) get the default currency; ``_write_currencies`` then
    sets the ones the file carried.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        Where the path starts.
    str_path : str
        ``/``-separated local names; a ``#n`` suffix is ignored.
    str_text : str
        Text of the last element.
    str_base : str
        Namespace prefix of the steps outside the ANBIMA extension.

    Returns
    -------
    xml.etree.ElementTree.Element
        The last element.
    """
    tuple_steps = _steps(str_path)
    tuple_tags = _tags(tuple_steps, str_base=str_base)
    if _exists(element_parent, tuple_tags=tuple_tags):
        element_leaf = _walk_fresh(
            element_parent, tuple_tags=tuple_tags, int_fresh=_fresh_index(tuple_steps)
        )
    else:
        element_leaf = reduce(_enter, tuple_tags, element_parent)
    element_leaf.text = str_text
    element_leaf.attrib.update(_default_attributes(tuple_steps))
    return element_leaf


@type_checker
def _write_leaves(
    element_parent: Element, *, list_leaves: list[tuple[str, str]], str_prefix: str = "doc"
) -> None:
    """Write every ``(path, text)`` leaf under a parent, in order.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        Where the paths start.
    list_leaves : list of tuple of (str, str)
        Leaves, in order.
    str_prefix : str
        Namespace prefix of the steps.
    """
    for str_path, str_text in list_leaves:
        _put(element_parent, str_path=str_path, str_text=str_text, str_base=str_prefix)


@type_checker
def _present(dict_values: dict[str, str | None]) -> dict[str, str]:
    """Keep the entries that have text: neither ``None`` nor empty.

    Parameters
    ----------
    dict_values : dict[str, str or None]
        Candidate text by key.

    Returns
    -------
    dict[str, str]
        The entries that have text.
    """
    return {str_key: str_text for str_key, str_text in dict_values.items() if str_text}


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
def _scheme(str_holder: str) -> str:
    """Return the id scheme of a holder: ``CPF`` up to 11 digits, else ``CNPJ``.

    Parameters
    ----------
    str_holder : str
        CPF or CNPJ without mask.

    Returns
    -------
    str
        ``CPF`` or ``CNPJ``.
    """
    return "CPF" if len(str_holder) <= INT_CPF_DIGITS else "CNPJ"


@type_checker
def _message_id(cls_portfolio: Portfolio) -> str:
    """Return the business message id: kind, holder and date, e.g. ``FD<cnpj>_<yyyymmdd>``.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio.

    Returns
    -------
    str
        The id, at most 35 characters.
    """
    str_kind = "CT" if cls_portfolio.tipo_carteira == "carteira" else "FD"
    str_date = _iso_date(cls_portfolio.data_posicao).replace("-", "")
    return f"{str_kind}{cls_portfolio.cnpj}_{str_date}"


@type_checker
def _party_leaves(str_tag: str, *, str_cnpj: str | None) -> list[tuple[str, str]]:
    """Return the leaves of a business header party: its CNPJ, or an empty ``OrgId``.

    ``Fr`` and ``To`` are mandatory in ``head.001.001.01``.

    Parameters
    ----------
    str_tag : str
        ``Fr`` or ``To``.
    str_cnpj : str or None
        The party's CNPJ, when known.

    Returns
    -------
    list of tuple of (str, str)
        The leaves.
    """
    str_base = f"{str_tag}/OrgId"
    return (
        [(str_base, "")]
        if not str_cnpj
        else [
            (f"{str_base}/Id/OrgId/Othr/Id", str_cnpj),
            (f"{str_base}/Id/OrgId/Othr/SchmeNm/Cd", "CNPJ"),
        ]
    )


@type_checker
def _header_leaves(cls_portfolio: Portfolio) -> list[tuple[str, str]]:
    """Return the ``head.001.001.01`` business application header leaves.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio; its administrator is ``Fr`` and its manager ``To``.

    Returns
    -------
    list of tuple of (str, str)
        Leaves in schema order.
    """
    return [
        *_party_leaves("Fr", str_cnpj=cls_portfolio.cnpj_administrador),
        *_party_leaves("To", str_cnpj=cls_portfolio.cnpj_gestor),
        ("BizMsgIdr", _message_id(cls_portfolio)),
        ("MsgDefIdr", "semt.003.001.04"),
        ("BizSvc", "ARQUIVO DE POSICAO 5.00"),
        ("CreDt", f"{_iso_date(cls_portfolio.data_posicao)}T00:00:00Z"),
    ]


@type_checker
def _holder_leaves(str_path: str, *, str_cnpj: str) -> list[tuple[str, str]]:
    """Return the ``PrtryId`` leaves (id, issuer, scheme) of a statement holder.

    Parameters
    ----------
    str_path : str
        Path of the holder, e.g. ``AcctOwnr``.
    str_cnpj : str
        CPF or CNPJ without mask.

    Returns
    -------
    list of tuple of (str, str)
        The leaves.
    """
    return [
        (f"{str_path}/PrtryId/Id", str_cnpj),
        (f"{str_path}/PrtryId/Issr", STR_FUND_SCHEME),
        (f"{str_path}/PrtryId/SchmeNm", _scheme(str_cnpj)),
    ]


@type_checker
def _account_leaves(cls_portfolio: Portfolio) -> list[tuple[str, str]]:
    """Return the statement leaves up to the safekeeping account.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio, with a ``cnpj``; its ``cnpj_administrador`` becomes the account owner
        and its ``cnpj_gestor`` the account servicer.

    Returns
    -------
    list of tuple of (str, str)
        Leaves in schema order.
    """
    str_cnpj = str(cls_portfolio.cnpj)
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
        *(
            _holder_leaves("AcctOwnr", str_cnpj=cls_portfolio.cnpj_administrador)
            if cls_portfolio.cnpj_administrador
            else []
        ),
        *(
            _holder_leaves("AcctSvcr", str_cnpj=cls_portfolio.cnpj_gestor)
            if cls_portfolio.cnpj_gestor
            else []
        ),
        ("SfkpgAcct/Id", str_cnpj),
        ("SfkpgAcct/Tp/Prtry/Id", _scheme(str_cnpj)),
        ("SfkpgAcct/Tp/Prtry/Issr", STR_FUND_SCHEME),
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
    _write_leaves(element_report, list_leaves=_account_leaves(cls_portfolio))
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
    str_cnpj = str(cls_portfolio.cnpj)
    list_leaves = [
        ("SfkpgAcct/Id", str_cnpj),
        ("SfkpgAcct/Tp/Prtry/Id", _scheme(str_cnpj)),
        ("SfkpgAcct/Tp/Prtry/Issr", STR_FUND_SCHEME),
        ("SfkpgAcct/Nm", (cls_portfolio.nome or str_cnpj)[:70]),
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
def _fund_quota_count(cls_portfolio: Portfolio) -> Decimal:
    """Return the quota count of the header: ``quantidade``, else the NAV over the quota value.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio, with ``patrimonio_liquido`` and a non-zero ``valor_cota``.

    Returns
    -------
    decimal.Decimal
        ``quantidade`` when set; otherwise the net asset value over the quota value, as exact as
        the context precision allows.
    """
    if cls_portfolio.quantidade is not None:
        return cls_portfolio.quantidade
    return (cls_portfolio.patrimonio_liquido or Decimal(0)) / (
        cls_portfolio.valor_cota or Decimal(1)
    )


@type_checker
def _account_fields(cls_portfolio: Portfolio) -> dict[str, str | None]:
    """Return the ``BalForAcct`` header as ``campos``-style fields.

    A managed portfolio is flagged ``TIPOARQUIVO = POSICAOCARTEIRA`` and keyed by
    ``CNPJTITULAR`` (``CPFTITULAR`` for a person), a fund ``POSICAOFUNDO`` and ``CNPJ``, the
    markers the reader looks for; a portfolio of unknown kind gets no ``TIPOARQUIVO``.
    ``CNPJCASCA`` and ``CNPJCLASSE`` are written when set, and then ``CNPJ`` only when it is
    not already what the reader takes from them, as the manual keeps ``CNPJ`` for funds not
    adapted to CVM 175.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio.

    Returns
    -------
    dict[str, str or None]
        Text by ``A/B/C`` path or ``OthrId:<type>``.
    """
    bool_person = cls_portfolio.tipo_carteira == "carteira" or (
        cls_portfolio.tipo_carteira != "fundo" and _scheme(str(cls_portfolio.cnpj)) == "CPF"
    )
    bool_fund = not bool_person
    decimal_pl = cls_portfolio.patrimonio_liquido or Decimal(0)
    bool_implied = bool_fund and cls_portfolio.cnpj == (
        cls_portfolio.cnpj_classe or cls_portfolio.cnpj_casca
    )
    return {
        f"{STR_OTHER_ID}{'CNPJ' if bool_fund else _scheme(str(cls_portfolio.cnpj)) + 'TITULAR'}": (
            None if bool_implied else cls_portfolio.cnpj
        ),
        f"{STR_OTHER_ID}CNPJCASCA": cls_portfolio.cnpj_casca,
        f"{STR_OTHER_ID}CNPJCLASSE": cls_portfolio.cnpj_classe,
        f"{STR_OTHER_ID}TIPOARQUIVO": DICT_FILE_TYPES_INVERSE.get(
            cls_portfolio.tipo_carteira or ""
        ),
        "FinInstrmId/ISIN": cls_portfolio.isin,
        "FinInstrmId/Desc": cls_portfolio.nome,
        "AggtBal/ShrtLngInd": "LONG",
        "AggtBal/Qty/Qty/Qty/Unit": _amount_text(_fund_quota_count(cls_portfolio)),
        "PricDtls/Tp/Cd": "NAVL",
        "PricDtls/Val/Amt": _price_text(cls_portfolio.valor_cota or Decimal(0)),
        "PricDtls/ValTp/ValTp": STR_PAR_VALUE,
        **dict(_amount_leaves("AcctBaseCcyAmts/HldgVal", decimal_value=decimal_pl)),
    }


@type_checker
def _write_account(element_report: Element, *, cls_portfolio: Portfolio) -> None:
    """Write the ``BalForAcct`` header: ids, name, quota count and value, net asset value.

    Parameters
    ----------
    element_report : xml.etree.ElementTree.Element
        The statement element.
    cls_portfolio : Portfolio
        The portfolio.
    """
    _write_fields(
        SubElement(element_report, _qualified("doc", str_name="BalForAcct")),
        dict_fields=_present(_account_fields(cls_portfolio)),
    )


@type_checker
def _write_other_ids(element_instrument: Element, *, list_ids: list[tuple[str, str]]) -> None:
    """Append an ``OthrId`` (``Id`` and ``Tp/Prtry``) per identifier to a ``FinInstrmId``.

    Parameters
    ----------
    element_instrument : xml.etree.ElementTree.Element
        The ``FinInstrmId`` element.
    list_ids : list of tuple of (str, str)
        ``(type, identifier)`` pairs, e.g. ``("TICKER", "PETR4")``; a type may repeat.
    """
    for str_type, str_id in list_ids:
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
        ``LONG`` or ``SHOR``.

    Raises
    ------
    ValueError
        When the side is neither.
    """
    try:
        return DICT_SIDES_INVERSE[str_lado]
    except KeyError:
        raise ValueError(f"lado {str_lado!r} has no 5.0 side (ShrtLngInd)") from None


@type_checker
def _accept_side(str_lado: str | None) -> None:
    """Accept any ``lado``: a position with no loan leg has nothing to check here.

    Parameters
    ----------
    str_lado : str or None
        The position's side.
    """


@type_checker
def _check_borrower_side(str_lado: str | None) -> None:
    """Refuse a borrower with no side: held versus sold is not ours to guess.

    Parameters
    ----------
    str_lado : str or None
        The borrower's side.

    Raises
    ------
    ValueError
        When ``lado`` is ``None``.
    """
    if str_lado is None:
        raise ValueError(
            "borrower (tomador) side is undecidable: lado is None, set lado to C (held) or "
            "V (sold) -- the 5.0 writer does not guess it"
        )


@type_checker
def _check_lender_side(str_lado: str | None) -> None:
    """Refuse a short lender: the lender holds a claim, so it is long.

    Parameters
    ----------
    str_lado : str or None
        The lender's side.

    Raises
    ------
    ValueError
        When ``lado`` is neither ``None`` nor ``C``.
    """
    if str_lado not in {None, "C"}:
        raise ValueError(f"lender (doador) is LONG, but lado is {str_lado!r}")


_DICT_LEG_CHECKS = {"tomador": _check_borrower_side, "doador": _check_lender_side}


@type_checker
def _shrt_lng_ind(cls_position: Position) -> str | None:
    """Return the ``ShrtLngInd`` of a position, honouring its securities-lending leg.

    ANBIMA 5.0 manual, Anexo VIII (Operacao Emprestimo de Ativos), fixes only the borrower: held
    is ``LONG`` and sold is ``SHOR``. The lender is ours to read (the manual is silent): the
    lender holds a claim on the asset, so ``LONG``.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    str or None
        ``LONG`` or ``SHOR``; ``None`` for a position with no side.

    Raises
    ------
    ValueError
        When ``lado`` has no 5.0 side, a borrower's ``lado`` is unknown (neither held nor sold
        is known, so the writer does not guess), or a lender's ``lado`` is short.
    """
    str_lado, str_leg = cls_position.lado, cls_position.ponta_emprestimo
    _DICT_LEG_CHECKS.get(str_leg or "", _accept_side)(str_lado)
    str_effective = "C" if str_leg == "doador" else str_lado
    return None if str_effective is None else _side_text(str_effective)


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
def _face_amount(cls_position: Position) -> str | None:
    """Return the nominal amount to write as ``FaceAmt``, when there is no unit count.

    ``Unit`` and ``FaceAmt`` are alternatives of one choice, so a position with a unit count is
    written with it and its ``valor_nominal`` stays out.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    str or None
        The amount, or ``None`` when there is none or the position has a unit count.
    """
    return (
        None
        if cls_position.quantidade is not None or cls_position.valor_nominal is None
        else _amount_text(cls_position.valor_nominal)
    )


@type_checker
def _price_fields(cls_position: Position) -> dict[str, str | None]:
    """Return the price group (type, amount, value type) of a position.

    The type is ``tipo_preco``, ``MRKT`` when the position gives none.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    dict[str, str or None]
        The three leaves, empty of text when there is no price.
    """
    bool_price = cls_position.preco_unitario is not None
    return {
        "PricDtls/Tp/Cd": (cls_position.tipo_preco or STR_POSITION_PRICE_TYPE)
        if bool_price
        else None,
        "PricDtls/Val/Amt": (
            None
            if cls_position.preco_unitario is None
            else _price_text(cls_position.preco_unitario)
        ),
        "PricDtls/ValTp/ValTp": STR_PAR_VALUE if bool_price else None,
    }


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
            "AggtBal/Qty/Qty/Qty/FaceAmt": _face_amount(cls_position),
            **_price_fields(cls_position),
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
        When ``lado`` has no 5.0 side, or a loan leg gives none (``_shrt_lng_ind``).
    """
    return {
        **dict(_amount_leaves("AcctBaseCcyAmts/HldgVal", decimal_value=cls_position.valor)),
        **_present({"AggtBal/ShrtLngInd": _shrt_lng_ind(cls_position)}),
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
        Empty when there is no code, a priority id is already there, or the code is the CNPJ
        of a quota (read back from it); else the one entry.
    """
    bool_has = any(f"{STR_OTHER_ID}{str_key}" in dict_fields for str_key in TUPLE_CODE_PRIORITY)
    bool_quota = cls_position.tipo == STR_QUOTA_KIND and cls_position.codigo == dict_fields.get(
        f"{STR_OTHER_ID}CNPJ"
    )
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
        When ``lado`` has no 5.0 side, or a loan leg gives none (``_shrt_lng_ind``).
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
def _id_entries(dict_fields: dict[str, str]) -> list[tuple[str, str]]:
    """Return the ``OthrId:<type>`` fields as ``(type, identifier)`` pairs.

    The reader keys a repeated type ``OthrId:<type>#2``, ``#3``...; the suffix is dropped.

    Parameters
    ----------
    dict_fields : dict[str, str]
        Fields of a position.

    Returns
    -------
    list of tuple of (str, str)
        Type and identifier, in field order.
    """
    return [
        (_unrepeated(str_key, dict_fields=dict_fields).removeprefix(STR_OTHER_ID), str_text)
        for str_key, str_text in dict_fields.items()
        if str_key.startswith(STR_OTHER_ID)
    ]


@type_checker
def _unrepeated(str_key: str, *, dict_fields: dict[str, str]) -> str:
    """Drop the reader's ``#n`` repeat suffix, only when the unsuffixed key is also a field.

    Parameters
    ----------
    str_key : str
        An ``OthrId:<type>`` key.
    dict_fields : dict[str, str]
        Fields of a position.

    Returns
    -------
    str
        The key without a repeat suffix; a lone type that ends in ``#n`` stays whole.
    """
    str_base = re.sub(r"#\d+$", "", str_key)
    return str_base if str_base in dict_fields else str_key


@type_checker
def _plain_leaves(dict_fields: dict[str, str]) -> list[tuple[str, str]]:
    """Return the plain ``A/B/C`` leaves: not ``OthrId:<type>``, ``path@Attr`` or ``Group[T]/...``.

    A ``Group[T]/...`` field (``PricDtls[OFFR]/Val/Amt``) is the reader's by-type copy of a leaf
    the positional fields already carry.

    Parameters
    ----------
    dict_fields : dict[str, str]
        Fields of a position.

    Returns
    -------
    list of tuple of (str, str)
        Leaves in field order.
    """
    return [
        (str_key, str_text)
        for str_key, str_text in dict_fields.items()
        if not str_key.startswith(STR_OTHER_ID)
        and "@" not in str_key
        and not str_key.startswith("PricDtls[")
    ]


@type_checker
def _write_fields(element_balance: Element, *, dict_fields: dict[str, str]) -> None:
    """Write the fields of a ``BalForSubAcct`` or ``BalForAcct``, children in the XSD order.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        The empty balance element.
    dict_fields : dict[str, str]
        Text by ``A/B/C`` path or ``OthrId:<type>``; ``path@Attr`` entries set an attribute.
    """
    element_instrument = _enter(element_balance, _qualified("doc", str_name="FinInstrmId"))
    _write_other_ids(element_instrument, list_ids=_id_entries(dict_fields))
    _write_leaves(element_balance, list_leaves=_plain_leaves(dict_fields))
    _write_currencies(element_balance, dict_fields=dict_fields)
    _sort_groups(element_balance)
    _sort_children(element_balance, tuple_order=TUPLE_POSITION_ORDER)
    _sort_children(element_instrument, tuple_order=TUPLE_INSTRUMENT_ORDER)


@type_checker
def _write_balance(element_balance: Element, *, cls_position: Position) -> None:
    """Write one ``BalForSubAcct`` from a position.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        The empty ``BalForSubAcct`` element.
    cls_position : Position
        The position.
    """
    _write_fields(element_balance, dict_fields=_position_fields(cls_position))


@type_checker
def _qualified_group(element_balance: Element, *, str_step: str) -> list[Element]:
    """Return the groups a ``Group[TYPE]`` step stands for: the ``PricDtls`` of that price type.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        The balance element.
    str_step : str
        ``PricDtls`` or ``PricDtls[MRKT]``.

    Returns
    -------
    list of xml.etree.ElementTree.Element
        The matching groups, in order.
    """
    str_name, _, str_type = str_step.partition("[")
    return [
        element_group
        for element_group in element_balance.findall(f"./{{*}}{str_name}")
        if not str_type or element_group.findtext("./{*}Tp/{*}Cd") == str_type.rstrip("]")
    ]


@type_checker
def _target(element_balance: Element, *, str_path: str) -> Element | None:
    """Find the element a ``path@Attr`` key points at, honouring a ``Group[TYPE]`` first step.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        The balance element.
    str_path : str
        Path of the element, e.g. ``PricDtls[MRKT]/Val/Amt``.

    Returns
    -------
    xml.etree.ElementTree.Element or None
        The first match, or ``None`` when the group or the element is missing.
    """
    str_first, _, str_rest = str_path.partition("/")
    str_query = "./" + "/".join(f"{{*}}{str_name}" for str_name in str_rest.split("/"))
    list_found = [
        element_found
        for element_group in _qualified_group(element_balance, str_step=str_first)
        if (element_found := element_group.find(str_query)) is not None
    ]
    return list_found[0] if list_found else None


@type_checker
def _write_currencies(element_balance: Element, *, dict_fields: dict[str, str]) -> None:
    """Set the ``Ccy`` the reader kept in ``campos`` (``path@Ccy``) on the amounts written.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        The balance element, already holding its amounts.
    dict_fields : dict[str, str]
        Fields of the position.
    """
    for str_key in filter(lambda str_key: "@" in str_key, dict_fields):
        str_path, _, str_attr = str_key.partition("@")
        _set_attribute(
            _target(element_balance, str_path=str_path),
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
    """Order the children of ``AggtBal`` and every ``PricDtls`` as the XSD does.

    Parameters
    ----------
    element_balance : xml.etree.ElementTree.Element
        The balance element.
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
