"""Unit tests for ``tipo_preco``, the normalised ``lado`` and the securities-lending leg (#26).

Data is synthetic: the 4.01 and 5.0 fixtures under ``tests/unit/data``, with the position under
test rewritten in the test.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from functools import reduce
from pathlib import Path
import re

import pytest

from layouts_anbima import Portfolio, Position, read_portfolios, write_50, write_401
from layouts_anbima._internal.utils.anbima_401 import _side


PATH_DATA = Path(__file__).resolve().parent / "data"
STR_401 = (PATH_DATA / "posicao_401_fundo.xml").read_text(encoding="utf-8")
STR_401_BLOCKS = (PATH_DATA / "posicao_401_blocos.xml").read_text(encoding="utf-8")
STR_50 = (PATH_DATA / "posicao_50_fundo.xml").read_text(encoding="utf-8")
STR_GOVE_VALUES = (
    "<qtdisponivel>30.000000000</qtdisponivel>",
    "<qtgarantia>1.000000000</qtgarantia>",
    "<valorfindisp>600000.00</valorfindisp>",
    "<valorfinemgar>20000.00</valorfinemgar>",
)


def _price_50(*, str_type: str, str_amount: str) -> str:
    """Return one 5.0 ``PricDtls``.

    Parameters
    ----------
    str_type : str
        ``Tp/Cd`` price type.
    str_amount : str
        The amount.

    Returns
    -------
    str
        The XML.
    """
    return (
        f"<doc:PricDtls><doc:Tp><doc:Cd>{str_type}</doc:Cd></doc:Tp>"
        f'<doc:Val><doc:Amt Ccy="BRL">{str_amount}</doc:Amt></doc:Val>'
        "<doc:ValTp><doc:ValTp>PARV</doc:ValTp></doc:ValTp></doc:PricDtls>"
    )


def _read_50(
    *, str_tipo: str, str_side: str, str_prices: str, str_sign: str = "true", str_code: str = "X1"
) -> Position:
    """Read the 5.0 fixture with its future replaced by a position built here.

    Parameters
    ----------
    str_tipo : str
        ``TABELA NIVEL 1`` code.
    str_side : str
        ``ShrtLngInd`` text.
    str_prices : str
        XML of the ``PricDtls`` entries, in order.
    str_sign : str
        ``Sgn`` of the holding value, which is ``100.00``.
    str_code : str
        Ticker.

    Returns
    -------
    Position
        The replaced position.
    """
    str_balance = (
        "<doc:BalForSubAcct><doc:FinInstrmId>"
        f"<doc:OthrId><doc:Id>{str_code}</doc:Id><doc:Tp><doc:Prtry>TICKER</doc:Prtry></doc:Tp>"
        "</doc:OthrId>"
        f"<doc:OthrId><doc:Id>{str_tipo}</doc:Id><doc:Tp><doc:Prtry>TABELA NIVEL 1</doc:Prtry>"
        "</doc:Tp></doc:OthrId></doc:FinInstrmId>"
        f"<doc:AggtBal><doc:ShrtLngInd>{str_side}</doc:ShrtLngInd><doc:Qty><doc:Qty><doc:Qty>"
        "<doc:Unit>10</doc:Unit></doc:Qty></doc:Qty></doc:Qty></doc:AggtBal>"
        f"{str_prices}"
        '<doc:AcctBaseCcyAmts><doc:HldgVal><doc:Amt Ccy="BRL">100.00</doc:Amt>'
        f"<doc:Sgn>{str_sign}</doc:Sgn></doc:HldgVal></doc:AcctBaseCcyAmts>"
        "</doc:BalForSubAcct>"
    )
    str_pattern = r"<doc:BalForSubAcct>.*?</doc:BalForSubAcct>"
    str_future = re.findall(str_pattern, STR_50, flags=re.DOTALL)[1]
    return read_portfolios(STR_50.replace(str_future, str_balance).encode())[0].posicoes[1]


def _read_401(*, str_xml: str = STR_401, str_bloco: str) -> Position:
    """Read a 4.01 document and return the first position of a block.

    Parameters
    ----------
    str_xml : str
        The document.
    str_bloco : str
        Block name.

    Returns
    -------
    Position
        The position.
    """
    return next(
        cls_position
        for cls_position in read_portfolios(str_xml.encode())[0].posicoes
        if cls_position.bloco == str_bloco
    )


def _resign(*, str_tag: str, str_sign: str) -> str:
    """Return a quantity or value tag with its number prefixed by a sign, or zeroed.

    Parameters
    ----------
    str_tag : str
        The tag, e.g. ``<qtdisponivel>30</qtdisponivel>``.
    str_sign : str
        Prefix of the number: ``-`` sells it, empty holds it, ``0`` zeroes it.

    Returns
    -------
    str
        The tag.
    """
    str_open, _, str_rest = str_tag.partition(">")
    str_number, _, str_close = str_rest.partition("<")
    str_new = "0" if str_sign == "0" else f"{str_sign}{str_number}"
    return f"{str_open}>{str_new}<{str_close}"


def _lending_401(*, str_classe: str, str_sign: str = "") -> str:
    """Return the 4.01 fixture with its government bond turned into a loan leg.

    Parameters
    ----------
    str_classe : str
        ``classeoperacao`` to give it (``D`` or ``T``).
    str_sign : str
        Prefix of its quantities and values: ``-`` sells it, empty holds it, ``0`` zeroes them
        (a source that cannot tell).

    Returns
    -------
    str
        The document.
    """
    str_xml = STR_401.replace(
        "<classeoperacao>C</classeoperacao>", f"<classeoperacao>{str_classe}</classeoperacao>", 1
    )
    return reduce(
        lambda str_acc, str_tag: str_acc.replace(
            str_tag, _resign(str_tag=str_tag, str_sign=str_sign), 1
        ),
        STR_GOVE_VALUES,
        str_xml,
    )


def _with(cls_position: Position, *, str_xml: str = STR_401) -> Portfolio:
    """Return the fixture's fund holding only this position.

    Parameters
    ----------
    cls_position : Position
        The single position.
    str_xml : str
        The fixture to take the portfolio from.

    Returns
    -------
    Portfolio
        The portfolio.
    """
    return replace(read_portfolios(str_xml.encode())[0], posicoes=(cls_position,))


def _shrt_lng(cls_position: Position) -> tuple[str, str]:
    """Write a position as 5.0 and return its ``ShrtLngInd`` and holding value ``Sgn``.

    Parameters
    ----------
    cls_position : Position
        The position.

    Returns
    -------
    tuple of (str, str)
        The two texts.
    """
    str_xml = write_50(_with(cls_position)).decode()
    str_balance = re.findall(
        r"<doc:BalForSubAcct>.*?</doc:BalForSubAcct>", str_xml, flags=re.DOTALL
    )[0]
    return (
        re.findall(r"<doc:ShrtLngInd>(\w+)<", str_balance)[0],
        re.findall(r"<doc:Sgn>(\w+)<", str_balance)[0],
    )


def test_read_50_curve_marked_position_takes_the_indc_price() -> None:
    """A position with only an ``INDC`` price has it as ``preco_unitario``, typed ``INDC``."""
    cls_position = _read_50(
        str_tipo="CORP",
        str_side="LONG",
        str_prices=_price_50(str_type="INDC", str_amount="1050.25"),
    )
    assert (cls_position.preco_unitario, cls_position.tipo_preco) == (Decimal("1050.25"), "INDC")


def test_read_50_market_price_wins_over_the_curve_price() -> None:
    """With both, ``MRKT`` is the position's price whatever the order."""
    cls_position = _read_50(
        str_tipo="CORP",
        str_side="LONG",
        str_prices=_price_50(str_type="INDC", str_amount="1050.25")
        + _price_50(str_type="MRKT", str_amount="1040.10"),
    )
    assert (cls_position.preco_unitario, cls_position.tipo_preco) == (Decimal("1040.10"), "MRKT")


