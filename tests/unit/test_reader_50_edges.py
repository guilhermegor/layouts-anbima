"""Unit tests for 5.0 sign handling and number-exponent limits."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from layouts_anbima import read_portfolios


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
