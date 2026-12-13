"""Unit tests for the 4.01 block mappings, block coverage and layout robustness."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal, Inexact, localcontext
from pathlib import Path

import pytest

from layouts_anbima import Portfolio, Position, read_portfolios
from layouts_anbima._internal.utils.anbima_401 import DICT_BLOCKS


PATH_DATA = Path(__file__).resolve().parent / "data"
PATH_BLOCKS = PATH_DATA / "posicao_401_blocos.xml"
PATH_FUND = PATH_DATA / "posicao_401_fundo.xml"
PATH_50 = PATH_DATA / "posicao_50_fundo.xml"


def _position(str_bloco: str) -> Position:
    """Return the position read from ``str_bloco`` in the blocks fixture.

    Parameters
    ----------
    str_bloco : str
        4.01 block name.

    Returns
    -------
    Position
        The position read from that block.
    """
    return {cls_p.bloco: cls_p for cls_p in read_portfolios(PATH_BLOCKS)[0].posicoes}[str_bloco]


@pytest.mark.parametrize(
    ("str_bloco", "str_attr", "obj_expected"),
    [
        ("titprivado", "tipo", "CORP"),
        ("titprivado", "codigo", "CP01"),
        ("titprivado", "cnpj", "88999000000118"),
        ("titprivado", "quantidade", Decimal("12")),
        ("titprivado", "valor", Decimal("1206.00")),
        ("titprivado", "vencimento", date(2029, 1, 1)),
        ("debenture", "tipo", "DEBE"),
        ("debenture", "codigo", "DEBE11"),
        ("debenture", "cnpj", "99000111000109"),
        ("debenture", "valor", Decimal("5000.00")),
        ("acoes", "tipo", "EQUI"),
        ("acoes", "codigo", "PETR4"),
        ("acoes", "quantidade", Decimal("100")),
        ("acoes", "valor", Decimal("3000.00")),
        ("acoes", "vencimento", None),
        ("opcoesacoes", "tipo", "OPTN"),
        ("opcoesacoes", "codigo", "PETRA1"),
        ("opcoesacoes", "quantidade", Decimal("50")),
        ("opcoesacoes", "valor", Decimal("250.00")),
        ("opcoesacoes", "vencimento", date(2027, 1, 15)),
        ("opcoesderiv", "codigo", "DI1F27"),
        ("opcoesderiv", "quantidade", Decimal("5")),
        ("opcoesderiv", "valor", Decimal("400.00")),
        ("opcoesderiv", "vencimento", date(2027, 1, 4)),
        ("opcoesflx", "codigo", "USD"),
        ("opcoesflx", "quantidade", Decimal("3")),
        ("opcoesflx", "valor", Decimal("90.00")),
        ("opcoesflx", "vencimento", date(2027, 2, 10)),
        ("opcoesmoedasotc", "codigo", "OTC01"),
        ("opcoesmoedasotc", "quantidade", Decimal("7")),
        ("opcoesmoedasotc", "valor", Decimal("70.00")),
        ("termorv", "tipo", "FWRD"),
        ("termorv", "codigo", "VALE3"),
        ("termorv", "quantidade", Decimal("20")),
        ("termorv", "valor", Decimal("600.00")),
        ("termorf", "tipo", "FWRD"),
        ("termorf", "quantidade", Decimal("8")),
        ("termorf", "valor", Decimal("800.00")),
        ("termorf", "vencimento", date(2027, 5, 1)),
        ("forwardsmoedas", "tipo", "FWRD"),
        ("forwardsmoedas", "valor", Decimal("55.50")),
        ("forwardsmoedas", "vencimento", date(2027, 6, 1)),
        ("imoveis", "tipo", "REAL"),
        ("imoveis", "cnpj", "12000111000100"),
        ("imoveis", "valor", Decimal("900000.00")),
        ("participacoes", "tipo", "OTHR"),
        ("participacoes", "codigo", "13000111000100"),
        ("participacoes", "valor", Decimal("12.34")),
        ("fidc", "tipo", "OTHR"),
        ("fidc", "valor", Decimal("56.78")),
    ],
)
def test_read_401_every_remaining_block_maps_its_manual_fields(
    str_bloco: str, *, str_attr: str, obj_expected: object
) -> None:
    """Each block of the blocks fixture maps the field names the ANBIMA manual defines.

    Parameters
    ----------
    str_bloco : str
        4.01 block name.
    str_attr : str
        Position attribute.
    obj_expected : object
        Expected value.
    """
    assert getattr(_position(str_bloco), str_attr) == obj_expected


def test_read_401_fixtures_exercise_every_mapped_block() -> None:
    """The two fixtures together hold exactly the blocks of ``DICT_BLOCKS``."""
    set_blocks = {
        cls_p.bloco
        for path_file in (PATH_FUND, PATH_BLOCKS)
        for cls_portfolio in read_portfolios(path_file)
        for cls_p in cls_portfolio.posicoes
    }
    assert set_blocks == set(DICT_BLOCKS)


def test_read_401_future_value_is_the_daily_adjustment() -> None:
    """A future's ``valor`` is ``vlajuste``, the amount the header adds to its assets."""
    cls_future = {p.bloco: p for p in read_portfolios(PATH_FUND)[0].posicoes}["futuros"]
    assert cls_future.valor == Decimal("-1500.00")


def test_read_401_future_value_agrees_with_the_50_reader() -> None:
    """The 4.01 and 5.0 futures of the synthetic files carry the same ``valor``."""
    cls_future = {p.bloco: p for p in read_portfolios(PATH_FUND)[0].posicoes}["futuros"]
    assert cls_future.valor == read_portfolios(PATH_50)[0].posicoes[1].valor


