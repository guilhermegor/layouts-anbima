"""Unit tests for a 5.0 statement with several ``BalForAcct`` (series, classes, subclasses).

Source: ANBIMA, *Manual de Preenchimento - Arquivo de Posicao 5.0*, block 4 (``BalForAcct``
is ``[1..n]``), printed pages 16 and 27-29. Every identifier below is invented.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from layouts_anbima import Quota, read_portfolios, write_50, write_401


PATH_50 = Path(__file__).resolve().parent / "data" / "posicao_50_fundo.xml"
PATH_PAGED = Path(__file__).resolve().parent / "data" / "posicao_50_paginado.xml"
STR_END = "</doc:BalForAcct>"
STR_SENIOR = (
    "<doc:BalForAcct><doc:FinInstrmId><doc:ISIN>BRZZZZCTF001</doc:ISIN>"
    "<doc:OthrId><doc:Id>99888777000166</doc:Id><doc:Tp><doc:Prtry>CNPJ</doc:Prtry></doc:Tp>"
    "</doc:OthrId><doc:Desc>FUNDO SINTETICO SENIOR</doc:Desc></doc:FinInstrmId>"
    "<doc:AggtBal><doc:ShrtLngInd>LONG</doc:ShrtLngInd><doc:Qty><doc:Qty><doc:Qty>"
    "<doc:Unit>250</doc:Unit></doc:Qty></doc:Qty></doc:Qty></doc:AggtBal>"
    "<doc:PricDtls><doc:Tp><doc:Cd>NAVL</doc:Cd></doc:Tp><doc:Val>"
    '<doc:Amt Ccy="BRL">99.5</doc:Amt></doc:Val></doc:PricDtls></doc:BalForAcct>'
)


def _two_blocks() -> str:
    """Return the synthetic fund file with a second ``BalForAcct`` after the first.

    Returns
    -------
    str
        The XML text.
    """
    str_xml = PATH_50.read_text(encoding="utf-8")
    int_cut = str_xml.index(STR_END) + len(STR_END)
    return str_xml[:int_cut] + STR_SENIOR + str_xml[int_cut:]


def test_read_50_two_balforacct_keep_the_first_as_header() -> None:
    """The first block fills the header exactly as in a one-block file."""
    portfolio = read_portfolios(_two_blocks().encode())[0]
    assert (portfolio.cnpj, portfolio.nome, portfolio.valor_cota) == (
        "11222333000181",
        "FUNDO SINTETICO PREV FIM",
        Decimal("1234.56789"),
    )


def test_read_50_two_balforacct_second_becomes_a_quota() -> None:
    """The second block is read, whole, into ``cotas_adicionais``."""
    portfolio = read_portfolios(_two_blocks().encode())[0]
    assert portfolio.cotas_adicionais == (
        Quota(
            isin="BRZZZZCTF001",
            cnpj="99888777000166",
            nome="FUNDO SINTETICO SENIOR",
            valor_cota=Decimal("99.5"),
            quantidade=Decimal("250"),
        ),
    )


def test_read_50_two_balforacct_positions_are_read_once() -> None:
    """The assets belong to the statement, not to each block."""
    portfolio = read_portfolios(_two_blocks().encode())[0]
    assert portfolio.posicoes == read_portfolios(PATH_50)[0].posicoes


def test_read_50_one_balforacct_has_no_additional_quota() -> None:
    """A one-block statement reads as before: no extra quota."""
    assert read_portfolios(PATH_50)[0].cotas_adicionais == ()


def test_read_50_three_balforacct_keep_file_order() -> None:
    """Every extra block is kept, in file order."""
    str_xml = _two_blocks()
    str_third = STR_SENIOR.replace("BRZZZZCTF001", "BRZZZZCTF002").replace("SENIOR", "JUNIOR")
    int_cut = str_xml.index(STR_SENIOR) + len(STR_SENIOR)
    portfolio = read_portfolios((str_xml[:int_cut] + str_third + str_xml[int_cut:]).encode())[0]
    assert [cls_quota.isin for cls_quota in portfolio.cotas_adicionais] == [
        "BRZZZZCTF001",
        "BRZZZZCTF002",
    ]


def test_read_50_identical_balforacct_are_refused() -> None:
    """Two blocks with the same ISIN, ids and name cannot be told apart."""
    str_xml = _two_blocks().replace(STR_SENIOR, STR_SENIOR + STR_SENIOR)
    with pytest.raises(ValueError, match="cannot be told apart"):
        read_portfolios(str_xml.encode())


def test_read_50_unknown_element_is_still_refused_with_two_blocks() -> None:
    """The unknown-element refusal is unchanged by several blocks."""
    str_xml = _two_blocks().replace("<doc:SfkpgAcct>", "<doc:Zzz/><doc:SfkpgAcct>", 1)
    with pytest.raises(ValueError, match="unknown 5.0 element"):
        read_portfolios(str_xml.encode())


def test_write_50_refuses_additional_quotas() -> None:
    """The writer writes one block, so it refuses rather than drop the others."""
    portfolio = read_portfolios(_two_blocks().encode())[0]
    with pytest.raises(ValueError, match="cotas_adicionais"):
        write_50(portfolio)


def test_write_401_refuses_additional_quotas() -> None:
    """The 4.01 writer has no place for them, so it refuses rather than drop them."""
    portfolio = read_portfolios(_two_blocks().encode())[0]
    with pytest.raises(ValueError, match="cotas_adicionais"):
        write_401(portfolio)


def test_read_50_identical_balforacct_with_ids_in_another_order_are_refused() -> None:
    """Reordering the ``OthrId`` entries of a repeated block does not make it distinct."""
    str_a = "<doc:OthrId><doc:Id>1</doc:Id><doc:Tp><doc:Prtry>A</doc:Prtry></doc:Tp></doc:OthrId>"
    str_b = "<doc:OthrId><doc:Id>2</doc:Id><doc:Tp><doc:Prtry>B</doc:Prtry></doc:Tp></doc:OthrId>"
    str_first = STR_SENIOR.replace("<doc:Desc>", str_a + str_b + "<doc:Desc>")
    str_second = STR_SENIOR.replace("<doc:Desc>", str_b + str_a + "<doc:Desc>")
    str_xml = _two_blocks().replace(STR_SENIOR, str_first + str_second)
    with pytest.raises(ValueError, match="cannot be told apart"):
        read_portfolios(str_xml.encode())


def test_read_50_extra_quota_without_optional_fields_reads_as_none() -> None:
    """A bare extra block keeps every field ``None`` rather than failing."""
    str_bare = (
        "<doc:BalForAcct><doc:FinInstrmId><doc:Desc>SO NOME</doc:Desc></doc:FinInstrmId>"
        "</doc:BalForAcct>"
    )
    str_xml = _two_blocks().replace(STR_SENIOR, str_bare)
    assert read_portfolios(str_xml.encode())[0].cotas_adicionais == (Quota(nome="SO NOME"),)


def test_read_50_extra_quota_cnpj_falls_back_to_the_class_cnpj() -> None:
    """``CNPJCLASSE`` gives the quota's CNPJ when the block has no ``CNPJ``."""
    str_class = STR_SENIOR.replace("<doc:Prtry>CNPJ<", "<doc:Prtry>CNPJCLASSE<")
    str_xml = _two_blocks().replace(STR_SENIOR, str_class)
    assert read_portfolios(str_xml.encode())[0].cotas_adicionais[0].cnpj == "99888777000166"


