"""Round-trip property tests: ``read(write(portfolio))`` gives back the portfolio.

The strategies aim to generate values the layout can hold (one numeric strategy of at most 13
integer and 5 decimal digits feeds every field, so that is not proven per field), so a failure
is most likely a real disagreement between a reader and a writer mapping. Not generated, because
the writer does not write them back from the model: a multi-field code (``ativo`` + ``serie``,
only ``campos`` writes it) and, in 4.01 only, a swap ``valor`` (the 4.01 reader derives it
from two legs; the 5.0 reader reads it as written).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal, localcontext
from functools import cache, partial
import importlib.util
from pathlib import Path

from hypothesis import given, settings, strategies as st
from purepii_br import is_valid_cnpj
import pytest

from layouts_anbima import Portfolio, Position, read_portfolios, write_50, write_401
from layouts_anbima._internal.utils.anbima_401 import DICT_BLOCKS, BlockMap


PATH_XSD = Path(__file__).resolve().parents[1] / "fixtures" / "xsd" / "50"


@cache
def _schema_50() -> object:
    """Return the compiled 5.0 schema vendored under ``tests/fixtures/xsd``; skip without lxml."""
    etree = pytest.importorskip("lxml.etree")
    return etree.XMLSchema(etree.parse(str(PATH_XSD / "SchemaPosicaoAtivos_v2.xsd")))


def _xsd_errors(bytes_xml: bytes) -> list[str]:
    """Return the schema errors of a 5.0 document, empty when it is valid."""
    etree = pytest.importorskip("lxml.etree")
    cls_schema = _schema_50()
    cls_schema.validate(etree.fromstring(bytes_xml))
    return [cls_error.message for cls_error in cls_schema.error_log]


_DATES = st.dates(min_value=date(1900, 1, 1), max_value=date(2100, 12, 31))


def _decimals(int_places: int) -> st.SearchStrategy[Decimal]:
    """Return decimals of at most ``int_places`` places, up to 13 integer digits.

    The 5.0 writer truncates amounts and prices to 5 places (price 2.12345678 reads back as
    2.12345), so 5.0 draws 5 places. The 4.01 writer keeps at least 8 (2.12345678 and
    3.123456789 round-trip), so 4.01 draws 9 and the property can see a loss beyond 5.
    """
    return st.decimals(
        min_value=Decimal("-9999999999999." + "9" * int_places),
        max_value=Decimal("9999999999999." + "9" * int_places),
        allow_nan=False,
        allow_infinity=False,
        places=int_places,
    )


_DECIMALS = _decimals(5)
_DECIMALS_401 = _decimals(9)
_TEXT = (
    st.text(
        alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ÁÉÍÓÚÃÕÇáéíóúãõç&<>",
        min_size=1,
        max_size=20,
    )
    .map(str.strip)
    .filter(bool)
)
_CNPJ_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _cnpj_with_check_digits(str_base: str) -> str:  # complexity-ok: check-digit loop and rule
    """Append the two check digits to a 12-character alphanumeric CNPJ base.

    Each character counts as its ASCII code minus 48, weighted 2..9 from the right,
    modulo 11 (Receita Federal, alphanumeric CNPJ technical note, 2024).

    Parameters
    ----------
    str_base : str
        Twelve characters from ``[0-9A-Z]``.

    Returns
    -------
    str
        The 14-character CNPJ.
    """
    for _ in range(2):
        int_rest = (
            sum(
                (ord(str_char) - 48) * (int_idx % 8 + 2)
                for int_idx, str_char in enumerate(reversed(str_base))
            )
            % 11
        )
        str_base += str(0 if int_rest < 2 else 11 - int_rest)
    return str_base


_CNPJ = (
    st.one_of(
        st.text(alphabet=_CNPJ_CHARS[:10], min_size=12, max_size=12),
        st.text(alphabet=_CNPJ_CHARS, min_size=12, max_size=12),
    )
    .map(_cnpj_with_check_digits)
    .filter(is_valid_cnpj)
)
_CPF = st.text(alphabet="0123456789", min_size=11, max_size=11)
_ISIN = st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=12, max_size=12)
_SIDES = st.sampled_from(["C", "V"])


def _opt(strategy: st.SearchStrategy, *, drawn: bool = True) -> st.SearchStrategy:
    """Return ``strategy`` or ``None`` when ``drawn``, else always ``None``."""
    return st.one_of(st.none(), strategy) if drawn else st.none()


def _product(cls_position: Position) -> Decimal | None:
    """Return the exact quantity times unit price, the quota value the reader computes."""
    tuple_pair = (cls_position.quantidade, cls_position.preco_unitario)
    with localcontext() as cls_ctx:
        cls_ctx.prec = 80
        return None if None in tuple_pair else tuple_pair[0] * tuple_pair[1]


def _no_valor(cls_position: Position) -> None:
    """Return no value: the reader derives a swap value from two legs the model lacks."""


def _own_valor(cls_position: Position) -> Decimal | None:
    """Return the drawn value unchanged."""
    return cls_position.valor


_DICT_VALOR_RULES = {"cotas": _product, "swap": _no_valor}
assert set(_DICT_VALOR_RULES) <= set(DICT_BLOCKS)


_TIPOS_NOTIONAL = frozenset({"FUTU", "OPTN"})


def _market_priced(cls_position: Position) -> Position:
    """Give a priced position the price type the reader reports: ``MRKT``, or none without one."""
    return replace(
        cls_position, tipo_preco=None if cls_position.preco_unitario is None else "MRKT"
    )


def _exposed(cls_position: Position) -> Position:
    """Apply the exposure the reader derives: ``valor``, or none for a future or an option.

    A future or option exposure comes from fields the model does not carry (``vltotalpos``,
    ``precoexercicio``, the contract size), so the writer leaves them out and the reader finds
    nothing to derive it from.
    """
    return replace(
        cls_position,
        exposicao=None if cls_position.tipo in _TIPOS_NOTIONAL else cls_position.valor,
    )


def _consistent(cls_position: Position) -> Position:
    """Apply what the reader derives: the quota/swap value, and a code that is the CNPJ."""
    cls_map = DICT_BLOCKS[cls_position.bloco]
    fn_valor = _DICT_VALOR_RULES.get(cls_position.bloco, _own_valor)
    return _exposed(
        _market_priced(
            replace(
                cls_position,
                valor=fn_valor(cls_position),
                codigo=cls_position.cnpj
                if cls_map.tuple_codigo == (cls_map.str_cnpj,)
                else cls_position.codigo,
            )
        )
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
        quantidade=_opt(_DECIMALS_401, drawn=bool(cls_map.tuple_quantidade)),
        preco_unitario=_opt(_DECIMALS_401, drawn=bool(cls_map.str_preco)),
        valor=_opt(_DECIMALS_401, drawn=bool(cls_map.tuple_valor)),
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
        patrimonio_liquido=_opt(_DECIMALS_401),
        valor_cota=_opt(_DECIMALS_401, drawn=is_fund),
        cnpj_gestor=_opt(_CNPJ),
        cnpj_administrador=_opt(_CNPJ, drawn=is_fund),
        isin=_opt(_ISIN, drawn=is_fund),
        quantidade=_opt(_DECIMALS_401, drawn=is_fund),
        posicoes=st.lists(_POSITIONS_401, max_size=8).map(tuple),
    )


_PORTFOLIOS_401 = st.booleans().flatmap(lambda is_fund: _portfolio_of(is_fund=is_fund))


def _without_campos(cls_portfolio: Portfolio) -> Portfolio:
    """Drop the raw ``campos``: the reader fills them, the model that was written has none."""
    return replace(
        cls_portfolio,
        posicoes=tuple(replace(cls_pos, campos={}) for cls_pos in cls_portfolio.posicoes),
    )


_TIPOS_50 = (
    "GOVE",
    "CORP",
    "DEBE",
    "EQUI",
    "SHAR",
    "CASH",
    "REAL",
    "LOAN",
    "FUTU",
    "OPTN",
    "SWAP",
    "FWRD",
    "OTHR",
)
_QUOTA_VALUES = st.decimals(
    min_value=Decimal(1),
    max_value=Decimal("9999999999999.99999"),
    allow_nan=False,
    allow_infinity=False,
    places=5,
)


def _quota_code(cls_position: Position) -> Position:
    """Give a quota with a CNPJ that CNPJ as code: the reader reads a quota's code from it."""
    return replace(
        cls_position,
        codigo=(cls_position.cnpj or cls_position.codigo)
        if cls_position.tipo == "SHAR"
        else cls_position.codigo,
    )