def test_read_401_future_notional_stays_in_the_raw_fields() -> None:
    """The notional ``vltotalpos`` is not lost, it stays in ``campos``."""
    cls_future = {p.bloco: p for p in read_portfolios(PATH_FUND)[0].posicoes}["futuros"]
    assert cls_future.campos["vltotalpos"] == "-2750000.00"


def test_read_401_unknown_block_is_rejected_by_name() -> None:
    """A block that is neither mapped nor a known non-position one raises, never vanishes."""
    bytes_xml = PATH_FUND.read_bytes().replace(b"<despesas>", b"<novobloco>", 1)
    with pytest.raises(ValueError, match="novobloco"):
        read_portfolios(bytes_xml.replace(b"</despesas>", b"</novobloco>", 1))


def test_read_401_default_namespace_is_read_like_none() -> None:
    """A default ``xmlns`` on the root does not change what is read."""
    bytes_xml = PATH_FUND.read_bytes().replace(
        b"<arquivoposicao_4_01>", b'<arquivoposicao_4_01 xmlns="urn:anbima:posicao">'
    )
    assert read_portfolios(bytes_xml) == read_portfolios(PATH_FUND)


def test_read_401_quota_value_is_exact_beyond_28_digits() -> None:
    """Quantity times price is not rounded to the default 28 significant digits."""
    bytes_xml = (
        PATH_FUND.read_bytes()
        .replace(b"<qtdisponivel>100.500000000", b"<qtdisponivel>12345678901234567.123456789")
        .replace(b"<puposicao>2.00000000", b"<puposicao>98765432101.12345678")
    )
    cls_quota = {p.bloco: p for p in read_portfolios(bytes_xml)[0].posicoes}["cotas"]
    assert cls_quota.valor == Decimal("1219326311262155082069958736.06873952663907942")


def test_read_401_unexpected_root_child_is_rejected() -> None:
    """A root child that is neither ``fundo`` nor ``carteira`` raises instead of vanishing."""
    bytes_xml = PATH_FUND.read_bytes().replace(
        b"</arquivoposicao_4_01>", b"<extra/></arquivoposicao_4_01>"
    )
    with pytest.raises(ValueError, match="extra"):
        read_portfolios(bytes_xml)


def test_read_401_sum_is_exact_whatever_the_caller_context() -> None:
    """Available plus pledged quantity is not rounded, even under a 6-digit caller context."""
    bytes_xml = PATH_FUND.read_bytes().replace(
        b"<qtdisponivel>30.000000000", b"<qtdisponivel>12345678901234567890123456789.123456789"
    )
    with localcontext() as cls_context:
        cls_context.prec = 6
        cls_gov = {p.bloco: p for p in read_portfolios(bytes_xml)[0].posicoes}["titpublico"]
    assert cls_gov.quantidade == Decimal("12345678901234567890123456790.123456789")


@pytest.mark.parametrize(
    ("bytes_old", "bytes_new", "fn_get"),
    [
        (b">11222333000181<", b">11.222.333/0001-81<", lambda cls_f: cls_f.cnpj),
        (b">33444555000163<", b">33.444.555/0001-63<", lambda cls_f: cls_f.cnpj_gestor),
        (b">22333444000172<", b">22.333.444/0001-72<", lambda cls_f: cls_f.cnpj_administrador),
        (b">55666777000145<", b">55.666.777/0001-45<", lambda cls_f: cls_f.posicoes[1].cnpj),
        (b">55666777000145<", b">55.666.777/0001-45<", lambda cls_f: cls_f.posicoes[1].codigo),
    ],
)
def test_read_401_masked_cnpj_is_unmasked(
    *, bytes_old: bytes, bytes_new: bytes, fn_get: Callable[[Portfolio], str | None]
) -> None:
    """Every 4.01 CNPJ field reads as bare digits.

    Parameters
    ----------
    bytes_old : bytes
        Unmasked text in the fixture.
    bytes_new : bytes
        Masked replacement.
    fn_get : Callable
        Reads the field under test from the fund.
    """
    cls_fund = read_portfolios(PATH_FUND.read_bytes().replace(bytes_old, bytes_new, 1))[0]
    assert fn_get(cls_fund) == bytes_old.decode().strip("<>")


def test_read_401_masked_cpf_holder_keeps_eleven_digits() -> None:
    """A person holding a ``carteira`` is a CPF, not zero-padded to a CNPJ."""
    bytes_xml = PATH_FUND.read_bytes().replace(b">12345678909<", b">123.456.789-09<", 1)
    assert read_portfolios(bytes_xml)[1].cnpj == "12345678909"


def test_read_401_fund_cnpj_that_lost_its_zeros_is_padded_not_read_as_cpf() -> None:
    """A fund id is always a CNPJ, so a short one is zero-padded to 14."""
    bytes_xml = PATH_FUND.read_bytes().replace(b">11222333000181<", b">2333000181<", 1)
    assert read_portfolios(bytes_xml)[0].cnpj == "00002333000181"


def test_read_401_sum_that_does_not_fit_is_refused_not_rounded() -> None:
    """A sum needing more than 80 digits raises instead of rounding silently."""
    bytes_xml = (
        PATH_FUND.read_bytes()
        .replace(b"<qtdisponivel>30.000000000", b"<qtdisponivel>1E+99")
        .replace(b"<qtgarantia>1.000000000", b"<qtgarantia>0.000000000000000000000000000001")
    )
    with pytest.raises(Inexact):
        read_portfolios(bytes_xml)
