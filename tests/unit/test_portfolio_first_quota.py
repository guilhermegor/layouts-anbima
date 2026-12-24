"""Unit tests for the ISIN and quota count of the header quota: ``Portfolio.isin``, ``quantidade``.

Sources: ANBIMA, *Manual de Preenchimento - Arquivo de Posicao 5.0*, ``AggtBal`` "Quantidade
Total de Cotas" (printed page 21) and block 4 ``BalForAcct``; *Manual de Preenchimento - Arquivo
de Posicao 4.01*, "Secao Header (Fundo)" (``isin``, ``quantidade``). Every identifier below is
invented.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from layouts_anbima import Portfolio, Quota, read_portfolios, write_50, write_401


PATH_DATA = Path(__file__).resolve().parent / "data"
PATH_50 = PATH_DATA / "posicao_50_fundo.xml"
PATH_PAGED = PATH_DATA / "posicao_50_paginado.xml"
PATH_401 = PATH_DATA / "posicao_401_fundo.xml"
STR_END = "</doc:BalForAcct>"
STR_PAGED_DESC = "<doc:Desc>FUNDO SINTETICO PAGINADO</doc:Desc>"
STR_SENIOR = (
    "<doc:BalForAcct><doc:FinInstrmId><doc:ISIN>BRZZZZCTF001</doc:ISIN>"
    "<doc:OthrId><doc:Id>99888777000166</doc:Id><doc:Tp><doc:Prtry>CNPJ</doc:Prtry></doc:Tp>"
    "</doc:OthrId><doc:Desc>FUNDO SINTETICO SENIOR</doc:Desc></doc:FinInstrmId>"
    "<doc:AggtBal><doc:ShrtLngInd>LONG</doc:ShrtLngInd><doc:Qty><doc:Qty><doc:Qty>"
    "<doc:Unit>250</doc:Unit></doc:Qty></doc:Qty></doc:Qty></doc:AggtBal>"
    "<doc:PricDtls><doc:Tp><doc:Cd>NAVL</doc:Cd></doc:Tp><doc:Val>"
    '<doc:Amt Ccy="BRL">99.5</doc:Amt></doc:Val></doc:PricDtls></doc:BalForAcct>'
)
STR_PAGE_QUANTITY = (
    "<doc:AggtBal><doc:ShrtLngInd>LONG</doc:ShrtLngInd><doc:Qty><doc:Qty><doc:Qty>"
    "<doc:Unit>77</doc:Unit></doc:Qty></doc:Qty></doc:Qty></doc:AggtBal>"
)
_PORTFOLIO = Portfolio(
    versao="5.0",
    tipo_carteira="fundo",
    cnpj="11222333000181",
    nome="FUNDO SINTETICO",
    data_posicao=date(2026, 12, 3),
    patrimonio_liquido=Decimal(100),
    valor_cota=Decimal(2),
    isin="BRXXXXCTF000",
    quantidade=Decimal(50),
)


def _two_blocks() -> bytes:
    """Return the synthetic fund file with a second ``BalForAcct`` after the first.

    Returns
    -------
    bytes
        The XML.
    """
    str_xml = PATH_50.read_text(encoding="utf-8")
    int_cut = str_xml.index(STR_END) + len(STR_END)
    return (str_xml[:int_cut] + STR_SENIOR + str_xml[int_cut:]).encode()


def _paged_with_count_on_page_two(*, bool_isin_on_page_one: bool) -> bytes:
    """Return the paginated file with the count on page 2 and the ISIN on page 2 or both pages.

    Parameters
    ----------
    bool_isin_on_page_one : bool
        Whether page 1 also carries the ISIN; page 2 always does.

    Returns
    -------
    bytes
        The XML.
    """
    str_isin = "<doc:ISIN>BRYYYYCTF002</doc:ISIN>"
    str_xml = PATH_PAGED.read_text(encoding="utf-8")
    str_head, str_desc, str_tail = str_xml.rpartition(STR_PAGED_DESC)
    str_head = str_head.replace(STR_PAGED_DESC, str_isin * bool_isin_on_page_one + STR_PAGED_DESC)
    str_after = str_tail.replace("</doc:FinInstrmId>", "</doc:FinInstrmId>" + STR_PAGE_QUANTITY, 1)
    return (str_head + str_isin + str_desc + str_after).encode()


def _first_quota(cls_portfolio: Portfolio) -> tuple[str | None, Decimal | None]:
    """Return the header quota of a portfolio.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio.

    Returns
    -------
    tuple of (str or None, decimal.Decimal or None)
        ``isin`` and ``quantidade``.
    """
    return cls_portfolio.isin, cls_portfolio.quantidade


def test_read_50_first_balforacct_gives_isin_and_quota_count() -> None:
    """The ISIN and ``AggtBal/Qty`` of the first block are on the portfolio."""
    assert _first_quota(read_portfolios(PATH_50)[0]) == ("BRXXXXCTF000", Decimal("1000"))


def test_read_50_two_balforacct_keep_each_block_its_own_isin_and_count() -> None:
    """The header keeps the first block's quota; the extra block keeps its own."""
    cls_portfolio = read_portfolios(_two_blocks())[0]
    assert (_first_quota(cls_portfolio), cls_portfolio.cotas_adicionais) == (
        ("BRXXXXCTF000", Decimal("1000")),
        (
            Quota(
                isin="BRZZZZCTF001",
                cnpj="99888777000166",
                nome="FUNDO SINTETICO SENIOR",
                valor_cota=Decimal("99.5"),
                quantidade=Decimal("250"),
            ),
        ),
    )