_POSITIONS_50 = st.sampled_from(_TIPOS_50).flatmap(
    lambda str_tipo: (
        st.builds(
            Position,
            tipo=st.just(str_tipo),
            bloco=st.just(str_tipo),
            codigo=_opt(_TEXT),
            isin=_opt(_ISIN),
            cnpj=_opt(_CNPJ),
            quantidade=_opt(_DECIMALS),
            preco_unitario=_opt(_DECIMALS),
            valor=_opt(_DECIMALS),
            lado=_opt(_SIDES),
            vencimento=_opt(_DATES),
        )
        .map(_quota_code)
        .map(_market_priced)
        .map(_exposed)
    )
)


def _portfolio_50_of(*, is_fund: bool) -> st.SearchStrategy[Portfolio]:
    """Return a strategy of 5.0 portfolios, with what the fund header makes mandatory."""
    return st.builds(
        Portfolio,
        versao=st.just("5.0"),
        tipo_carteira=st.just("fundo" if is_fund else "carteira"),
        cnpj=_CNPJ if is_fund else st.one_of(_CNPJ, _CPF),
        nome=_opt(_TEXT),
        data_posicao=_DATES,
        patrimonio_liquido=_DECIMALS,
        valor_cota=_QUOTA_VALUES,
        cnpj_gestor=_opt(_CNPJ),
        cnpj_administrador=_opt(_CNPJ),
        cnpj_casca=_opt(_CNPJ, drawn=is_fund),
        cnpj_classe=_opt(_CNPJ, drawn=is_fund),
        isin=_opt(_ISIN),
        quantidade=_DECIMALS,
        posicoes=st.lists(_POSITIONS_50, max_size=8).map(tuple),
    )


