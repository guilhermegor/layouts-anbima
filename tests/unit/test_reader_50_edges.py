"""Unit tests for 5.0 sign handling and number-exponent limits."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from layouts_anbima import Position, read_portfolios, write_50


PATH_50 = Path(__file__).resolve().parent / "data" / "posicao_50_fundo.xml"


@pytest.mark.parametrize("str_sign", ["false", "0"])
def test_read_50_false_sign_negates_the_amount(str_sign: str) -> None:
    """``Sgn`` is an ``xs:boolean``: both ``false`` and ``0`` make the amount negative.

    Parameters
    ----------
    str_sign : str
        Spelling of the false boolean.
    """
    bytes_xml = PATH_50.read_bytes().replace(
        b"<doc:Sgn>true</doc:Sgn>", f"<doc:Sgn>{str_sign}</doc:Sgn>".encode(), 1
    )
    assert read_portfolios(bytes_xml)[0].posicoes[0].valor == Decimal("-201.00")


def test_read_50_true_sign_keeps_the_amount() -> None:
    """``Sgn`` ``true`` leaves the amount positive."""
    assert read_portfolios(PATH_50)[0].posicoes[0].valor == Decimal("201.00")


def test_read_50_huge_exponent_is_a_value_error() -> None:
    """An exponent that would overflow later arithmetic is rejected at the field."""
    bytes_xml = PATH_50.read_bytes().replace(b">201.00<", b">1e999999999<", 1)
    with pytest.raises(ValueError, match="HldgVal"):
        read_portfolios(bytes_xml)


def test_positions_and_portfolios_are_hashable() -> None:
    """Frozen models hash, so they can sit in sets and dict keys."""
    assert len({hash(cls_portfolio) for cls_portfolio in read_portfolios(PATH_50)}) == 1


def test_read_50_negated_amount_is_exact_beyond_28_digits() -> None:
    """Negating a long amount does not round it to the default 28 digits."""
    bytes_xml = PATH_50.read_bytes().replace(
        b'<doc:Amt Ccy="BRL">201.00</doc:Amt><doc:Sgn>true',
        b'<doc:Amt Ccy="BRL">12345678901234567890123456789.123</doc:Amt><doc:Sgn>false',
        1,
    )
    assert read_portfolios(bytes_xml)[0].posicoes[0].valor == Decimal(
        "-12345678901234567890123456789.123"
    )


def test_read_50_quota_code_is_the_cnpj_even_with_a_ticker() -> None:
    """A listed fund's ticker does not replace the CNPJ as the quota code."""
    bytes_xml = PATH_50.read_bytes().replace(
        b"<doc:OthrId><doc:Id>SHAR</doc:Id>",
        b"<doc:OthrId><doc:Id>XPTO11</doc:Id><doc:Tp><doc:Prtry>TICKER</doc:Prtry></doc:Tp></doc:OthrId>"
        b"<doc:OthrId><doc:Id>SHAR</doc:Id>",
        1,
    )
    assert read_portfolios(bytes_xml)[0].posicoes[0].codigo == "55666777000145"


def test_read_entity_expansion_is_refused() -> None:
    """An XML entity declaration is rejected by the parser, not expanded."""
    bytes_xml = b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'
    with pytest.raises(ValueError, match="[Ee]ntit"):
        read_portfolios(bytes_xml)


def test_read_50_masked_position_cnpj_is_unmasked() -> None:
    """A masked CNPJ id reads as bare digits, for the field and the quota code."""
    bytes_xml = PATH_50.read_bytes().replace(b">55666777000145<", b">55.666.777/0001-45<", 1)
    cls_position = read_portfolios(bytes_xml)[0].posicoes[0]
    assert (cls_position.cnpj, cls_position.codigo) == ("55666777000145", "55666777000145")