def test_read_50_block_without_isin_or_count_reads_as_none() -> None:
    """A first block with neither leaves both fields ``None``."""
    assert _first_quota(read_portfolios(PATH_PAGED)[0]) == (None, None)


@pytest.mark.parametrize("bool_isin_on_page_one", [False, True])
def test_read_50_paginated_isin_and_count_missing_on_page_one_come_from_page_two(
    *, bool_isin_on_page_one: bool
) -> None:
    """The merge of pages fills the header quota from the first page that has it.

    Parameters
    ----------
    bool_isin_on_page_one : bool
        Whether page 1 also carries the ISIN.
    """
    cls_portfolio = read_portfolios(
        _paged_with_count_on_page_two(bool_isin_on_page_one=bool_isin_on_page_one)
    )[0]
    assert _first_quota(cls_portfolio) == ("BRYYYYCTF002", Decimal("77"))


def test_read_401_fund_header_gives_isin_and_quota_count() -> None:
    """The fund header ``isin`` and ``quantidade`` are on the portfolio."""
    assert _first_quota(read_portfolios(PATH_401)[0]) == (
        "BRXXXXCTF000",
        Decimal("1000000.000000000"),
    )


def test_read_401_managed_portfolio_has_no_isin_or_count() -> None:
    """The ``carteira`` header has neither."""
    assert _first_quota(read_portfolios(PATH_401)[1]) == (None, None)


def test_write_50_writes_the_isin_and_the_quota_count() -> None:
    """``isin`` is ``FinInstrmId/ISIN`` and ``quantidade`` is ``AggtBal/Qty``."""
    str_xml = write_50(replace(_PORTFOLIO, quantidade=Decimal("49.5"))).decode()
    assert (
        "<doc:ISIN>BRXXXXCTF000</doc:ISIN>" in str_xml,
        "<doc:Unit>49.5</doc:Unit>" in str_xml,
    ) == (True, True)


def test_write_50_round_trips_the_isin_and_the_quota_count() -> None:
    """The header quota survives a write and a read."""
    cls_read = read_portfolios(write_50(_PORTFOLIO))[0]
    assert replace(cls_read, posicoes=()) == _PORTFOLIO


def test_write_50_keeps_a_count_that_differs_from_the_net_asset_value_over_the_quota() -> None:
    """A fund with several series has a count unrelated to the net asset value over one quota."""
    cls_portfolio = replace(_PORTFOLIO, quantidade=Decimal("123.45"))
    assert read_portfolios(write_50(cls_portfolio))[0].quantidade == Decimal("123.45")


def test_write_50_without_count_writes_the_net_asset_value_over_the_quota_value() -> None:
    """With no ``quantidade`` the header count is the derived one, as before."""
    cls_portfolio = replace(_PORTFOLIO, quantidade=None)
    assert read_portfolios(write_50(cls_portfolio))[0].quantidade == Decimal("50")


def test_write_50_writes_the_isin_before_the_other_ids() -> None:
    """``ISIN`` precedes ``OthrId`` in ``FinInstrmId``, the order the ISO 20022 schema requires."""
    str_xml = write_50(replace(_PORTFOLIO, cnpj_classe="77888999000112")).decode()
    assert str_xml.index("<doc:ISIN>") < str_xml.index("<doc:OthrId>")


def test_write_50_without_isin_writes_no_isin() -> None:
    """A portfolio with no ``isin`` has no ``ISIN`` element."""
    assert "<doc:ISIN>" not in write_50(replace(_PORTFOLIO, isin=None)).decode()


def test_write_401_writes_the_isin_and_the_quota_count() -> None:
    """``isin`` and ``quantidade`` are header tags of a 4.01 fund."""
    cls_portfolio = replace(_PORTFOLIO, versao="4.01")
    str_xml = write_401(cls_portfolio).decode()
    assert (
        "<isin>BRXXXXCTF000</isin>" in str_xml,
        "<quantidade>50</quantidade>" in str_xml,
    ) == (True, True)


def test_write_401_round_trips_the_isin_and_the_quota_count() -> None:
    """The 4.01 header quota survives a write and a read."""
    cls_portfolio = replace(_PORTFOLIO, versao="4.01")
    cls_read = read_portfolios(write_401(cls_portfolio))[0]
    assert _first_quota(cls_read) == ("BRXXXXCTF000", Decimal("50"))


def test_write_401_managed_portfolio_writes_no_isin_or_count() -> None:
    """Only a fund header carries them."""
    cls_portfolio = replace(_PORTFOLIO, versao="4.01", tipo_carteira="carteira")
    str_xml = write_401(cls_portfolio).decode()
    assert ("<isin>" in str_xml, "<quantidade>" in str_xml) == (False, False)
