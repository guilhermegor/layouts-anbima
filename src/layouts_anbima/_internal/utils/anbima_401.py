"""Read the ANBIMA position file 4.01 (``arquivoposicao_4_01``) into the shared model.

Blocks with no ANBIMA level-1 code of their own (``participacoes``, ``fidc``) map to ``OTHR``.

References
----------
ANBIMA, *Manual de Preenchimento — Arquivo de Posição 4.01*, and the ``sPosicao_401.xsd`` XSD.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from xml.etree.ElementTree import Element  # noqa: S405 -- annotation only; parsing uses defusedxml

from layouts_anbima._internal.utils.anbima_50 import local_name
from layouts_anbima._internal.utils.anbima_values import (
    CTX_EXACT,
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
    """

    str_tipo: str
    tuple_codigo: tuple[str, ...] = ()
    tuple_quantidade: tuple[str, ...] = ()
    str_preco: str | None = "puposicao"
    tuple_valor: tuple[str, ...] = ()
    str_cnpj: str | None = None
    str_vencimento: str | None = "dtvencimento"


_TUPLE_SECURITY_QTY = ("qtdisponivel", "qtgarantia")
_TUPLE_SECURITY_VALUE = ("valorfindisp", "valorfinemgar")

DICT_BLOCKS: dict[str, BlockMap] = {
    "titpublico": BlockMap(
        "GOVE", ("codativo",), _TUPLE_SECURITY_QTY, "puposicao", _TUPLE_SECURITY_VALUE
    ),
    "titprivado": BlockMap(
        "CORP",
        ("codativo",),
        _TUPLE_SECURITY_QTY,
        "puposicao",
        _TUPLE_SECURITY_VALUE,
        "cnpjemissor",
    ),
    "debenture": BlockMap(
        "DEBE", ("coddeb",), _TUPLE_SECURITY_QTY, "puposicao", _TUPLE_SECURITY_VALUE, "cnpjemissor"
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
    "termorf": BlockMap("FWRD", (), ("qtd",), "puposicao", ("valorfinanceiro",)),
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
    decimal_preco = _optional_decimal(dict_campos, str_field=cls_map.str_preco)
    str_cnpj = to_cnpj(dict_campos.get(cls_map.str_cnpj or ""))
    fn_valor = _DICT_VALUE_RULES.get(element_block.tag, _summed_value)
    return Position(
        tipo=cls_map.str_tipo,
        bloco=element_block.tag,
        codigo=str_cnpj
        if cls_map.tuple_codigo == (cls_map.str_cnpj,)
        else _join(dict_campos, tuple_fields=cls_map.tuple_codigo),
        isin=to_text(dict_campos.get("isin")),
        cnpj=str_cnpj,
        quantidade=decimal_quantidade,
        preco_unitario=decimal_preco,
        valor=fn_valor(
            dict_campos, cls_map=cls_map, tuple_qty_price=(decimal_quantidade, decimal_preco)
        ),
        lado=_side(dict_campos.get("classeoperacao")),
        vencimento=to_date(
            dict_campos.get(cls_map.str_vencimento or ""), str_field=cls_map.str_vencimento or ""
        ),
        campos=dict_campos,
    )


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
def _side(str_classe: str | None) -> str | None:
    """Return ``C`` (long) or ``V`` (short) from ``classeoperacao``.

    Parameters
    ----------
    str_classe : str or None
        The ``classeoperacao`` field.

    Returns
    -------
    str or None
        Upper-cased side; ``None`` when absent.
    """
    return (to_text(str_classe) or "").upper() or None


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