def test_read_50_masked_portfolio_cnpj_is_unmasked() -> None:
    """A masked fund CNPJ reads as bare digits."""
    bytes_xml = PATH_50.read_bytes().replace(b">11222333000181<", b">11.222.333/0001-81<", 1)
    assert read_portfolios(bytes_xml)[0].cnpj == "11222333000181"


def test_read_50_date_with_trailing_junk_is_rejected() -> None:
    """A date followed by anything but a time part is invalid, not truncated."""
    bytes_xml = PATH_50.read_bytes().replace(b"2026-12-03<", b"2026-12-03xyz<", 1)
    with pytest.raises(ValueError, match="StmtDtTm"):
        read_portfolios(bytes_xml)


@pytest.mark.parametrize("str_zone", ["Z", "+03:00", "-03:00"])
def test_read_50_date_with_timezone_is_read(str_zone: str) -> None:
    """An ``xs:date`` may carry a timezone; the written date is kept.

    Parameters
    ----------
    str_zone : str
        Timezone suffix.
    """
    bytes_xml = PATH_50.read_bytes().replace(b"2026-12-03<", f"2026-12-03{str_zone}<".encode(), 1)
    assert read_portfolios(bytes_xml)[0].data_posicao == date(2026, 12, 3)


_STR_MARKET_PRICE = (
    "<doc:PricDtls><doc:Tp><doc:Cd>MRKT</doc:Cd></doc:Tp>"
    '<doc:Val><doc:Amt Ccy="BRL">275.5</doc:Amt></doc:Val>'
    "<doc:ValTp><doc:Cd>PRCT</doc:Cd></doc:ValTp></doc:PricDtls>"
)
_STR_SIZE = "<doc:CtrctSz><doc:Unit>50</doc:Unit></doc:CtrctSz>"
_STR_STRIKE = (
    "<doc:StrkPric><doc:Tp><doc:Cd>PARV</doc:Cd></doc:Tp>"
    '<doc:Val><doc:Amt Ccy="BRL">12.5</doc:Amt></doc:Val></doc:StrkPric>'
)


def _derivative(*, str_tipo: str, str_attrs: str, str_price: str) -> Position:
    """Return the fixture's derivative position rewritten as ``str_tipo``.

    Parameters
    ----------
    str_tipo : str
        ``TABELA NIVEL 1`` code to give it (``FUTU`` or ``OPTN``).
    str_attrs : str
        XML added to its ``FinInstrmAttrbts``.
    str_price : str
        XML of the ``PricDtls`` to give it; empty for none.

    Returns
    -------
    Position
        The derivative, a short of 10 units with ``valor`` -1500.00.
    """
    str_holding = '<doc:AcctBaseCcyAmts><doc:HldgVal><doc:Amt Ccy="BRL">1500.00'
    bytes_xml = (
        PATH_50.read_bytes()
        .replace(b"<doc:Id>FUTU</doc:Id>", f"<doc:Id>{str_tipo}</doc:Id>".encode(), 1)
        .replace(
            b"<doc:XpryDt>2027-01-04</doc:XpryDt>",
            b"<doc:XpryDt>2027-01-04</doc:XpryDt>" + str_attrs.encode(),
            1,
        )
        .replace(str_holding.encode(), (str_price + str_holding).encode(), 1)
    )
    return read_portfolios(bytes_xml)[0].posicoes[1]


def test_exposicao_50_future_is_quantity_price_size_negative_when_short() -> None:
    """Quantity times market price times ``CtrctSz``; the short side makes it negative."""
    cls_future = _derivative(str_tipo="FUTU", str_attrs=_STR_SIZE, str_price=_STR_MARKET_PRICE)
    assert cls_future.exposicao == Decimal("-137750.0")


def test_exposicao_50_future_without_size_is_none() -> None:
    """A future with no ``CtrctSz`` has no exposure, never a guess."""
    cls_future = _derivative(str_tipo="FUTU", str_attrs="", str_price=_STR_MARKET_PRICE)
    assert cls_future.exposicao is None


