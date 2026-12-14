"""Unit tests for 5.0 pagination, currency, price selection and the missing file type."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import re
import warnings

import pytest

from layouts_anbima import read_portfolios


PATH_DATA = Path(__file__).resolve().parent / "data"
BYTES_PAGED = (PATH_DATA / "posicao_50_paginado.xml").read_bytes()


def test_read_50_pages_of_one_fund_become_one_portfolio() -> None:
    """The two pages of one fund and date merge, with the positions in page order."""
    list_portfolios = read_portfolios(BYTES_PAGED)
    assert [[p.codigo for p in o.posicoes] for o in list_portfolios] == [["AAAA3", "BBBB3"]]


def test_read_50_merged_header_takes_the_first_filled_value() -> None:
    """The quota value is on page 1 and the net asset value on page 2; both survive."""
    portfolio = read_portfolios(BYTES_PAGED)[0]
    assert (portfolio.valor_cota, portfolio.patrimonio_liquido) == (
        Decimal("10.5"),
        Decimal("1360.00"),
    )


def test_read_50_pages_out_of_order_are_merged_by_page_number() -> None:
    """A page 2 written before page 1 still lands after it."""
    str_xml = BYTES_PAGED.decode()
    str_start = str_xml.index("    <doc:SctiesBalAcctgRpt>")
    str_split = str_xml.index("    <doc:SctiesBalAcctgRpt>", str_start + 1)
    str_end = str_xml.index("  </doc:Document>")
    str_swapped = (
        str_xml[:str_start]
        + str_xml[str_split:str_end]
        + str_xml[str_start:str_split]
        + str_xml[str_end:]
    )
    assert [p.codigo for p in read_portfolios(str_swapped.encode())[0].posicoes] == [
        "AAAA3",
        "BBBB3",
    ]


def test_read_50_missing_last_page_is_refused() -> None:
    """A fund whose last page never arrived must not look complete."""
    str_xml = BYTES_PAGED.decode().replace("<doc:LastPgInd>true", "<doc:LastPgInd>false")
    with pytest.raises(ValueError, match="LastPgInd"):
        read_portfolios(str_xml.encode())


def test_read_50_missing_middle_page_is_refused() -> None:
    """Pages 1 and 3 without page 2 are refused."""
    str_xml = BYTES_PAGED.decode().replace("<doc:PgNb>2<", "<doc:PgNb>3<")
    with pytest.raises(ValueError, match="PgNb"):
        read_portfolios(str_xml.encode())


def test_read_50_non_brl_currency_is_kept_in_campos() -> None:
    """A USD price and holding value carry their ``Ccy``, a BRL one too."""
    position = read_portfolios(BYTES_PAGED)[0].posicoes[0]
    assert (
        position.campos["PricDtls[MRKT]/Val/Amt@Ccy"],
        position.campos["AcctBaseCcyAmts/HldgVal/Amt@Ccy"],
    ) == ("USD", "USD")


def test_read_50_position_price_is_chosen_by_type_code() -> None:
    """The ``MRKT`` price wins over an earlier ``OTHR`` entry."""
    assert read_portfolios(BYTES_PAGED)[0].posicoes[0].preco_unitario == Decimal("5.25")


def test_read_50_position_without_market_price_has_none() -> None:
    """With no ``MRKT`` entry the price is unknown, not the first entry's."""
    str_xml = BYTES_PAGED.decode().replace("<doc:Cd>MRKT", "<doc:Cd>OTHR")
    assert read_portfolios(str_xml.encode())[0].posicoes[0].preco_unitario is None


def test_read_50_missing_file_type_is_none() -> None:
    """No ``TIPOARQUIVO`` leaves ``tipo_carteira`` as ``None`` instead of ``fundo``."""
    assert read_portfolios(BYTES_PAGED)[0].tipo_carteira is None


def _with_file_type(str_value: str) -> str:
    """Return the paged fixture with a ``TIPOARQUIVO`` id on its header."""
    str_id = (
        f"<doc:OthrId><doc:Id>{str_value}</doc:Id><doc:Tp><doc:Prtry>TIPOARQUIVO</doc:Prtry>"
        "</doc:Tp></doc:OthrId>"
    )
    return BYTES_PAGED.decode().replace("<doc:Desc>", str_id + "<doc:Desc>")


def test_read_50_carteira_file_type_is_mapped() -> None:
    """``POSICAOCARTEIRA`` is a ``carteira``."""
    str_xml = _with_file_type("POSICAOCARTEIRA")
    assert read_portfolios(str_xml.encode())[0].tipo_carteira == "carteira"