def test_read_50_option_keeps_offr_and_bide_by_type_in_campos() -> None:
    """The option premiums are not the position's price: they stay reachable by their type."""
    cls_option = _read_50(
        str_tipo="OPTN",
        str_side="SHOR",
        str_prices=(
            _price_50(str_type="MRKT", str_amount="2.50")
            + _price_50(str_type="OFFR", str_amount="2.40")
            + _price_50(str_type="BIDE", str_amount="2.60")
        ),
    )
    assert (
        cls_option.preco_unitario,
        cls_option.tipo_preco,
        cls_option.campos["PricDtls[OFFR]/Val/Amt"],
        cls_option.campos["PricDtls[BIDE]/Val/Amt"],
    ) == (Decimal("2.50"), "MRKT", "2.40", "2.60")


def test_read_50_only_offr_and_bide_leave_the_price_and_its_type_unset() -> None:
    """``OFFR`` and ``BIDE`` never stand in for the position price."""
    cls_option = _read_50(
        str_tipo="OPTN",
        str_side="LONG",
        str_prices=_price_50(str_type="OFFR", str_amount="2.40")
        + _price_50(str_type="BIDE", str_amount="2.60"),
    )
    assert (cls_option.preco_unitario, cls_option.tipo_preco) == (None, None)


def test_read_50_typed_prices_reach_the_writer_without_a_stray_leaf() -> None:
    """The by-type copies in ``campos`` are not written as leaves: a round trip is lossless."""
    cls_option = _read_50(
        str_tipo="OPTN",
        str_side="SHOR",
        str_prices=_price_50(str_type="MRKT", str_amount="2.50")
        + _price_50(str_type="OFFR", str_amount="2.40"),
    )
    cls_with = _with(cls_option, str_xml=STR_50)
    assert read_portfolios(write_50(cls_with)) == [cls_with]