_PORTFOLIOS_50 = st.booleans().flatmap(lambda is_fund: _portfolio_50_of(is_fund=is_fund))


def _priced(cls_position: Position) -> Position:
    """Give a position what the 5.0 schema mandates, with a price type and exposure that fit it."""
    return _exposed(
        _market_priced(
            replace(
                cls_position,
                preco_unitario=Decimal(1)
                if cls_position.preco_unitario is None
                else abs(cls_position.preco_unitario),
                quantidade=Decimal(1)
                if cls_position.quantidade is None
                else abs(cls_position.quantidade),
                valor=Decimal(1) if cls_position.valor is None else cls_position.valor,
                lado=cls_position.lado or "C",
            )
        )
    )


def _padded_priced(cls_portfolio: Portfolio) -> Portfolio:
    """Apply what the 5.0 schema mandates; the CNPJ is zero-padded so a CPF owner draws as one.

    The CPF-owned portfolio is covered by the ``xfail`` test of the person-owned portfolio
    below; once that writer defect is fixed, drop the padding so this property covers it too.
    """
    return replace(
        cls_portfolio,
        cnpj=cls_portfolio.cnpj.rjust(14, "0"),
        patrimonio_liquido=abs(cls_portfolio.patrimonio_liquido),
        posicoes=tuple(_priced(cls_pos) for cls_pos in cls_portfolio.posicoes),
    )


_PRICED_PORTFOLIOS_50 = _PORTFOLIOS_50.map(_padded_priced)


@given(cls_portfolio=_PORTFOLIOS_401)
def test_round_trip_401_generated_portfolio_preserves_normalized_fields(
    cls_portfolio: Portfolio,
) -> None:
    """Reading what ``write_401`` wrote gives back the portfolio, ``campos`` aside.

    Parameters
    ----------
    cls_portfolio : Portfolio
        A generated 4.01 portfolio.
    """
    (cls_read,) = read_portfolios(write_401(cls_portfolio))
    assert _without_campos(cls_read) == cls_portfolio


@settings(max_examples=min(100, settings().max_examples))
@given(cls_portfolio=_PORTFOLIOS_401)
def test_write_401_read_back_portfolio_rewrites_the_same_bytes(
    cls_portfolio: Portfolio,
) -> None:
    """Writing the portfolio that was read gives the same bytes: the raw fields survive.

    Parameters
    ----------
    cls_portfolio : Portfolio
        A generated 4.01 portfolio.
    """
    bytes_first = write_401(cls_portfolio)
    (cls_read,) = read_portfolios(bytes_first)
    assert write_401(cls_read) == bytes_first