def test_read_50_fundo_file_type_is_mapped() -> None:
    """``POSICAOFUNDO`` is a ``fundo``, as in 4.01."""
    str_xml = _with_file_type("POSICAOFUNDO")
    assert read_portfolios(str_xml.encode())[0].tipo_carteira == "fundo"


def test_read_50_unknown_file_type_is_kept_as_written() -> None:
    """An unknown ``TIPOARQUIVO`` is kept, not turned into ``fundo``."""
    str_xml = _with_file_type("OUTRO")
    assert read_portfolios(str_xml.encode())[0].tipo_carteira == "OUTRO"


def _strip(str_xml: str, *, str_pattern: str) -> str:  # complexity-ok: fixture guard
    """Remove a pattern from the XML, failing when it was not there to remove."""
    str_out, int_removed = re.subn(str_pattern, "", str_xml)
    if not int_removed:
        pytest.fail(f"fixture has nothing matching {str_pattern}")
    return str_out


def test_read_50_single_statement_without_pagination_is_one_page() -> None:
    """A file with no ``Pgntn`` at all reads as one complete page."""
    str_xml = (PATH_DATA / "posicao_50_fundo.xml").read_text(encoding="utf-8")
    str_xml = _strip(str_xml, str_pattern=r"<doc:Pgntn>.*?</doc:Pgntn>")
    assert len(read_portfolios(str_xml.encode())[0].posicoes) == 2


def test_read_50_single_page_without_last_flag_is_accepted() -> None:
    """One page whose ``LastPgInd`` is absent is still complete."""
    str_xml = (PATH_DATA / "posicao_50_fundo.xml").read_text(encoding="utf-8")
    str_xml = _strip(str_xml, str_pattern="<doc:LastPgInd>true</doc:LastPgInd>")
    assert len(read_portfolios(str_xml.encode())[0].posicoes) == 2


def test_read_50_lone_page_flagged_not_last_is_refused() -> None:
    """A fund whose only page says more follow is truncated, not complete."""
    str_xml = (PATH_DATA / "posicao_50_fundo.xml").read_text(encoding="utf-8")
    str_xml = str_xml.replace("<doc:LastPgInd>true", "<doc:LastPgInd>false")
    with pytest.raises(ValueError, match="LastPgInd"):
        read_portfolios(str_xml.encode())


def test_read_50_two_complete_single_pages_of_one_cnpj_stay_apart() -> None:
    """Two 1-of-1 statements with the same CNPJ and date are two portfolios, not a page clash."""
    str_xml = (PATH_DATA / "posicao_50_fundo.xml").read_text(encoding="utf-8")
    str_report = str_xml[
        str_xml.index("<doc:SctiesBalAcctgRpt>") : str_xml.index("</doc:SctiesBalAcctgRpt>")
        + len("</doc:SctiesBalAcctgRpt>")
    ]
    str_twice = str_xml.replace(str_report, str_report + str_report)
    assert len(read_portfolios(str_twice.encode())) == 2


def test_read_50_file_type_on_a_later_page_is_used() -> None:
    """``TIPOARQUIVO`` only on page 2 still types the merged portfolio."""
    str_id = (
        "<doc:OthrId><doc:Id>POSICAOFUNDO</doc:Id><doc:Tp><doc:Prtry>TIPOARQUIVO</doc:Prtry>"
        "</doc:Tp></doc:OthrId>"
    )
    str_xml = BYTES_PAGED.decode().replace("<doc:Desc>", str_id + "<doc:Desc>", 2)
    str_xml = str_xml.replace(str_id, "", 1)
    assert read_portfolios(str_xml.encode())[0].tipo_carteira == "fundo"


def test_read_50_not_last_flag_without_page_number_is_refused() -> None:
    """``LastPgInd`` false with no ``PgNb`` is a truncated fund, not a complete one."""
    str_xml = (PATH_DATA / "posicao_50_fundo.xml").read_text(encoding="utf-8")
    str_xml = _strip(str_xml, str_pattern="<doc:PgNb>1</doc:PgNb>")
    str_xml = str_xml.replace("<doc:LastPgInd>true", "<doc:LastPgInd>false")
    with pytest.raises(ValueError, match="LastPgInd"):
        read_portfolios(str_xml.encode())


def _with_attrbts(str_inner: str) -> bytes:
    """Return the paged fixture with ``FinInstrmAttrbts`` on its first position."""
    str_block = f"<doc:FinInstrmAttrbts>{str_inner}</doc:FinInstrmAttrbts>"
    return (
        BYTES_PAGED.decode()
        .replace("</doc:BalForSubAcct>", str_block + "</doc:BalForSubAcct>", 1)
        .encode()
    )