def test_read_50_di1_short_keeps_the_pu_side_and_the_adjustment_sign() -> None:
    """A DI1 ``SHOR`` stays ``V``: ``lado`` is the PU side, never re-signed to the rate side."""
    cls_di1 = _read_50(
        str_tipo="FUTU",
        str_side="SHOR",
        str_prices=_price_50(str_type="MRKT", str_amount="98765.43210"),
        str_sign="false",
        str_code="DI1F27",
    )
    assert (cls_di1.lado, cls_di1.valor, cls_di1.tipo_preco) == ("V", Decimal("-100.00"), "MRKT")


def test_read_50_di1_short_writes_back_short_with_a_false_sign() -> None:
    """The DI1 ``SHOR`` position is written back as ``SHOR`` with the same adjustment sign."""
    cls_di1 = _read_50(
        str_tipo="FUTU",
        str_side="SHOR",
        str_prices=_price_50(str_type="MRKT", str_amount="98765.43210"),
        str_sign="false",
        str_code="DI1F27",
    )
    assert _shrt_lng(cls_di1) == ("SHOR", "false")


@pytest.mark.parametrize(
    ("str_bloco", "str_xml", "str_expected"),
    [
        ("titpublico", STR_401, "MRKT"),
        ("opcoesderiv", STR_401_BLOCKS, "MRKT"),
        ("futuros", STR_401, None),
    ],
)
def test_read_401_position_pu_is_typed_mrkt(
    *, str_bloco: str, str_xml: str, str_expected: str | None
) -> None:
    """``puposicao`` is the ``MRKT`` price; a block with no price field has no type.

    Parameters
    ----------
    str_bloco : str
        Block to read.
    str_xml : str
        The document holding it.
    str_expected : str or None
        Expected ``tipo_preco``.
    """
    assert _read_401(str_xml=str_xml, str_bloco=str_bloco).tipo_preco == str_expected


def test_read_401_purchase_pu_stands_in_as_offr_when_the_position_pu_is_blank() -> None:
    """``pucompra`` is the ``OFFR`` price, used only without ``puposicao``."""
    str_xml = STR_401.replace("<puposicao>20000.00000000</puposicao>", "<puposicao></puposicao>")
    cls_position = _read_401(str_xml=str_xml, str_bloco="titpublico")
    assert (cls_position.preco_unitario, cls_position.tipo_preco) == (Decimal("16000"), "OFFR")


def test_read_401_and_read_50_option_agree_on_tipo_preco_and_lado() -> None:
    """The same option, short and marked to market, reads the same from both versions."""
    cls_50 = _read_50(
        str_tipo="OPTN",
        str_side="SHOR",
        str_prices=_price_50(str_type="MRKT", str_amount="2.50")
        + _price_50(str_type="OFFR", str_amount="2.4"),
    )
    str_xml = STR_401_BLOCKS.replace(
        "<valorfinanceiro>400.00</valorfinanceiro>",
        "<valorfinanceiro>400.00</valorfinanceiro><classeoperacao>V</classeoperacao>",
    )
    cls_401 = _read_401(str_xml=str_xml, str_bloco="opcoesderiv")
    assert (cls_50.tipo_preco, cls_50.lado) == (cls_401.tipo_preco, cls_401.lado) == ("MRKT", "V")


