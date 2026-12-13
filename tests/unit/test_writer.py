"""Unit tests for the ANBIMA position file 4.01 writer.

Data is synthetic: the fixture under ``tests/unit/data`` and values built in the tests.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from layouts_anbima import Portfolio, Position, read_portfolios, write_401


PATH_FUNDO = Path(__file__).parent / "data" / "posicao_401_fundo.xml"


def _portfolio(
    *, tuple_positions: tuple[Position, ...] = (), str_tipo: str = "fundo"
) -> Portfolio:
    """Return a minimal synthetic portfolio.

    Parameters
    ----------
    tuple_positions : tuple of Position
        Positions of the portfolio.
    str_tipo : str
        ``fundo`` or ``carteira``.

    Returns
    -------
    Portfolio
        The portfolio.
    """
    return Portfolio(
        versao="4.01",
        tipo_carteira=str_tipo,
        cnpj="11222333000181",
        nome="FUNDO SINTETICO",
        data_posicao=date(2026, 12, 3),
        patrimonio_liquido=Decimal("1234567.89"),
        posicoes=tuple_positions,
    )


def _xml_of(cls_position: Position) -> str:
    """Return the 4.01 text of a fund holding one position.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    str
        The decoded document.
    """
    return write_401(_portfolio(tuple_positions=(cls_position,))).decode()


@pytest.mark.parametrize("int_index", [0, 1])
def test_write_401_then_read_returns_the_same_portfolio(int_index: int) -> None:
    """Writing then reading a portfolio gives it back unchanged.

    Parameters
    ----------
    int_index : int
        Portfolio position in the synthetic file (fund, then managed portfolio).
    """
    cls_portfolio = read_portfolios(PATH_FUNDO)[int_index]
    assert read_portfolios(write_401(cls_portfolio)) == [cls_portfolio]


def test_write_401_emits_a_utf8_document() -> None:
    """The output starts with a UTF-8 XML declaration."""
    assert write_401(_portfolio()).startswith(b"<?xml version='1.0' encoding='UTF-8'?>")


def test_write_401_roots_the_document_at_the_4_01_element() -> None:
    """The document root is ``arquivoposicao_4_01``."""
    assert b"<arquivoposicao_4_01>" in write_401(_portfolio())


@pytest.mark.parametrize(
    ("str_tipo", "str_expected"),
    [
        ("fundo", "<cnpj>11222333000181</cnpj>"),
        ("carteira", "<cnpjcpf>11222333000181</cnpjcpf>"),
        ("fundo", "<dtposicao>20261203</dtposicao>"),
        ("fundo", "<patliq>1234567.89</patliq>"),
    ],
)
def test_write_401_header_follows_the_portfolio_kind_and_layout(
    *, str_tipo: str, str_expected: str
) -> None:
    """The header key follows the portfolio kind; dates are ``YYYYMMDD``, amounts exact.

    Parameters
    ----------
    str_tipo : str
        Portfolio kind.
    str_expected : str
        Element expected in the output.
    """
    assert str_expected in write_401(_portfolio(str_tipo=str_tipo)).decode()


def test_write_401_rebuilds_a_position_through_dict_blocks() -> None:
    """A position with no raw fields is written from its normalised values."""
    cls_position = Position(
        tipo="GOVE",
        bloco="titpublico",
        codigo="210100",
        quantidade=Decimal("30.000000000"),
        preco_unitario=Decimal("20000.00000000"),
        valor=Decimal("600000.00"),
        vencimento=date(2028, 9, 1),
    )
    (cls_read,) = read_portfolios(write_401(_portfolio(tuple_positions=(cls_position,))))[
        0
    ].posicoes
    assert (cls_read.codigo, cls_read.quantidade, cls_read.preco_unitario, cls_read.valor) == (
        "210100",
        Decimal("30"),
        Decimal("20000"),
        Decimal("600000.00"),
    )


@pytest.mark.parametrize(
    ("str_expected", "is_expected_in"),
    [("<saldo>10000000</saldo>", True), ("E+", False)],
)
def test_write_401_never_writes_scientific_notation(
    *, str_expected: str, is_expected_in: bool
) -> None:
    """A ``Decimal`` written with an exponent in Python comes out positional.

    Parameters
    ----------
    str_expected : str
        Text looked for in the output.
    is_expected_in : bool
        Whether it must be present.
    """
    cls_position = Position(
        tipo="CASH", bloco="caixa", valor=Decimal("1E+7"), campos={"tpconta": "1"}
    )
    assert (str_expected in _xml_of(cls_position)) is is_expected_in


def test_write_401_keeps_raw_fields_over_the_normalised_ones() -> None:
    """A field in ``campos`` is not overwritten by the normalised value."""
    cls_position = Position(
        tipo="CASH", bloco="caixa", valor=Decimal("5"), campos={"saldo": "1234.56"}
    )
    assert "<saldo>1234.56</saldo>" in _xml_of(cls_position)


def test_write_401_rejects_a_block_without_a_4_01_layout() -> None:
    """A block with no 4.01 layout is rejected with a clear error."""
    with pytest.raises(ValueError, match="DERIVATIVES"):
        write_401(_portfolio(tuple_positions=(Position(tipo="FUTU", bloco="DERIVATIVES"),)))


def test_write_401_rejects_an_unknown_portfolio_kind() -> None:
    """An unknown portfolio kind is rejected."""
    with pytest.raises(ValueError, match="tipo_carteira"):
        write_401(_portfolio(str_tipo="other"))


def test_write_401_writes_the_rest_of_a_partly_split_quantity() -> None:
    """A quantity already split in ``campos`` gets the remainder in the first field."""
    cls_position = Position(
        tipo="GOVE",
        bloco="titpublico",
        quantidade=Decimal("30"),
        campos={"qtgarantia": "5"},
    )
    assert "<qtdisponivel>25</qtdisponivel>" in _xml_of(cls_position)


def test_write_401_rejects_a_split_larger_than_the_amount() -> None:
    """Other split fields above the total are refused instead of written as a negative."""
    cls_position = Position(
        tipo="GOVE",
        bloco="titpublico",
        quantidade=Decimal("30"),
        campos={"qtgarantia": "50"},
    )
    with pytest.raises(ValueError, match="exceed"):
        _xml_of(cls_position)


def test_write_401_keeps_a_negative_split_amount() -> None:
    """A negative amount split in ``campos`` keeps its sign (a short position)."""
    cls_position = Position(
        tipo="GOVE",
        bloco="titpublico",
        quantidade=Decimal("-30"),
        campos={"qtgarantia": "-5"},
    )
    assert "<qtdisponivel>-25</qtdisponivel>" in _xml_of(cls_position)


def test_write_401_rejects_a_non_finite_decimal() -> None:
    """``NaN`` is refused instead of written."""
    cls_position = Position(tipo="GOVE", bloco="titpublico", valor=Decimal("NaN"))
    with pytest.raises(ValueError, match="non-finite"):
        _xml_of(cls_position)


def test_write_401_writes_a_datetime_as_a_plain_date() -> None:
    """A ``datetime`` subclass of ``date`` still comes out as ``YYYYMMDD``."""
    cls_position = Position(
        tipo="GOVE", bloco="titpublico", vencimento=datetime(2028, 9, 1, 10, 30)
    )
    assert "<dtvencimento>20280901</dtvencimento>" in _xml_of(cls_position)