@given(cls_portfolio=_PORTFOLIOS_50)
def test_round_trip_50_generated_portfolio_preserves_normalized_fields(
    cls_portfolio: Portfolio,
) -> None:
    """Reading what ``write_50`` wrote gives back the portfolio, ``campos`` aside.

    Parameters
    ----------
    cls_portfolio : Portfolio
        A generated 5.0 portfolio.
    """
    (cls_read,) = read_portfolios(write_50(cls_portfolio))
    assert _without_campos(cls_read) == cls_portfolio


def test_round_trip_50_keeps_the_administrator() -> None:
    """The administrator a 5.0 portfolio carries survives a write and a read."""
    cls_portfolio = Portfolio(
        versao="5.0",
        tipo_carteira="fundo",
        cnpj="11222333000181",
        nome=None,
        data_posicao=date(2026, 12, 3),
        patrimonio_liquido=Decimal(10),
        valor_cota=Decimal(1),
        cnpj_administrador="44555666000100",
    )
    assert read_portfolios(write_50(cls_portfolio))[0].cnpj_administrador == "44555666000100"


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="write_50 writes the scheme 'CPF' for a person-owned portfolio; the XSD needs 4 chars",
)
def test_write_50_meets_the_xsd_for_a_person_owned_portfolio() -> None:
    """A ``carteira`` owned by a CPF, with a position, validates against the schema."""
    cls_portfolio = Portfolio(
        versao="5.0",
        tipo_carteira="carteira",
        cnpj="12345678909",
        nome=None,
        data_posicao=date(2026, 12, 3),
        patrimonio_liquido=Decimal(10),
        valor_cota=Decimal(1),
        posicoes=(
            Position(
                tipo="GOVE",
                bloco="GOVE",
                quantidade=Decimal(1),
                preco_unitario=Decimal(1),
                valor=Decimal(1),
                lado="C",
            ),
        ),
    )
    assert not [str_msg for str_msg in _xsd_errors(write_50(cls_portfolio)) if "'CPF'" in str_msg]


@settings(max_examples=min(100, settings().max_examples))
@given(cls_portfolio=_PRICED_PORTFOLIOS_50)
def test_write_50_priced_portfolio_validates_against_the_published_xsd(
    cls_portfolio: Portfolio,
) -> None:
    """A 5.0 portfolio whose positions carry what the schema mandates validates against it.

    Parameters
    ----------
    cls_portfolio : Portfolio
        A generated 5.0 portfolio with the schema-mandated position fields.
    """
    assert _xsd_errors(write_50(cls_portfolio)) == []


@pytest.mark.parametrize(
    ("dict_env", "tup_expected"),
    [({"HYPOTHESIS_PROFILE": "precommit"}, ("precommit", True, 20)), ({}, ("ci", False, 200))],
)
def test_hypothesis_profile_is_selected_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
    *,
    dict_env: dict[str, str],
    tup_expected: tuple[str, bool, int],
) -> None:
    """Load the profile named by HYPOTHESIS_PROFILE, defaulting to ci."""
    str_previous = settings.get_current_profile_name()
    spec = importlib.util.spec_from_file_location(
        "_conftest_probe", Path(__file__).parents[1] / "conftest.py"
    )
    module = importlib.util.module_from_spec(spec)
    monkeypatch.delenv("HYPOTHESIS_PROFILE", raising=False)
    list(map(partial(monkeypatch.setenv, "HYPOTHESIS_PROFILE"), dict_env.values()))
    try:
        spec.loader.exec_module(module)
        str_loaded = module.load_hypothesis_profile()
        tup_seen = (str_loaded, settings().derandomize, settings().max_examples)
    finally:
        settings.load_profile(str_previous)
    assert tup_seen == tup_expected


@pytest.mark.parametrize(
    "tup_case",
    [("12ABC34501DE", "12ABC34501DE35"), ("112223330001", "11222333000181")],
)
def test_cnpj_check_digits_known_vectors(tup_case: tuple[str, str]) -> None:
    """The check-digit helper reproduces known alphanumeric and numeric CNPJs.

    Parameters
    ----------
    tup_case : tuple[str, str]
        Twelve-character CNPJ base and the full CNPJ with its two check digits.
    """
    assert _cnpj_with_check_digits(tup_case[0]) == tup_case[1]