@pytest.mark.parametrize(
    ("str_classe", "str_sign", "tuple_expected"),
    [
        ("D", "", ("C", "doador")),
        ("T", "", ("C", "tomador")),
        ("T", "-", ("V", "tomador")),
        ("T", "0", (None, "tomador")),
    ],
)
def test_read_401_lending_leg_is_explicit_and_the_side_follows_the_source(
    *, str_classe: str, str_sign: str, tuple_expected: tuple[str | None, str]
) -> None:
    """Lender is ``C``; a borrower is ``C`` held, ``V`` sold, unknown when the source is silent.

    Parameters
    ----------
    str_classe : str
        ``classeoperacao``.
    str_sign : str
        ``-`` sold, empty held, ``0`` undecidable.
    tuple_expected : tuple of (str or None, str)
        Expected ``(lado, ponta_emprestimo)``.
    """
    cls_position = _read_401(
        str_xml=_lending_401(str_classe=str_classe, str_sign=str_sign), str_bloco="titpublico"
    )
    assert (cls_position.lado, cls_position.ponta_emprestimo) == tuple_expected


def test_read_401_a_plain_buy_or_sale_has_no_loan_leg() -> None:
    """``C`` and ``V`` are not lending."""
    assert [
        _read_401(str_bloco=str_bloco).ponta_emprestimo for str_bloco in ("titpublico", "futuros")
    ] == [None, None]


@pytest.mark.parametrize(
    ("str_classe", "str_sign", "tuple_expected"),
    [
        ("D", "", ("LONG", "true")),
        ("T", "", ("LONG", "true")),
        ("T", "-", ("SHOR", "false")),
    ],
)
def test_write_50_lending_side_and_sign_follow_annex_viii(
    *, str_classe: str, str_sign: str, tuple_expected: tuple[str, str]
) -> None:
    """Lender: ``LONG`` (our reading). Borrower held: ``LONG``, sign true; sold: ``SHOR``, false.

    ANBIMA 5.0 manual, Anexo VIII (Operacao Emprestimo de Ativos).

    Parameters
    ----------
    str_classe : str
        ``classeoperacao`` of the 4.01 source.
    str_sign : str
        ``-`` sold, empty held.
    tuple_expected : tuple of (str, str)
        Expected ``ShrtLngInd`` and ``Sgn``.
    """
    cls_position = _read_401(
        str_xml=_lending_401(str_classe=str_classe, str_sign=str_sign), str_bloco="titpublico"
    )
    assert _shrt_lng(cls_position) == tuple_expected


def test_write_50_undecidable_borrower_raises_instead_of_guessing() -> None:
    """A borrower whose source tells neither held nor sold is refused."""
    cls_position = _read_401(
        str_xml=_lending_401(str_classe="T", str_sign="0"), str_bloco="titpublico"
    )
    with pytest.raises(ValueError, match="undecidable"):
        _shrt_lng(cls_position)


def test_write_50_lender_that_is_short_is_refused() -> None:
    """A lender is ``LONG``; a contradicting ``lado`` is a conflict, not silently overridden."""
    cls_position = Position(tipo="LOAN", bloco="LOAN", lado="V", ponta_emprestimo="doador")
    with pytest.raises(ValueError, match="lender"):
        _shrt_lng(cls_position)


@pytest.mark.parametrize("str_classe", ["D", "T"])
def test_write_401_round_trips_the_loan_leg(str_classe: str) -> None:
    """``D`` and ``T`` come back as the leg they were, side included.

    Parameters
    ----------
    str_classe : str
        ``classeoperacao`` of the source.
    """
    cls_portfolio = read_portfolios(_lending_401(str_classe=str_classe).encode())[0]
    assert read_portfolios(write_401(cls_portfolio)) == [cls_portfolio]


def test_write_401_writes_an_offr_price_to_the_purchase_field() -> None:
    """Without ``campos``, ``OFFR`` goes to ``pucompra`` and leaves ``puposicao`` out."""
    cls_position = Position(
        tipo="GOVE",
        bloco="titpublico",
        preco_unitario=Decimal("16000"),
        tipo_preco="OFFR",
        lado="C",
    )
    str_xml = write_401(_with(cls_position)).decode()
    assert ("<pucompra>16000</pucompra>" in str_xml, "<puposicao>" in str_xml) == (True, False)