def test_exposicao_50_future_without_price_is_none() -> None:
    """A future with no market price has no exposure."""
    cls_future = _derivative(str_tipo="FUTU", str_attrs=_STR_SIZE, str_price="")
    assert cls_future.exposicao is None


def test_exposicao_50_option_is_quantity_times_strike_times_size() -> None:
    """Plain notional: quantity times strike times ``CtrctSz``."""
    cls_option = _derivative(str_tipo="OPTN", str_attrs=_STR_STRIKE + _STR_SIZE, str_price="")
    assert cls_option.exposicao == Decimal("-6250.0")


def test_exposicao_50_option_without_size_uses_one() -> None:
    """With no ``CtrctSz`` the contract size is 1, as in 4.01."""
    cls_option = _derivative(str_tipo="OPTN", str_attrs=_STR_STRIKE, str_price="")
    assert cls_option.exposicao == Decimal("-125.0")


def test_exposicao_50_option_with_zero_size_is_zero() -> None:
    """A ``CtrctSz`` of 0 is a size of 0, not an absent one."""
    str_size = "<doc:CtrctSz><doc:Unit>0</doc:Unit></doc:CtrctSz>"
    cls_option = _derivative(str_tipo="OPTN", str_attrs=_STR_STRIKE + str_size, str_price="")
    assert cls_option.exposicao == 0


def test_exposicao_50_option_bad_exercise_price_is_reported_as_exrcpric() -> None:
    """A strike read from the ``ExrcPric`` fallback is named as such in the parse error."""
    str_exercise = _STR_STRIKE.replace("StrkPric", "ExrcPric").replace("12.5", "abc")
    with pytest.raises(ValueError, match="ExrcPric"):
        _derivative(str_tipo="OPTN", str_attrs=str_exercise, str_price="")


def test_exposicao_50_option_without_strike_is_none() -> None:
    """An option with no strike has no exposure."""
    assert _derivative(str_tipo="OPTN", str_attrs="", str_price="").exposicao is None


def test_exposicao_50_other_classes_equal_valor() -> None:
    """A 5.0 quota has ``exposicao == valor``."""
    cls_quota = read_portfolios(PATH_50)[0].posicoes[0]
    assert cls_quota.exposicao == cls_quota.valor == Decimal("201.00")


def test_read_50_second_balforacct_is_refused() -> None:
    """A statement with two ``BalForAcct`` sections raises: the model holds one fund per statement.

    Source: ANBIMA, *Manual de Preenchimento - Arquivo de Posicao 5.0*, section 5 (a class
    with two subclasses sends three ``BalForAcct``: class, subclass A, subclass B) and
    section 6 (assets live under ``SubAcctDtls``); ``semt.003.001.04_BR.xsd`` allows
    ``BalForAcct`` ``maxOccurs="unbounded"``; Galgo's application guide (PA.0072) rejects more
    than one. The manual allows it, but ``Portfolio`` has no class/subclass
    structure, so refusing beats silently reading only the first header.
    """
    bytes_xml = PATH_50.read_bytes()
    int_start = bytes_xml.index(b"<doc:BalForAcct>")
    int_end = bytes_xml.index(b"</doc:BalForAcct>") + len(b"</doc:BalForAcct>")
    bytes_two = bytes_xml[:int_end] + bytes_xml[int_start:int_end] + bytes_xml[int_end:]
    with pytest.raises(ValueError, match="more than one BalForAcct"):
        read_portfolios(bytes_two)


def test_read_50_patrimonio_liquido_is_the_statement_total_holdings_value() -> None:
    """``patrimonio_liquido`` is ``AcctBaseCcyTtlAmts/TtlHldgsValOfStmt``.

    Source: ANBIMA, *Manual de Preenchimento - Arquivo de Posicao 5.0*, section 26
    (``AcctBaseCcyTtlAmts`` [1..1]: "Valor do Patrimonio Liquido do Fundo na moeda base da
    conta", given in modulus, the sign in ``Sgn``) and the overview block H.
    """
    assert read_portfolios(PATH_50)[0].patrimonio_liquido == Decimal("1234567.89")


