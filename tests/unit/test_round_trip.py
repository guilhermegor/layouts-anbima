"""Round-trip property tests: ``read(write(portfolio))`` gives back the portfolio.

The strategies aim to generate values the layout can hold (one numeric strategy of at most 13
integer and 5 decimal digits feeds every field, so that is not proven per field), so a failure
is most likely a real disagreement between a reader and a writer mapping. Not generated, because
the writer does not write them back from the model: a multi-field code (``ativo`` + ``serie``,
only ``campos`` writes it) and a swap ``valor`` (the reader derives it from two legs).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal, localcontext

from hypothesis import given, settings, strategies as st

from layouts_anbima import Portfolio, Position, read_portfolios, write_401
from layouts_anbima._internal.utils.anbima_401 import DICT_BLOCKS, BlockMap


_DATES = st.dates(min_value=date(1900, 1, 1), max_value=date(2100, 12, 31))
_DECIMALS = st.decimals(
    min_value=Decimal("-9999999999999.99999"),
    max_value=Decimal("9999999999999.99999"),
    allow_nan=False,
    allow_infinity=False,
    places=5,
)
_TEXT = (
    st.text(
        alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ÁÉÍÓÚÃÕÇáéíóúãõç&<>",
        min_size=1,
        max_size=20,
    )
    .map(str.strip)
    .filter(bool)
)
_CNPJ = st.text(alphabet="0123456789", min_size=14, max_size=14)
_CPF = st.text(alphabet="0123456789", min_size=11, max_size=11)
_SIDES = st.sampled_from(["C", "V", "D"])


def _opt(strategy: st.SearchStrategy, *, drawn: bool = True) -> st.SearchStrategy:
    """Return ``strategy`` or ``None`` when ``drawn``, else always ``None``."""
    return st.one_of(st.none(), strategy) if drawn else st.none()


def _product(cls_position: Position) -> Decimal | None:
    """Return the exact quantity times unit price, the quota value the reader computes."""
    tuple_pair = (cls_position.quantidade, cls_position.preco_unitario)
    with localcontext() as cls_ctx:
        cls_ctx.prec = 80
        return None if None in tuple_pair else tuple_pair[0] * tuple_pair[1]


def _own_valor(cls_position: Position) -> Decimal | None:
    """Return the drawn value unchanged."""
    return cls_position.valor


_DICT_VALOR_RULES = {"cotas": _product, "swap": lambda cls_position: None}
assert set(_DICT_VALOR_RULES) <= set(DICT_BLOCKS)


def _consistent(cls_position: Position) -> Position:
    """Apply what the reader derives: the quota/swap value, and a code that is the CNPJ."""
    cls_map = DICT_BLOCKS[cls_position.bloco]
    fn_valor = _DICT_VALOR_RULES.get(cls_position.bloco, _own_valor)
    return replace(
        cls_position,
        valor=fn_valor(cls_position),
        codigo=cls_position.cnpj
        if cls_map.tuple_codigo == (cls_map.str_cnpj,)
        else cls_position.codigo,
    )


def _position_of(str_bloco: str) -> st.SearchStrategy[Position]:
    """Return a strategy of positions of one block, with only the fields it maps."""
    cls_map: BlockMap = DICT_BLOCKS[str_bloco]
    return st.builds(
        Position,
        tipo=st.just(cls_map.str_tipo),
        bloco=st.just(str_bloco),
        codigo=_opt(_TEXT, drawn=len(cls_map.tuple_codigo) == 1),
        isin=_opt(_TEXT),
        cnpj=_opt(_CNPJ, drawn=bool(cls_map.str_cnpj)),
        quantidade=_opt(_DECIMALS, drawn=bool(cls_map.tuple_quantidade)),
        preco_unitario=_opt(_DECIMALS, drawn=bool(cls_map.str_preco)),
        valor=_opt(_DECIMALS, drawn=bool(cls_map.tuple_valor)),
        lado=_opt(_SIDES),
        vencimento=_opt(_DATES, drawn=bool(cls_map.str_vencimento)),
    ).map(_consistent)


_POSITIONS_401 = st.sampled_from(sorted(DICT_BLOCKS)).flatmap(_position_of)


def _portfolio_of(*, is_fund: bool) -> st.SearchStrategy[Portfolio]:
    """Return a strategy of 4.01 portfolios; only a fund has a quota value and administrator."""
    return st.builds(
        Portfolio,
        versao=st.just("4.01"),
        tipo_carteira=st.just("fundo" if is_fund else "carteira"),
        cnpj=_opt(_CNPJ if is_fund else st.one_of(_CNPJ, _CPF)),
        nome=_opt(_TEXT),
        data_posicao=_DATES,
        patrimonio_liquido=_opt(_DECIMALS),
        valor_cota=_opt(_DECIMALS, drawn=is_fund),
        cnpj_gestor=_opt(_CNPJ),
        cnpj_administrador=_opt(_CNPJ, drawn=is_fund),
        posicoes=st.lists(_POSITIONS_401, max_size=8).map(tuple),
    )


_PORTFOLIOS_401 = st.booleans().flatmap(lambda is_fund: _portfolio_of(is_fund=is_fund))


def _without_campos(cls_portfolio: Portfolio) -> Portfolio:
    """Drop the raw ``campos``: the reader fills them, the model that was written has none."""
    return replace(
        cls_portfolio,
        posicoes=tuple(replace(cls_pos, campos={}) for cls_pos in cls_portfolio.posicoes),
    )


@settings(max_examples=200, deadline=None)
@given(cls_portfolio=_PORTFOLIOS_401)
def test_round_trip_401(cls_portfolio: Portfolio) -> None:
    """Reading what ``write_401`` wrote gives back the portfolio, ``campos`` aside."""
    (cls_read,) = read_portfolios(write_401(cls_portfolio))
    assert _without_campos(cls_read) == cls_portfolio


@settings(max_examples=100, deadline=None)
@given(cls_portfolio=_PORTFOLIOS_401)
def test_write_401_is_stable_after_a_read(cls_portfolio: Portfolio) -> None:
    """Writing the portfolio that was read gives the same bytes: the raw fields survive."""
    bytes_first = write_401(cls_portfolio)
    (cls_read,) = read_portfolios(bytes_first)
    assert write_401(cls_read) == bytes_first