def test_read_50_bad_expiry_date_error_names_xpry_dt() -> None:
    """A malformed ``XpryDt`` is reported as ``XpryDt``, not as ``MtrtyDt``."""
    with pytest.raises(ValueError, match="XpryDt"):
        read_portfolios(_with_attrbts("<doc:XpryDt>not-a-date</doc:XpryDt>"))


def test_read_50_bad_maturity_date_error_names_mtrty_dt() -> None:
    """A malformed ``MtrtyDt`` is still reported as ``MtrtyDt``."""
    with pytest.raises(ValueError, match="MtrtyDt"):
        read_portfolios(_with_attrbts("<doc:MtrtyDt>not-a-date</doc:MtrtyDt>"))


def _without_level_1() -> bytes:
    """Return the paged fixture whose first position names no ``TABELA NIVEL 1``."""
    return (
        BYTES_PAGED.decode()
        .replace("<doc:Prtry>TABELA NIVEL 1</doc:Prtry>", "<doc:Prtry>OUTRA TABELA</doc:Prtry>", 1)
        .encode()
    )


def test_read_50_missing_level_1_table_warns() -> None:
    """A position with no ``TABELA NIVEL 1`` warns that ``OTHR`` was inferred."""
    with pytest.warns(UserWarning, match="TABELA NIVEL 1"):
        read_portfolios(_without_level_1())


def test_read_50_missing_level_1_table_is_other() -> None:
    """The inferred type is the ANBIMA catch-all ``OTHR``."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        list_portfolios = read_portfolios(_without_level_1())
    assert list_portfolios[0].posicoes[0].tipo == "OTHR"


def test_read_50_present_level_1_table_does_not_warn() -> None:
    """A position that states its level-1 code raises no warning."""
    with warnings.catch_warnings(record=True) as list_caught:
        warnings.simplefilter("always")
        read_portfolios(BYTES_PAGED)
    assert [str(w.message) for w in list_caught] == []


def _with_quantity(str_inner: str) -> bytes:
    """Return the paged fixture with the first position's quantity replaced."""
    return re.sub(
        r"<doc:Qty><doc:Qty><doc:Qty>.*?</doc:Qty></doc:Qty></doc:Qty>",
        f"<doc:Qty><doc:Qty><doc:Qty>{str_inner}</doc:Qty></doc:Qty></doc:Qty>",
        BYTES_PAGED.decode(),
        count=1,
    ).encode()


def test_read_50_face_amount_goes_to_valor_nominal() -> None:
    """``FaceAmt`` is the nominal value, kept apart from the unit count."""
    position = read_portfolios(_with_quantity("<doc:FaceAmt>1000.50</doc:FaceAmt>"))[0].posicoes[0]
    assert position.valor_nominal == Decimal("1000.50")


def test_read_50_face_amount_is_not_a_quantity() -> None:
    """With only a ``FaceAmt``, ``quantidade`` stays unknown instead of the nominal."""
    position = read_portfolios(_with_quantity("<doc:FaceAmt>1000.50</doc:FaceAmt>"))[0].posicoes[0]
    assert position.quantidade is None


def test_read_50_units_stay_the_quantity() -> None:
    """A ``Unit`` count is the quantity and leaves ``valor_nominal`` empty."""
    position = read_portfolios(_with_quantity("<doc:Unit>7</doc:Unit>"))[0].posicoes[0]
    assert (position.quantidade, position.valor_nominal) == (Decimal("7"), None)


def test_read_50_utc_offset_keeps_the_written_calendar_date() -> None:
    """``DtTm`` 23:30 at -03:00 is the 3rd as written, not the 4th in UTC."""
    str_xml = BYTES_PAGED.decode().replace(
        "<doc:Dt>2026-12-03</doc:Dt>", "<doc:DtTm>2026-12-03T23:30:00-03:00</doc:DtTm>", 1
    )
    assert read_portfolios(str_xml.encode())[0].data_posicao.isoformat() == "2026-12-03"


def test_read_50_unknown_report_child_is_refused() -> None:
    """A statement element the reader does not know raises, as 4.01 does."""
    str_xml = BYTES_PAGED.decode().replace(
        "</doc:SctiesBalAcctgRpt>", "<doc:Mystery>x</doc:Mystery></doc:SctiesBalAcctgRpt>", 1
    )
    with pytest.raises(ValueError, match="unknown 5.0 element.*<Mystery>"):
        read_portfolios(str_xml.encode())


def test_read_50_unknown_sub_account_child_is_refused() -> None:
    """A sibling of ``BalForSubAcct`` that would be dropped raises."""
    str_xml = BYTES_PAGED.decode().replace(
        "</doc:SubAcctDtls>", "<doc:Mystery>x</doc:Mystery></doc:SubAcctDtls>", 1
    )
    with pytest.raises(ValueError, match="unknown 5.0 element.*<Mystery>"):
        read_portfolios(str_xml.encode())


