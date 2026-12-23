"""Unit tests for a 5.0 statement with several ``BalForAcct`` (series, classes, subclasses).

Source: ANBIMA, *Manual de Preenchimento - Arquivo de Posicao 5.0*, block 4 (``BalForAcct``
is ``[1..n]``), printed pages 16 and 27-29. Every identifier below is invented.
"""

from __future__ import annotations

from dataclasses import replace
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
    portfolio = replace(read_portfolios(_two_blocks().encode())[0], cnpj="11222333000181")
    with pytest.raises(ValueError, match="cotas_adicionais"):
        write_50(portfolio)


def test_write_401_refuses_additional_quotas() -> None:
    """The 4.01 writer has no place for them, so it refuses rather than drop them."""
    portfolio = read_portfolios(_two_blocks().encode())[0]
    with pytest.raises(ValueError, match="cotas_adicionais"):
        write_401(portfolio)


def test_read_50_paginated_extra_quota_repeated_on_each_page_is_kept_once() -> None:
    """A header repeated on every page contributes its extra quota once."""
    str_xml = PATH_PAGED.read_text(encoding="utf-8").replace(STR_END, STR_END + STR_SENIOR)
    list_isins = [q.isin for q in read_portfolios(str_xml.encode())[0].cotas_adicionais]
    assert list_isins == ["BRZZZZCTF001"]


def test_read_50_paginated_extra_quota_on_a_later_page_only_is_kept() -> None:
    """An extra quota written on page 2 alone is not lost in the merge."""
    str_xml = PATH_PAGED.read_text(encoding="utf-8")
    int_cut = str_xml.rindex(STR_END) + len(STR_END)
    str_late = str_xml[:int_cut] + STR_SENIOR + str_xml[int_cut:]
    list_isins = [q.isin for q in read_portfolios(str_late.encode())[0].cotas_adicionais]
    assert list_isins == ["BRZZZZCTF001"]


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


def _paged_with(*, str_head: str = "", str_tail: str = "", str_desc: str = "") -> bytes:
    """Return the paged file with blocks added after its first and last ``BalForAcct``.

    Parameters
    ----------
    str_head : str
        Block inserted after the first ``BalForAcct``.
    str_tail : str
        Block inserted after the last one.
    str_desc : str
        Replaces the name on page 2 when given.

    Returns
    -------
    bytes
        The XML.
    """
    str_xml = PATH_PAGED.read_text(encoding="utf-8")
    int_last = str_xml.rindex(STR_END) + len(STR_END)
    str_xml = str_xml[:int_last] + str_tail + str_xml[int_last:]
    if str_desc:
        int_name = str_xml.rindex("FUNDO SINTETICO PAGINADO", 0, int_last)
        str_xml = str_xml[:int_name] + str_desc + str_xml[int_name + 24 :]
    int_first = str_xml.index(STR_END) + len(STR_END)
    return (str_xml[:int_first] + str_head + str_xml[int_first:]).encode()


def test_read_50_pages_opening_with_different_isins_are_refused() -> None:
    """Same name, different ISIN on page 2: the first blocks are other blocks."""
    str_xml = PATH_PAGED.read_text(encoding="utf-8")
    str_tag = "<doc:FinInstrmId>"
    int_cut = str_xml.rindex(str_tag, 0, str_xml.rindex(STR_END)) + len(str_tag)
    str_isin = str_xml[:int_cut] + "<doc:ISIN>BRQQQQCTF009</doc:ISIN>" + str_xml[int_cut:]
    int_first = str_isin.index(str_tag) + len(str_tag)
    str_isin = str_isin[:int_first] + "<doc:ISIN>BRQQQQCTF001</doc:ISIN>" + str_isin[int_first:]
    with pytest.raises(ValueError, match="different BalForAcct"):
        read_portfolios(str_isin.encode())


def test_read_50_page_name_variation_does_not_make_another_block() -> None:
    """A truncated ``Desc`` on page 2 keeps the same block, so the pages still merge."""
    portfolio = read_portfolios(_paged_with(str_desc="FUNDO SINTETICO PAGIN"))[0]
    assert portfolio.nome == "FUNDO SINTETICO PAGINADO"


def test_read_50_same_extra_quota_with_conflicting_values_is_refused() -> None:
    """One block carrying different quantities on two pages is not merged silently."""
    str_other = STR_SENIOR.replace("<doc:Unit>250<", "<doc:Unit>300<")
    with pytest.raises(ValueError, match="different values on two pages"):
        read_portfolios(_paged_with(str_head=STR_SENIOR, str_tail=str_other))


def test_read_50_blocks_differing_only_in_an_unstored_id_are_both_kept() -> None:
    """An identifier ``Quota`` does not store still tells two blocks apart."""
    str_id = (
        "<doc:OthrId><doc:Id>X1</doc:Id><doc:Tp><doc:Prtry>CODIGO</doc:Prtry></doc:Tp>"
        "</doc:OthrId><doc:Desc>"
    )
    str_second = STR_SENIOR.replace("<doc:Desc>", str_id)
    str_xml = _two_blocks().replace(STR_SENIOR, STR_SENIOR + str_second)
    assert len(read_portfolios(str_xml.encode())[0].cotas_adicionais) == 2