def test_read_50_paginated_multi_balforacct_is_refused() -> None:
    """A paged statement with several blocks on a page is refused until #81."""
    str_xml = PATH_PAGED.read_text(encoding="utf-8").replace(STR_END, STR_END + STR_SENIOR, 1)
    with pytest.raises(ValueError, match="not supported yet"):
        read_portfolios(str_xml.encode())


def test_read_50_paginated_single_balforacct_still_merges() -> None:
    """A paged statement with one block per page merges as before."""
    assert len(read_portfolios(PATH_PAGED)) == 1


def test_read_50_same_isin_and_ids_with_another_name_are_refused() -> None:
    """The same ISIN and ids under another name is the same block, not a new one."""
    str_renamed = STR_SENIOR.replace("FUNDO SINTETICO SENIOR", "OUTRO NOME")
    str_xml = _two_blocks().replace(STR_SENIOR, STR_SENIOR + str_renamed)
    with pytest.raises(ValueError, match="cannot be told apart"):
        read_portfolios(str_xml.encode())


def _paged_with_isins(*, str_page_1: str, str_page_2: str) -> bytes:
    """Return the paged file with an ISIN (when given) on each page's ``BalForAcct``.

    Parameters
    ----------
    str_page_1 : str
        ISIN of page 1, or empty for none.
    str_page_2 : str
        ISIN of page 2, or empty for none.

    Returns
    -------
    bytes
        The XML.
    """
    str_xml = PATH_PAGED.read_text(encoding="utf-8")
    str_tag = "<doc:FinInstrmId>"
    int_second = str_xml.rindex(str_tag, 0, str_xml.rindex(STR_END)) + len(str_tag)
    str_xml = (
        str_xml[:int_second]
        + f"<doc:ISIN>{str_page_2}</doc:ISIN>" * bool(str_page_2)
        + str_xml[int_second:]
    )
    int_first = str_xml.index(str_tag) + len(str_tag)
    str_xml = (
        str_xml[:int_first]
        + f"<doc:ISIN>{str_page_1}</doc:ISIN>" * bool(str_page_1)
        + str_xml[int_first:]
    )
    return str_xml.encode()


def test_read_50_pages_with_different_first_isins_are_refused() -> None:
    """Pages whose first BalForAcct carry different ISINs would lose a block."""
    with pytest.raises(ValueError, match="different ISINs"):
        read_portfolios(_paged_with_isins(str_page_1="BRQQQQCTF001", str_page_2="BRQQQQCTF009"))


def test_read_50_pages_with_an_isin_on_one_page_only_still_merge() -> None:
    """A page without the ISIN is accepted, as on main."""
    assert len(read_portfolios(_paged_with_isins(str_page_1="BRQQQQCTF001", str_page_2=""))) == 1