def test_read_50_second_header_balance_is_refused() -> None:
    """A second ``BalForAcct`` would be dropped silently, so it raises."""
    str_xml = BYTES_PAGED.decode()
    str_start = str_xml.index("<doc:BalForAcct>")
    str_end = str_xml.index("</doc:BalForAcct>") + len("</doc:BalForAcct>")
    str_block = str_xml[str_start:str_end]
    with pytest.raises(ValueError, match="BalForAcct"):
        read_portfolios(str_xml.replace(str_block, str_block + str_block, 1).encode())


def test_read_50_and_401_give_the_same_cnpj_for_the_same_fund() -> None:
    """A masked 5.0 CNPJ and the bare 4.01 one are the same string."""
    str_50 = (PATH_DATA / "posicao_50_fundo.xml").read_text(encoding="utf-8")
    str_masked = str_50.replace(
        "<doc:Id>11222333000181</doc:Id><doc:Tp><doc:Prtry>CNPJ",
        "<doc:Id>11.222.333/0001-81</doc:Id><doc:Tp><doc:Prtry>CNPJ",
    )
    cnpj_401 = read_portfolios((PATH_DATA / "posicao_401_fundo.xml").read_bytes())[0].cnpj
    assert read_portfolios(str_masked.encode())[0].cnpj == cnpj_401


def test_read_50_all_unknown_elements_are_named() -> None:
    """Every unknown element is in the message, not only the first."""
    str_xml = BYTES_PAGED.decode().replace(
        "</doc:SctiesBalAcctgRpt>",
        "<doc:Alpha>x</doc:Alpha><doc:Beta>y</doc:Beta></doc:SctiesBalAcctgRpt>",
        1,
    )
    with pytest.raises(ValueError, match="<Alpha>, <Beta>"):
        read_portfolios(str_xml.encode())


def test_read_50_level_1_warning_names_the_position() -> None:
    """The warning carries the ISIN or id, so each position is told apart."""
    with pytest.warns(UserWarning, match=r"position \S+ has no TABELA NIVEL 1"):
        read_portfolios(_without_level_1())


def test_read_50_intermediary_info_is_an_allowed_child() -> None:
    """``IntrmyInf`` is in ``semt.003.001.04``, so it is not refused as unknown."""
    str_xml = BYTES_PAGED.decode().replace(
        "</doc:SctiesBalAcctgRpt>", "<doc:IntrmyInf/></doc:SctiesBalAcctgRpt>", 1
    )
    assert len(read_portfolios(str_xml.encode())) == 1


@pytest.mark.parametrize(
    ("str_closing", "str_child"),
    [
        ("</doc:SctiesBalAcctgRpt>", "<doc:AltrnRptgCcyTtlAmts/>"),
        ("</doc:SctiesBalAcctgRpt>", "<doc:AcctOwnr/><doc:AcctSvcr/><doc:SfkpgAcct/>"),
        ("</doc:SubAcctDtls>", "<doc:AcctOwnr/>"),
    ],
)
def test_read_50_schema_listed_children_are_allowed(*, str_closing: str, str_child: str) -> None:
    """Children ``semt.003.001.04`` lists (report and sub-account level) are not refused."""
    str_xml = BYTES_PAGED.decode().replace(str_closing, f"{str_child}{str_closing}", 1)
    assert len(read_portfolios(str_xml.encode())) == 1


def test_read_50_unknown_element_wins_over_missing_date() -> None:
    """The structure check runs first, so an unknown element is named even without a date."""
    str_xml = BYTES_PAGED.decode().replace(
        "</doc:SctiesBalAcctgRpt>", "<doc:Mystery>x</doc:Mystery></doc:SctiesBalAcctgRpt>", 1
    )
    str_xml = re.sub(r"<doc:StmtDtTm>.*?</doc:StmtDtTm>", "", str_xml, count=1, flags=re.DOTALL)
    with pytest.raises(ValueError, match="<Mystery>"):
        read_portfolios(str_xml.encode())


@pytest.mark.parametrize("str_closing", ["</doc:SctiesBalAcctgRpt>", "</doc:SubAcctDtls>"])
def test_read_50_supplementary_data_is_refused(str_closing: str) -> None:
    """``semt.003.001.04`` lists ``SplmtryData`` only on a position, so these levels refuse it."""
    str_xml = BYTES_PAGED.decode().replace(str_closing, f"<doc:SplmtryData/>{str_closing}", 1)
    with pytest.raises(ValueError, match="<SplmtryData>"):
        read_portfolios(str_xml.encode())
