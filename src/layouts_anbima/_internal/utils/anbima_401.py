"""Read and write the ANBIMA position file 4.01 (``arquivoposicao_4_01``).

Blocks with no ANBIMA level-1 code of their own (``participacoes``, ``fidc``) map to ``OTHR``.

References
----------
ANBIMA, *Manual de Preenchimento — Arquivo de Posição 4.01*, and the ``sPosicao_401.xsd`` XSD.

ANBIMA, *Manual de Preenchimento — Arquivo de Posição 4.01*, "Seção Header (Fundo)": ``isin`` is
the fund ISIN and ``quantidade`` the "estoque de cotas na Data Posição", read into
``Portfolio.isin`` and ``Portfolio.quantidade``; only the fund header carries them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, localcontext
from functools import reduce
from typing import cast
import warnings
from xml.etree.ElementTree import (  # noqa: S405 -- building only; parsing uses defusedxml
    Element,
    SubElement,
)

from layouts_anbima._internal.utils.anbima_50 import local_name
from layouts_anbima._internal.utils.anbima_values import (
    CTX_EXACT,
    notional,
    to_cnpj,
    to_date,
    to_decimal,
    to_holder_id,
    to_text,
)
from layouts_anbima._internal.utils.typing import TypeChecker, type_checker
from layouts_anbima.portfolio import Portfolio
from layouts_anbima.position import Position


STR_ROOT_TAG = "arquivoposicao_4_01"
STR_VERSION = "4.01"
TUPLE_PORTFOLIO_TAGS = ("fundo", "carteira")
TUPLE_NON_POSITION_TAGS = (
    "header",
    "despesas",
    "outrasdespesas",
    "provisao",
    "corretagem",
    "partplanprev",
)


@dataclass(frozen=True)
class BlockMap(metaclass=TypeChecker):
    """Where each normalised field of one 4.01 position block comes from.

    Parameters
    ----------
    str_tipo : str
        ANBIMA level-1 code of the block.
    tuple_codigo : tuple of str
        Fields joined into the trading code; empty when the block has none.
    tuple_quantidade : tuple of str
        Fields summed into the quantity (available plus pledged).
    str_preco : str or None
        Unit-price field.
    tuple_valor : tuple of str
        Fields summed into the value.
    str_cnpj : str or None
        Field holding the related CNPJ (issuer, invested fund or counterparty).
    str_vencimento : str or None
        Maturity (or exercise) date field.
    str_preco_compra : str or None
        Purchase (or operation) unit-price field, read as ``OFFR`` when ``str_preco`` is blank.
    """

    str_tipo: str
    tuple_codigo: tuple[str, ...] = ()
    tuple_quantidade: tuple[str, ...] = ()
    str_preco: str | None = "puposicao"
    tuple_valor: tuple[str, ...] = ()
    str_cnpj: str | None = None
    str_vencimento: str | None = "dtvencimento"
    str_preco_compra: str | None = None


DICT_LOAN_LEGS = {"D": "doador", "T": "tomador"}
_DICT_LEG_CODES = {str_leg: str_code for str_code, str_leg in DICT_LOAN_LEGS.items()}
_TUPLE_SECURITY_QTY = ("qtdisponivel", "qtgarantia")
_TUPLE_SECURITY_VALUE = ("valorfindisp", "valorfinemgar")

DICT_BLOCKS: dict[str, BlockMap] = {
    "titpublico": BlockMap(
        "GOVE",
        ("codativo",),
        _TUPLE_SECURITY_QTY,
        "puposicao",
        _TUPLE_SECURITY_VALUE,
        str_preco_compra="pucompra",
    ),
    "titprivado": BlockMap(
        "CORP",
        ("codativo",),
        _TUPLE_SECURITY_QTY,
        "puposicao",
        _TUPLE_SECURITY_VALUE,
        "cnpjemissor",
        str_preco_compra="pucompra",
    ),
    "debenture": BlockMap(
        "DEBE",
        ("coddeb",),
        _TUPLE_SECURITY_QTY,
        "puposicao",
        _TUPLE_SECURITY_VALUE,
        "cnpjemissor",
        str_preco_compra="pucompra",
    ),
    "acoes": BlockMap(
        "EQUI", ("codativo",), _TUPLE_SECURITY_QTY, "puposicao", _TUPLE_SECURITY_VALUE, None, None
    ),
    "opcoesacoes": BlockMap(
        "OPTN", ("codativo",), ("qtdisponivel",), "puposicao", ("valorfinanceiro",)
    ),
    "opcoesderiv": BlockMap(
        "OPTN", ("ativo", "serie"), ("quantidade",), "puposicao", ("valorfinanceiro",)
    ),
    "opcoesflx": BlockMap(
        "OPTN", ("ativo",), ("quantidade",), "puposicao", ("valorfinanceiro",), None, "dtexercicio"
    ),
    "opcoesmoedasotc": BlockMap(
        "OPTN", ("codoper",), ("quantidade",), "puposicao", ("valorfinanceiro",)
    ),
    "termorv": BlockMap("FWRD", ("ativo",), ("quantidade",), "puposicao", ("valorfinanceiro",)),
    "termorf": BlockMap(
        "FWRD", (), ("qtd",), "puposicao", ("valorfinanceiro",), str_preco_compra="puoperacao"
    ),
    "forwardsmoedas": BlockMap("FWRD", (), (), None, ("valorfinanceiro",)),
    "futuros": BlockMap("FUTU", ("ativo", "serie"), ("quantidade",), None, ("vlajuste",)),
    "swap": BlockMap("SWAP", (), (), None, (), "cnpjcontraparte"),
    "caixa": BlockMap("CASH", ("isininstituicao",), (), None, ("saldo",), None, None),
    "cotas": BlockMap(
        "SHAR", ("cnpjfundo",), _TUPLE_SECURITY_QTY, "puposicao", (), "cnpjfundo", None
    ),
    "imoveis": BlockMap("REAL", (), (), None, ("valorcontabil",), "cnpjemp", None),
    "participacoes": BlockMap(
        "OTHR", ("cnpjpart",), (), None, ("valorfinanceiro",), "cnpjpart", None
    ),
    "fidc": BlockMap("OTHR", (), (), None, ("valorfinanceiro",), None, None),
}


@type_checker
def is_401(element_root: Element) -> bool:
    """Return whether the document root is a 4.01 position file.

    Parameters
    ----------
    element_root : xml.etree.ElementTree.Element
        Document root.

    Returns
    -------
    bool
        ``True`` for an ``arquivoposicao_4_01`` root.
    """
    return local_name(element_root.tag) == STR_ROOT_TAG


@type_checker
def read_401(element_root: Element) -> list[Portfolio]:
    """Read every ``fundo`` and ``carteira`` of a 4.01 file.

    Parameters
    ----------
    element_root : xml.etree.ElementTree.Element
        The ``arquivoposicao_4_01`` root.

    Returns
    -------
    list of Portfolio
        One portfolio per ``fundo``/``carteira``, in file order. Blocks that are not
        positions (``TUPLE_NON_POSITION_TAGS``) are skipped.

    Raises
    ------
    ValueError
        When the root holds anything but ``fundo``/``carteira``, or a portfolio holds a block
        that is neither a position nor a known non-position one.
    """
    _strip_namespaces(element_root)
    _require_portfolios_only(element_root)
    return [_read_portfolio(element_portfolio) for element_portfolio in element_root]


@type_checker
def _strip_namespaces(element_root: Element) -> None:
    """Rename every element of the tree to its local name, in place.

    Parameters
    ----------
    element_root : xml.etree.ElementTree.Element
        The ``arquivoposicao_4_01`` root, parsed by this package for this call.
    """
    for element_node in element_root.iter():
        element_node.tag = local_name(element_node.tag)


@type_checker
def _require_portfolios_only(element_root: Element) -> None:
    """Require every root child to be a ``fundo`` or ``carteira``.

    Parameters
    ----------
    element_root : xml.etree.ElementTree.Element
        The root, with local-name tags.

    Raises
    ------
    ValueError
        When a root child is neither ``fundo`` nor ``carteira``.
    """
    list_stray = [el.tag for el in element_root if el.tag not in TUPLE_PORTFOLIO_TAGS]
    if list_stray:
        raise ValueError(f"unexpected <{list_stray[0]}> under <{STR_ROOT_TAG}>")


@type_checker
def _read_portfolio(element_portfolio: Element) -> Portfolio:
    """Read one ``fundo`` or ``carteira`` element.

    Parameters
    ----------
    element_portfolio : xml.etree.ElementTree.Element
        A ``fundo`` or ``carteira`` element.

    Returns
    -------
    Portfolio
        The portfolio with its positions.

    Raises
    ------
    ValueError
        When the element has no ``header`` or the header has no ``dtposicao``.
    """
    dict_header = _header_fields(element_portfolio)
    dt_posicao = to_date(dict_header.get("dtposicao"), str_field="dtposicao")
    if dt_posicao is None:
        raise ValueError(f"<{element_portfolio.tag}><header> has no dtposicao")
    str_cnpj_key = "cnpj" if element_portfolio.tag == "fundo" else "cnpjcpf"
    return Portfolio(
        versao=STR_VERSION,
        tipo_carteira=element_portfolio.tag,
        cnpj=to_holder_id(
            dict_header.get(str_cnpj_key), bool_person=element_portfolio.tag == "carteira"
        ),
        nome=to_text(dict_header.get("nome")),
        data_posicao=dt_posicao,
        patrimonio_liquido=to_decimal(dict_header.get("patliq"), str_field="patliq"),
        valor_cota=to_decimal(dict_header.get("valorcota"), str_field="valorcota"),
        cnpj_gestor=to_cnpj(dict_header.get("cnpjgestor")),
        cnpj_administrador=to_cnpj(dict_header.get("cnpjadm")),
        isin=to_text(dict_header.get("isin")),
        quantidade=to_decimal(dict_header.get("quantidade"), str_field="quantidade"),
        posicoes=tuple(
            _read_position(element_block)
            for element_block in element_portfolio
            if _is_position_block(element_block)
        ),
    )


@type_checker
def _is_position_block(element_block: Element) -> bool:
    """Return whether a portfolio child is a position block.

    Parameters
    ----------
    element_block : xml.etree.ElementTree.Element
        A child of ``fundo`` or ``carteira``.

    Returns
    -------
    bool
        ``True`` for a mapped position block, ``False`` for a known non-position one.

    Raises
    ------
    ValueError
        When the tag is in neither set, so no block is dropped without a trace.
    """
    bool_position = element_block.tag in DICT_BLOCKS
    if not (bool_position or element_block.tag in TUPLE_NON_POSITION_TAGS):
        raise ValueError(
            f"unknown 4.01 block <{element_block.tag}>: not a mapped or known non-position block"
        )
    return bool_position


@type_checker
def _header_fields(element_portfolio: Element) -> dict[str, str]:
    """Return the leaf fields of the portfolio ``header``.

    Parameters
    ----------
    element_portfolio : xml.etree.ElementTree.Element
        A ``fundo`` or ``carteira`` element.

    Returns
    -------
    dict[str, str]
        Header fields by tag.

    Raises
    ------
    ValueError
        When the element has no ``header``.
    """
    element_header = element_portfolio.find("header")
    if element_header is None:
        raise ValueError(f"<{element_portfolio.tag}> has no <header>")
    return _leaf_fields(element_header)


@type_checker
def _read_position(element_block: Element) -> Position:
    """Read one position block through its ``BlockMap``.

    Parameters
    ----------
    element_block : xml.etree.ElementTree.Element
        A position block whose tag is a key of ``DICT_BLOCKS``.

    Returns
    -------
    Position
        The normalised position.
    """
    cls_map = DICT_BLOCKS[element_block.tag]
    dict_campos = _leaf_fields(element_block)
    decimal_quantidade = _sum(dict_campos, tuple_fields=cls_map.tuple_quantidade)
    decimal_preco, str_tipo_preco = _unit_price(dict_campos, cls_map=cls_map)
    str_cnpj = to_cnpj(dict_campos.get(cls_map.str_cnpj or ""))
    fn_valor = _DICT_VALUE_RULES.get(element_block.tag, _summed_value)
    decimal_valor = fn_valor(
        dict_campos, cls_map=cls_map, tuple_qty_price=(decimal_quantidade, decimal_preco)
    )
    str_lado, str_ponta = _side(
        dict_campos.get("classeoperacao"), tuple_signed=(decimal_quantidade, decimal_valor)
    )
    cls_position = Position(
        tipo=cls_map.str_tipo,
        bloco=element_block.tag,
        codigo=str_cnpj
        if cls_map.tuple_codigo == (cls_map.str_cnpj,)
        else _join(dict_campos, tuple_fields=cls_map.tuple_codigo),
        isin=to_text(dict_campos.get("isin")),
        cnpj=str_cnpj,
        quantidade=decimal_quantidade,
        preco_unitario=decimal_preco,
        valor=decimal_valor,
        lado=str_lado,
        tipo_preco=str_tipo_preco,
        ponta_emprestimo=str_ponta,
        vencimento=to_date(
            dict_campos.get(cls_map.str_vencimento or ""), str_field=cls_map.str_vencimento or ""
        ),
        campos=dict_campos,
    )
    fn_exposure = _DICT_EXPOSURE_RULES.get(cls_map.str_tipo, _valor_exposure)
    return replace(cls_position, exposicao=fn_exposure(dict_campos, cls_position=cls_position))


@type_checker
def _valor_exposure(dict_campos: dict[str, str], *, cls_position: Position) -> Decimal | None:
    """Return the position's ``valor``: the exposure of every class but futures and options.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields (unused; shared signature of the exposure rules).
    cls_position : Position
        The position read from the block.

    Returns
    -------
    decimal.Decimal or None
        ``valor``.
    """
    return cls_position.valor


@type_checker
def _as_written(decimal_value: Decimal) -> Decimal:
    """Return the value untouched; ``+x`` would round under the caller's context.

    Parameters
    ----------
    decimal_value : decimal.Decimal
        The value.

    Returns
    -------
    decimal.Decimal
        The same value.
    """
    return decimal_value


@type_checker
def _short_notional(decimal_value: Decimal) -> Decimal:
    """Return ``-abs(x)`` exactly; the operators would round under the caller's context.

    Parameters
    ----------
    decimal_value : decimal.Decimal
        The value.

    Returns
    -------
    decimal.Decimal
        The negated absolute value.
    """
    return decimal_value.copy_abs().copy_negate()


_DICT_FUTURE_SIGNS = {"V": _short_notional, "C": Decimal.copy_abs}


@type_checker
def _warn_side_missing(dict_campos: dict[str, str], *, cls_position: Position) -> None:
    """Warn when ``classeoperacao`` is filled but gave the position no side.

    ``lado`` is the normalised side that decides the sign (``D`` is ``C``, ``T`` is decided by
    its signs), so a filled field that left it ``None`` is an unrecognised or undecidable code
    and the notional keeps its sign as written. An empty field stays silent.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields.
    cls_position : Position
        The position read from the block.
    """
    str_raw = to_text(dict_campos.get("classeoperacao"))
    if str_raw is None or cls_position.lado is not None:
        return
    warnings.warn(
        f"{cls_position.bloco} {cls_position.codigo}: classeoperacao {str_raw!r} gives no side; "
        "the notional keeps its sign as written",
        UserWarning,
        stacklevel=3,
    )


@type_checker
def _future_exposure(dict_campos: dict[str, str], *, cls_position: Position) -> Decimal | None:
    """Return a future's notional: ``vltotalpos`` signed by ``lado``.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields.
    cls_position : Position
        The position read from the block.

    Returns
    -------
    decimal.Decimal or None
        ``-abs(vltotalpos)`` for a short, ``abs`` for a long, as written when there is no
        side; ``None`` when absent. The manual gives ``vltotalpos`` no sign.

    Warns
    -----
    UserWarning
        When ``classeoperacao`` is filled but gives no side (the value is kept).
    """
    decimal_total = to_decimal(dict_campos.get("vltotalpos"), str_field="vltotalpos")
    if decimal_total is None:
        return None
    _warn_side_missing(dict_campos, cls_position=cls_position)
    fn_sign = _DICT_FUTURE_SIGNS.get(cls_position.lado or "", _as_written)
    return fn_sign(decimal_total)


@type_checker
def _option_exposure(dict_campos: dict[str, str], *, cls_position: Position) -> Decimal | None:
    """Return an option's plain notional: quantity times ``precoexercicio``.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields.
    cls_position : Position
        The position read from the block.

    Returns
    -------
    decimal.Decimal or None
        The notional, negative for a short; ``None`` when quantity or strike is absent.

    Warns
    -----
    UserWarning
        When ``classeoperacao`` is filled but gives no side (the value is kept).
    """
    decimal_strike = to_decimal(dict_campos.get("precoexercicio"), str_field="precoexercicio")
    decimal_notional = notional(
        (cls_position.quantidade, decimal_strike), str_lado=cls_position.lado
    )
    if decimal_notional is not None:
        _warn_side_missing(dict_campos, cls_position=cls_position)
    return decimal_notional


_DICT_EXPOSURE_RULES = {"FUTU": _future_exposure, "OPTN": _option_exposure}


@type_checker
def _optional_decimal(dict_campos: dict[str, str], *, str_field: str | None) -> Decimal | None:
    """Return the field as a ``Decimal``; ``None`` when the block maps no such field.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields.
    str_field : str or None
        Field name, or ``None`` when the block has none.

    Returns
    -------
    decimal.Decimal or None
        The value, or ``None``.
    """
    return to_decimal(dict_campos.get(str_field or ""), str_field=str_field or "")


@type_checker
def _swap_value(
    dict_campos: dict[str, str],
    *,
    cls_map: BlockMap,
    tuple_qty_price: tuple[Decimal | None, Decimal | None],
) -> Decimal | None:
    """Return the swap value: asset leg minus liability leg.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields.
    cls_map : BlockMap
        Block map (unused; shared signature of the value rules).
    tuple_qty_price : tuple of (Decimal or None, Decimal or None)
        Quantity and unit price (unused; shared signature of the value rules).

    Returns
    -------
    decimal.Decimal or None
        The net value; ``None`` when a leg is missing.
    """
    decimal_ativo = to_decimal(dict_campos.get("vlmercadoativo"), str_field="vlmercadoativo")
    decimal_passivo = to_decimal(dict_campos.get("vlmercadopassivo"), str_field="vlmercadopassivo")
    if decimal_ativo is None or decimal_passivo is None:
        return None
    with localcontext(CTX_EXACT):
        return decimal_ativo - decimal_passivo


@type_checker
def _quota_value(
    dict_campos: dict[str, str],
    *,
    cls_map: BlockMap,
    tuple_qty_price: tuple[Decimal | None, Decimal | None],
) -> Decimal | None:
    """Return the fund-quota value: quantity times unit price.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields (unused; shared signature of the value rules).
    cls_map : BlockMap
        Block map (unused; shared signature of the value rules).
    tuple_qty_price : tuple of (Decimal or None, Decimal or None)
        Quantity and unit price.

    Returns
    -------
    decimal.Decimal or None
        The value; ``None`` when either factor is missing.
    """
    decimal_quantidade, decimal_preco = tuple_qty_price
    if decimal_quantidade is None or decimal_preco is None:
        return None
    with localcontext(CTX_EXACT):
        return decimal_quantidade * decimal_preco


@type_checker
def _summed_value(
    dict_campos: dict[str, str],
    *,
    cls_map: BlockMap,
    tuple_qty_price: tuple[Decimal | None, Decimal | None],
) -> Decimal | None:
    """Return the sum of the block's value fields.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields.
    cls_map : BlockMap
        Block map naming the value fields.
    tuple_qty_price : tuple of (Decimal or None, Decimal or None)
        Quantity and unit price (unused; shared signature of the value rules).

    Returns
    -------
    decimal.Decimal or None
        The sum; ``None`` when no value field is filled.
    """
    return _sum(dict_campos, tuple_fields=cls_map.tuple_valor)


_DICT_VALUE_RULES = {"swap": _swap_value, "cotas": _quota_value}


@type_checker
def _sum(dict_campos: dict[str, str], *, tuple_fields: tuple[str, ...]) -> Decimal | None:
    """Sum the given fields.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields.
    tuple_fields : tuple of str
        Fields to sum.

    Returns
    -------
    decimal.Decimal or None
        The sum; ``None`` when none of the fields is filled.
    """
    list_values = [
        decimal_value
        for str_field in tuple_fields
        if (decimal_value := to_decimal(dict_campos.get(str_field), str_field=str_field))
        is not None
    ]
    with localcontext(CTX_EXACT):
        return sum(list_values, Decimal(0)) if list_values else None


@type_checker
def _join(dict_campos: dict[str, str], *, tuple_fields: tuple[str, ...]) -> str | None:
    """Concatenate text fields, e.g. ``ativo`` + ``serie`` of a future.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields.
    tuple_fields : tuple of str
        Fields to concatenate, in order.

    Returns
    -------
    str or None
        The concatenation; ``None`` when it is blank.
    """
    return "".join(to_text(dict_campos.get(str_field)) or "" for str_field in tuple_fields) or None


@type_checker
def _unit_price(
    dict_campos: dict[str, str], *, cls_map: BlockMap
) -> tuple[Decimal | None, str | None]:
    """Return the unit price of a block and its 5.0 price type.

    ``puposicao`` is the position's own PU (``MRKT``); the purchase / operation PU (``pucompra``,
    ``puoperacao``) is ``OFFR`` and stands in only when ``puposicao`` is blank. The other PU
    fields (``puemissao``, ``puvencimento``...) are not a position price and stay in ``campos``.

    Parameters
    ----------
    dict_campos : dict[str, str]
        Block fields.
    cls_map : BlockMap
        The block's map.

    Returns
    -------
    tuple of (decimal.Decimal or None, str or None)
        The price and its type; ``(None, None)`` when the block gives none.
    """
    tuple_candidates = ((cls_map.str_preco, "MRKT"), (cls_map.str_preco_compra, "OFFR"))
    return next(
        (
            (decimal_price, str_type)
            for str_field, str_type in tuple_candidates
            if (decimal_price := _optional_decimal(dict_campos, str_field=str_field)) is not None
        ),
        (None, None),
    )


@type_checker
def _borrower_side(tuple_signed: tuple[Decimal | None, ...]) -> str | None:
    """Return ``C`` (held) or ``V`` (sold) for a borrower from the signs the source gives.

    Parameters
    ----------
    tuple_signed : tuple of (decimal.Decimal or None)
        Quantity and value of the position; ``None`` and zero say nothing.

    Returns
    -------
    str or None
        ``V`` when every informative amount is negative, ``C`` when every one is positive;
        ``None`` when there is none or they disagree.
    """
    set_held = {
        decimal_value > 0
        for decimal_value in tuple_signed
        if decimal_value and decimal_value.is_finite()
    }
    return {frozenset({True}): "C", frozenset({False}): "V"}.get(frozenset(set_held))


@type_checker
def _side(
    str_classe: str | None, *, tuple_signed: tuple[Decimal | None, ...]
) -> tuple[str | None, str | None]:
    """Return the side (``C`` long, ``V`` short) and the loan leg of a ``classeoperacao``.

    ``C`` and ``V`` pass through. ``D`` (lender, doador) is ``C`` by our interpretation: the 5.0
    manual (Anexo VIII) is silent on the lender. ``T`` (borrower, tomador) is ``V`` when the
    source position is sold (negative quantity or value) and ``C`` when held; ``None`` when the
    source cannot tell. Any other code (``A`` of ``termorf``) has no side and stays in ``campos``.

    Parameters
    ----------
    str_classe : str or None
        The ``classeoperacao`` field.
    tuple_signed : tuple of (decimal.Decimal or None)
        Quantity and value of the position, to tell a borrower's held from sold.

    Returns
    -------
    tuple of (str or None, str or None)
        ``(lado, ponta_emprestimo)``.
    """
    str_code = (to_text(str_classe) or "").upper()
    dict_sides = {"C": "C", "V": "V", "D": "C", "T": _borrower_side(tuple_signed)}
    return dict_sides.get(str_code), DICT_LOAN_LEGS.get(str_code)


@type_checker
def _leaf_fields(element_parent: Element) -> dict[str, str]:
    """Flatten the leaf children of a block; a nested leaf becomes ``parent/child``.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        A header or position block.

    Returns
    -------
    dict[str, str]
        Raw field text by path.
    """
    return {
        str_path: str_text
        for element_child in element_parent
        for str_path, str_text in _child_leaves(element_child)
    }


@type_checker
def _child_leaves(element_child: Element) -> list[tuple[str, str]]:
    """Return the ``(path, text)`` leaves of one child, one level deep.

    Parameters
    ----------
    element_child : xml.etree.ElementTree.Element
        A child of a block.

    Returns
    -------
    list of tuple of (str, str)
        The child itself when it is a leaf, else its own leaf children.
    """
    if not len(element_child):
        return [(element_child.tag, (element_child.text or "").strip())]
    return [
        (f"{element_child.tag}/{element_leaf.tag}", (element_leaf.text or "").strip())
        for element_leaf in element_child
    ]


@type_checker
def build_401_root(cls_portfolio: Portfolio) -> Element:
    """Build the ``arquivoposicao_4_01`` tree of one portfolio.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio to write.

    Returns
    -------
    xml.etree.ElementTree.Element
        The document root, holding one ``fundo`` or ``carteira``.

    Raises
    ------
    ValueError
        When ``tipo_carteira`` is not ``fundo``/``carteira`` or a position's ``bloco`` has no
        4.01 block.
    """
    element_root = Element(STR_ROOT_TAG)
    element_portfolio = SubElement(element_root, _portfolio_tag(cls_portfolio))
    _fill(SubElement(element_portfolio, "header"), dict_fields=_header_fields_of(cls_portfolio))
    for cls_position in cls_portfolio.posicoes:
        dict_fields = _position_fields(cls_position)
        _fill(SubElement(element_portfolio, cls_position.bloco), dict_fields=dict_fields)
    return element_root


@type_checker
def _portfolio_tag(cls_portfolio: Portfolio) -> str:
    """Return the element name of a portfolio.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio.

    Returns
    -------
    str
        ``fundo`` or ``carteira``.

    Raises
    ------
    ValueError
        When ``tipo_carteira`` is neither.
    """
    if cls_portfolio.tipo_carteira not in TUPLE_PORTFOLIO_TAGS:
        raise ValueError(
            f"tipo_carteira {cls_portfolio.tipo_carteira!r} is not one of {TUPLE_PORTFOLIO_TAGS}"
        )
    return cls_portfolio.tipo_carteira


@type_checker
def _header_fields_of(cls_portfolio: Portfolio) -> dict[str, str]:
    """Return the header fields the model carries, by 4.01 tag.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio.

    Returns
    -------
    dict[str, str]
        Filled header fields; only funds carry the ISIN, quota value, quota count and
        administrator.
    """
    is_fund = cls_portfolio.tipo_carteira == "fundo"
    return _text_fields(
        {
            "isin": cls_portfolio.isin if is_fund else None,
            "cnpj" if is_fund else "cnpjcpf": cls_portfolio.cnpj,
            "nome": cls_portfolio.nome,
            "dtposicao": cls_portfolio.data_posicao,
            "patliq": cls_portfolio.patrimonio_liquido,
            "cnpjgestor": cls_portfolio.cnpj_gestor,
            "cnpjadm": cls_portfolio.cnpj_administrador if is_fund else None,
            "valorcota": cls_portfolio.valor_cota if is_fund else None,
            "quantidade": cls_portfolio.quantidade if is_fund else None,
        }
    )


@type_checker
def _position_fields(cls_position: Position) -> dict[str, str]:
    """Return a position's fields: the raw ``campos``, completed from the normalised values.

    The raw fields win; a normalised value only fills a field ``campos`` does not carry, through
    the same ``BlockMap`` the reader uses. The first field of a split quantity or value
    (available, pledged) takes the whole amount less the other fields ``campos`` carries, and a
    multi-field code (``ativo`` + ``serie``) is not split back: only ``campos`` writes it.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    dict[str, str]
        Fields by 4.01 tag (``parent/child`` for a nested one).
    """
    dict_derived = _text_fields(_derived_fields(cls_position, cls_map=_block_map(cls_position)))
    return {
        **cls_position.campos,
        **{
            str_field: _split_remainder(cls_position, str_field=str_field, str_text=str_text)
            for str_field, str_text in dict_derived.items()
            if str_field not in cls_position.campos
        },
    }


@type_checker
def _split_remainder(cls_position: Position, *, str_field: str, str_text: str) -> str:
    """Return the amount left for the first field of a split once ``campos`` took its share.

    Parameters
    ----------
    cls_position : Position
        The position.
    str_field : str
        A derived field name.
    str_text : str
        Its text, the whole amount when it is a quantity or value.

    Returns
    -------
    str
        ``str_text`` less the other split fields already in ``campos``; ``str_text`` itself for
        any other field or when ``campos`` holds none of them.

    Raises
    ------
    ValueError
        When the other split fields already exceed the amount.
    """
    cls_map = _block_map(cls_position)
    tuple_split = {
        _first(cls_map.tuple_quantidade): cls_map.tuple_quantidade[1:],
        _first(cls_map.tuple_valor): cls_map.tuple_valor[1:],
    }.get(str_field, ())
    decimal_taken = _sum(cls_position.campos, tuple_fields=tuple_split)
    if decimal_taken is None:
        return str_text
    return _checked_rest(str_field, str_text=str_text, decimal_taken=decimal_taken)


@type_checker
def _checked_rest(str_field: str, *, str_text: str, decimal_taken: Decimal) -> str:
    """Return the amount less what the other split fields took.

    Parameters
    ----------
    str_field : str
        The split's first field, named in the error.
    str_text : str
        The whole amount.
    decimal_taken : decimal.Decimal
        The share of the other fields.

    Returns
    -------
    str
        The remainder in positional notation.

    Raises
    ------
    ValueError
        When the remainder has the opposite sign of the amount (the other fields exceed it).
    """
    with localcontext(CTX_EXACT):
        decimal_total = Decimal(str_text)
        decimal_rest = decimal_total - decimal_taken
    if decimal_rest * decimal_total < 0:
        raise ValueError(
            f"{str_field}: the other split fields ({decimal_taken}) exceed {str_text}"
        )
    return _format_decimal(decimal_rest)


@type_checker
def _block_map(cls_position: Position) -> BlockMap:
    """Return the 4.01 block map of a position.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    BlockMap
        The map of ``cls_position.bloco``.

    Raises
    ------
    ValueError
        When the position's ``bloco`` is not a 4.01 block.
    """
    if cls_position.bloco not in DICT_BLOCKS:
        raise ValueError(f"bloco {cls_position.bloco!r} has no 4.01 block")
    return DICT_BLOCKS[cls_position.bloco]


@type_checker
def _derived_fields(cls_position: Position, *, cls_map: BlockMap) -> dict[str | None, object]:
    """Map the normalised values onto the block's fields.

    Parameters
    ----------
    cls_position : Position
        The position.
    cls_map : BlockMap
        Its block map.

    Returns
    -------
    dict
        Values by field name; a field the block does not map has a ``None`` key.
    """
    return {
        "isin": cls_position.isin,
        "classeoperacao": _class_code(cls_position),
        cls_map.str_cnpj: cls_position.cnpj,
        _price_field(cls_position, cls_map=cls_map): cls_position.preco_unitario,
        cls_map.str_vencimento: cls_position.vencimento,
        _sole(cls_map.tuple_codigo): cls_position.codigo,
        _first(cls_map.tuple_quantidade): cls_position.quantidade,
        _first(cls_map.tuple_valor): cls_position.valor,
    }


@type_checker
def _class_code(cls_position: Position) -> str | None:
    """Return the ``classeoperacao`` of a position: its loan leg (``D``/``T``) or its side.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    str or None
        ``D`` (doador), ``T`` (tomador) or ``lado``; ``None`` when there is none.
    """
    str_leg = cls_position.ponta_emprestimo
    return _DICT_LEG_CODES.get(str_leg or "", cls_position.lado)


@type_checker
def _price_field(cls_position: Position, *, cls_map: BlockMap) -> str | None:
    """Return the block field that holds ``preco_unitario``, by ``tipo_preco``.

    Only ``OFFR`` has a field of its own in 4.01 (``pucompra``, ``puoperacao``); every other
    type is written to the position PU, ``puposicao``.

    Parameters
    ----------
    cls_position : Position
        The position.
    cls_map : BlockMap
        Its block map.

    Returns
    -------
    str or None
        The field name; ``None`` when the block has no price field.
    """
    if cls_position.tipo_preco == "OFFR" and cls_map.str_preco_compra:
        return cls_map.str_preco_compra
    return cls_map.str_preco


@type_checker
def _first(tuple_fields: tuple[str, ...]) -> str | None:
    """Return the first field, or ``None`` when there is none.

    Parameters
    ----------
    tuple_fields : tuple of str
        Field names.

    Returns
    -------
    str or None
        The first name.
    """
    return tuple_fields[0] if tuple_fields else None


@type_checker
def _sole(tuple_fields: tuple[str, ...]) -> str | None:
    """Return the field when it is the only one, else ``None``.

    Parameters
    ----------
    tuple_fields : tuple of str
        Field names.

    Returns
    -------
    str or None
        The single name.
    """
    return tuple_fields[0] if len(tuple_fields) == 1 else None


@type_checker
def _text_fields(dict_values: dict[str | None, object]) -> dict[str, str]:
    """Format the filled values as 4.01 text.

    Parameters
    ----------
    dict_values : dict
        Values by tag; a ``None`` key or value is dropped.

    Returns
    -------
    dict[str, str]
        ``Decimal`` in positional notation (never an exponent), ``date`` as ``YYYYMMDD``, the
        rest as text.
    """
    return {
        str_field: _format(value)
        for str_field, value in dict_values.items()
        if str_field is not None and value is not None and value != ""
    }


@type_checker
def _format_decimal(decimal_value: Decimal) -> str:
    """Format a finite ``Decimal`` in positional notation.

    Parameters
    ----------
    decimal_value : Decimal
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