@pytest.mark.parametrize("str_type", ["MRKT", "INDC", "OFFR", "BIDE"])
def test_write_50_writes_the_price_type(str_type: str) -> None:
    """``tipo_preco`` is the ``Tp/Cd`` of the written price.

    Parameters
    ----------
    str_type : str
        Price type.
    """
    cls_position = Position(
        tipo="CORP", bloco="CORP", preco_unitario=Decimal("10.5"), tipo_preco=str_type
    )
    str_xml = write_50(_with(cls_position)).decode()
    assert f"<doc:Cd>{str_type}</doc:Cd>" in str_xml


def test_write_50_price_without_a_type_is_written_as_market() -> None:
    """A hand-built position with a price and no ``tipo_preco`` keeps the ``MRKT`` default."""
    cls_position = Position(tipo="CORP", bloco="CORP", preco_unitario=Decimal("10.5"))
    str_xml = write_50(_with(cls_position)).decode()
    assert "<doc:Cd>MRKT</doc:Cd>" in str_xml


@pytest.mark.parametrize("dict_kwargs", [{"tipo_preco": "SHRT"}, {"ponta_emprestimo": "lender"}])
def test_position_refuses_a_value_outside_the_vocabulary(dict_kwargs: dict[str, str]) -> None:
    """``tipo_preco`` and ``ponta_emprestimo`` accept only their documented values.

    Parameters
    ----------
    dict_kwargs : dict[str, str]
        The offending field.
    """
    with pytest.raises(ValueError, match="is not one of"):
        Position(tipo="LOAN", bloco="LOAN", **dict_kwargs)


def test_read_50_indc_price_round_trips_with_its_currency() -> None:
    """An ``INDC``-only price keeps its ``Ccy`` through ``write_50``."""
    cls_future = _read_50(
        str_tipo="FUTU",
        str_side="LONG",
        str_prices=_price_50(str_type="INDC", str_amount="9.99"),
    )
    cls_with = _with(cls_future, str_xml=STR_50)
    assert read_portfolios(write_50(cls_with)) == [cls_with]


def test_borrower_side_skips_a_nan_amount_and_reads_the_rest() -> None:
    """A NaN quantity says nothing: the finite value still gives the side."""
    assert _side("T", tuple_signed=(Decimal("NaN"), Decimal("-1"))) == ("V", "tomador")


def test_borrower_side_with_only_a_nan_amount_has_no_side() -> None:
    """A lone NaN amount must not crash the read: the side is unknown."""
    assert _side("T", tuple_signed=(Decimal("NaN"),)) == (None, "tomador")


def test_side_outside_the_vocabulary_is_refused_at_construction() -> None:
    """``lado`` is ``C``, ``V`` or ``None``: ``D`` and ``T`` are loan legs, not sides."""
    with pytest.raises(ValueError, match="lado"):
        Position(tipo="FUTU", bloco="FUTU", lado="D")


def test_read_401_forward_class_a_survives_a_round_trip() -> None:
    """``classeoperacao`` ``A`` has no side; it stays in ``campos`` and is written back."""
    cls_forward = _read_401(
        str_xml=_lending_401(str_classe="A", str_sign=""), str_bloco="titpublico"
    )
    cls_with = _with(cls_forward, str_xml=STR_401)
    assert read_portfolios(write_401(cls_with)) == [cls_with]


def test_read_50_curve_priced_future_has_no_exposure() -> None:
    """An ``INDC``-only future is not marked to market: its exposure is ``None``, not a guess."""
    cls_future = _read_50(
        str_tipo="FUTU",
        str_side="LONG",
        str_prices=_price_50(str_type="INDC", str_amount="9.99"),
    )
    assert cls_future.exposicao is None


def test_read_50_curve_price_listed_first_round_trips_with_the_market_price() -> None:
    """``INDC`` before ``MRKT`` reads as ``MRKT`` and writes back without a duplicate entry."""
    cls_future = _read_50(
        str_tipo="FUTU",
        str_side="LONG",
        str_prices=_price_50(str_type="INDC", str_amount="9.00")
        + _price_50(str_type="MRKT", str_amount="9.50"),
    )
    cls_with = _with(cls_future, str_xml=STR_50)
    assert read_portfolios(write_50(cls_with)) == [cls_with]