def test_read_50_future_valor_is_the_signed_daily_adjustment() -> None:
    """A future's ``HldgVal`` is its daily adjustment, negative when the fund pays it.

    Source: ANBIMA, *Manual de Preenchimento - Arquivo de Posicao 5.0*, section 17
    (Futuro), "Valor de Ajuste Futuro ``AcctBaseCcyAmts``": the daily adjustment to pay or
    receive; "se o fundo estiver pagando o ajuste, o campo devera ser preenchido com sinal
    negativo". This is the 4.01 ``vlajuste``.
    """
    assert read_portfolios(PATH_50)[0].posicoes[1].valor == Decimal("-1500.00")


def test_read_50_repeated_othrid_type_keeps_every_id_in_campos() -> None:
    """Two ``OthrId`` of one type are both kept in ``campos``; the first stays the code.

    Source: ANBIMA, *Manual de Preenchimento - Arquivo de Posicao 5.0*, ``OthrId``
    ("subsecao repetitiva": every identification the instrument needs), and
    ``semt.003.001.04_BR.xsd`` (``SecurityIdentification14/OthrId`` ``maxOccurs="unbounded"``,
    no uniqueness constraint on ``Tp``).
    """
    bytes_xml = PATH_50.read_bytes().replace(
        b"<doc:OthrId><doc:Id>DOL</doc:Id><doc:Tp><doc:Prtry>BVMF</doc:Prtry></doc:Tp></doc:OthrId>",
        b"<doc:OthrId><doc:Id>DOL</doc:Id><doc:Tp><doc:Prtry>BVMF</doc:Prtry></doc:Tp></doc:OthrId>"
        b"<doc:OthrId><doc:Id>WDO</doc:Id><doc:Tp><doc:Prtry>BVMF</doc:Prtry></doc:Tp></doc:OthrId>",
        1,
    )
    dict_campos = read_portfolios(bytes_xml)[0].posicoes[1].campos
    assert (dict_campos["OthrId:BVMF"], dict_campos["OthrId:BVMF#2"]) == ("DOL", "WDO")


def test_write_50_repeated_othrid_type_is_written_without_the_suffix() -> None:
    """A repeated ``OthrId`` type is written twice under its own type, never as ``BVMF#2``."""
    bytes_xml = PATH_50.read_bytes().replace(
        b"<doc:OthrId><doc:Id>DOL</doc:Id><doc:Tp><doc:Prtry>BVMF</doc:Prtry></doc:Tp></doc:OthrId>",
        b"<doc:OthrId><doc:Id>DOL</doc:Id><doc:Tp><doc:Prtry>BVMF</doc:Prtry></doc:Tp></doc:OthrId>"
        b"<doc:OthrId><doc:Id>WDO</doc:Id><doc:Tp><doc:Prtry>BVMF</doc:Prtry></doc:Tp></doc:OthrId>",
        1,
    )
    bytes_out = write_50(read_portfolios(bytes_xml)[0])
    dict_campos = read_portfolios(bytes_out)[0].posicoes[1].campos
    assert (dict_campos["OthrId:BVMF"], dict_campos["OthrId:BVMF#2"], b"BVMF#2" in bytes_out) == (
        "DOL",
        "WDO",
        False,
    )


def test_write_50_single_othrid_type_ending_in_a_number_is_kept() -> None:
    """A lone proprietary type such as ``FOO#2`` is not mistaken for a repeat and kept whole."""
    bytes_xml = PATH_50.read_bytes().replace(
        b"<doc:Prtry>BVMF</doc:Prtry>", b"<doc:Prtry>FOO#2</doc:Prtry>", 1
    )
    assert b"<doc:Prtry>FOO#2</doc:Prtry>" in write_50(read_portfolios(bytes_xml)[0])