_TUPLE_FORMATTERS: tuple[tuple[type, Callable[[object], str]], ...] = (
    (Decimal, lambda decimal_value: _format_decimal(cast(Decimal, decimal_value))),
    (date, lambda date_value: cast(date, date_value).strftime("%Y%m%d")),
)


@type_checker
def _format(value: object) -> str:
    """Format one value as 4.01 text.

    Parameters
    ----------
    value : object
        A ``Decimal``, a ``date`` or anything printable.

    Returns
    -------
    str
        Positional decimal, ``YYYYMMDD`` date, or ``str(value)``.
    """
    return next((fn for cls, fn in _TUPLE_FORMATTERS if isinstance(value, cls)), str)(value)


@type_checker
def _child(element_parent: Element, *, str_tag: str) -> Element:
    """Return the child with that tag, creating it when absent.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        The parent.
    str_tag : str
        Child tag.

    Returns
    -------
    xml.etree.ElementTree.Element
        The existing or new child.
    """
    element_found = element_parent.find(str_tag)
    return SubElement(element_parent, str_tag) if element_found is None else element_found


@type_checker
def _fill(element_parent: Element, *, dict_fields: dict[str, str]) -> None:
    """Append the fields as children; ``parent/child`` becomes a nested element.

    Parameters
    ----------
    element_parent : xml.etree.ElementTree.Element
        Header or position block.
    dict_fields : dict[str, str]
        Field text by tag or ``parent/child`` path.
    """
    for str_path, str_text in dict_fields.items():
        element_leaf = reduce(
            lambda element, str_tag: _child(element, str_tag=str_tag),
            str_path.split("/"),
            element_parent,
        )
        element_leaf.text = str_text
