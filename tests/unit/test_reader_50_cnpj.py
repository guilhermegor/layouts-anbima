"""Unit tests for the CNPJs a 5.0 statement header carries: fund, class, shell fund, administrator.

Sources: ANBIMA, *Manual de Preenchimento - Arquivo de Posicao 5.0*, block 2 ``AcctOwnr`` (the
administrator, printed pages 14-15) and block 4 "Identificadores do Fundo e Carteira
Administrada" (printed pages 27-28: ``CNPJ``, ``CNPJTITULAR``, ``CNPJCASCA``, ``CNPJCLASSE``).
Every identifier below is invented.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from layouts_anbima import Portfolio, read_portfolios, write_50


PATH_50 = Path(__file__).resolve().parent / "data" / "posicao_50_fundo.xml"
PATH_PAGED = Path(__file__).resolve().parent / "data" / "posicao_50_paginado.xml"
STR_FUND_ID = (
    "<doc:OthrId><doc:Id>11222333000181</doc:Id><doc:Tp><doc:Prtry>CNPJ</doc:Prtry></doc:Tp>"
    "</doc:OthrId>"
)
STR_OWNER = (
    "<doc:AcctOwnr><doc:PrtryId><doc:Id>55666777000145</doc:Id><doc:Issr>Receita Federal do "
    "Brasil</doc:Issr><doc:SchmeNm>CNPJ</doc:SchmeNm></doc:PrtryId></doc:AcctOwnr>"
)
STR_ADMINISTRATOR = "55666777000145"
STR_CLASS = "77888999000112"
STR_SHELL = "88999000000173"


def _other_id(str_type: str, *, str_id: str) -> str:
    """Return one ``OthrId`` element.

    Parameters
    ----------
    str_type : str
        Its ``Tp/Prtry``.
    str_id : str
        Its ``Id``.

    Returns
    -------
    str
        The XML text.
    """
    return (
        f"<doc:OthrId><doc:Id>{str_id}</doc:Id><doc:Tp><doc:Prtry>{str_type}</doc:Prtry></doc:Tp>"
        "</doc:OthrId>"
    )


def _read_with(*, str_ids: str, str_owner: str = STR_OWNER) -> Portfolio:
    """Read the synthetic fund with its header identifiers replaced.

    Parameters
    ----------
    str_ids : str
        The ``OthrId`` elements of the header, in place of the fund's ``CNPJ``.
    str_owner : str
        The statement's ``AcctOwnr`` element, in place of the synthetic one; empty for none.

    Returns
    -------
    Portfolio
        The only portfolio of the file.
    """
    str_xml = PATH_50.read_text(encoding="utf-8").replace(STR_FUND_ID, str_ids)
    return read_portfolios(str_xml.replace(STR_OWNER, str_owner).encode())[0]


def _ids(cls_portfolio: Portfolio) -> tuple[str | None, str | None, str | None, str | None]:
    """Return the four CNPJs of a portfolio header.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio.

    Returns
    -------
    tuple of (str or None)
        ``cnpj``, ``cnpj_classe``, ``cnpj_casca`` and ``cnpj_administrador``.
    """
    return (
        cls_portfolio.cnpj,
        cls_portfolio.cnpj_classe,
        cls_portfolio.cnpj_casca,
        cls_portfolio.cnpj_administrador,
    )


def test_read_50_fund_cnpj_is_the_fund_and_the_owner_is_the_administrator() -> None:
    """A fund not adapted to CVM 175 keeps ``CNPJ``; ``AcctOwnr`` is the administrator."""
    assert _ids(read_portfolios(PATH_50)[0]) == (
        "11222333000181",
        None,
        None,
        STR_ADMINISTRATOR,
    )


def test_read_50_class_and_shell_give_the_class_as_the_fund_cnpj() -> None:
    """A CVM 175 class carries ``CNPJCASCA`` and ``CNPJCLASSE``; the class is the fund."""
    cls_portfolio = _read_with(
        str_ids=_other_id("CNPJCASCA", str_id=STR_SHELL)
        + _other_id("CNPJCLASSE", str_id=STR_CLASS)
    )
    assert _ids(cls_portfolio) == (STR_CLASS, STR_CLASS, STR_SHELL, STR_ADMINISTRATOR)


def test_read_50_class_given_before_the_shell_gives_the_same_result() -> None:
    """The order of the ``OthrId`` entries does not change the precedence."""
    cls_portfolio = _read_with(
        str_ids=_other_id("CNPJCLASSE", str_id=STR_CLASS)
        + _other_id("CNPJCASCA", str_id=STR_SHELL)
    )
    assert _ids(cls_portfolio) == (STR_CLASS, STR_CLASS, STR_SHELL, STR_ADMINISTRATOR)


def test_read_50_shell_alone_gives_the_shell_as_the_fund_cnpj() -> None:
    """With no ``CNPJ`` and no class, the shell fund is the only identifier of the fund."""
    cls_portfolio = _read_with(str_ids=_other_id("CNPJCASCA", str_id=STR_SHELL))
    assert _ids(cls_portfolio) == (STR_SHELL, None, STR_SHELL, STR_ADMINISTRATOR)


def test_read_50_class_alone_gives_the_class_as_the_fund_cnpj() -> None:
    """A class block without its shell still identifies the fund."""
    cls_portfolio = _read_with(str_ids=_other_id("CNPJCLASSE", str_id=STR_CLASS))
    assert _ids(cls_portfolio) == (STR_CLASS, STR_CLASS, None, STR_ADMINISTRATOR)


def test_read_50_plain_cnpj_wins_over_class_and_shell() -> None:
    """``CNPJ`` comes first in the precedence; class and shell are still exposed."""
    cls_portfolio = _read_with(
        str_ids=STR_FUND_ID
        + _other_id("CNPJCASCA", str_id=STR_SHELL)
        + _other_id("CNPJCLASSE", str_id=STR_CLASS)
    )
    assert _ids(cls_portfolio) == ("11222333000181", STR_CLASS, STR_SHELL, STR_ADMINISTRATOR)


def test_read_50_holder_cnpj_wins_over_class() -> None:
    """``CNPJTITULAR`` comes before ``CNPJCLASSE`` in the precedence."""
    cls_portfolio = _read_with(
        str_ids=_other_id("CNPJTITULAR", str_id="11222333000181")
        + _other_id("CNPJCLASSE", str_id=STR_CLASS)
    )
    assert _ids(cls_portfolio) == ("11222333000181", STR_CLASS, None, STR_ADMINISTRATOR)


def test_read_50_no_fund_identifier_leaves_the_cnpj_empty() -> None:
    """The account owner is the administrator, never a stand-in for the fund CNPJ."""
    assert _ids(_read_with(str_ids="")) == (None, None, None, STR_ADMINISTRATOR)


def test_read_50_no_owner_leaves_the_administrator_empty() -> None:
    """A statement without ``AcctOwnr`` has no administrator."""
    assert _ids(_read_with(str_ids=STR_FUND_ID, str_owner="")) == (
        "11222333000181",
        None,
        None,
        None,
    )


def test_read_50_masked_class_and_shell_are_read_as_bare_digits() -> None:
    """A masked CNPJ is unmasked, like every other CNPJ of the model."""
    cls_portfolio = _read_with(
        str_ids=_other_id("CNPJCASCA", str_id="88.999.000/0001-73")
        + _other_id("CNPJCLASSE", str_id="77.888.999/0001-12")
    )
    assert _ids(cls_portfolio) == (STR_CLASS, STR_CLASS, STR_SHELL, STR_ADMINISTRATOR)


def test_read_50_masked_owner_is_read_as_bare_digits() -> None:
    """A masked administrator CNPJ is unmasked."""
    str_xml = PATH_50.read_text(encoding="utf-8").replace(STR_ADMINISTRATOR, "55.666.777/0001-45")
    assert read_portfolios(str_xml.encode())[0].cnpj_administrador == STR_ADMINISTRATOR


def test_read_50_paginated_administrator_missing_on_page_one_comes_from_a_later_page() -> None:
    """The merge of pages fills the administrator from the first page that has one."""
    str_page_owner = "<doc:AcctOwnr><doc:PrtryId><doc:Id>55666777000145</doc:Id></doc:PrtryId>"
    str_xml = PATH_PAGED.read_text(encoding="utf-8").replace(
        str_page_owner + "</doc:AcctOwnr>", "", 1
    )
    assert read_portfolios(str_xml.encode())[0].cnpj_administrador == STR_ADMINISTRATOR


def _written(cls_portfolio: Portfolio) -> str:
    """Return the 5.0 text of a portfolio.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio.

    Returns
    -------
    str
        The XML text.
    """
    return write_50(cls_portfolio).decode()


_PORTFOLIO = Portfolio(
    versao="5.0",
    tipo_carteira="fundo",
    cnpj=STR_CLASS,
    nome="FUNDO SINTETICO",
    data_posicao=date(2026, 12, 3),
    patrimonio_liquido=Decimal(100),
    valor_cota=Decimal(2),
    quantidade=Decimal(50),
    cnpj_casca=STR_SHELL,
    cnpj_classe=STR_CLASS,
    cnpj_administrador=STR_ADMINISTRATOR,
)


def test_write_50_class_and_shell_round_trip() -> None:
    """Class, shell and administrator survive a write and a read."""
    assert replace(read_portfolios(write_50(_PORTFOLIO))[0], posicoes=()) == _PORTFOLIO


def test_write_50_writes_the_class_and_the_shell_ids() -> None:
    """Both CVM 175 identifiers are written as ``OthrId`` entries."""
    str_xml = _written(_PORTFOLIO)
    assert (
        f"<doc:Id>{STR_CLASS}</doc:Id><doc:Tp><doc:Prtry>CNPJCLASSE</doc:Prtry>" in str_xml,
        f"<doc:Id>{STR_SHELL}</doc:Id><doc:Tp><doc:Prtry>CNPJCASCA</doc:Prtry>" in str_xml,
    ) == (True, True)


def test_write_50_does_not_repeat_the_class_as_a_plain_cnpj() -> None:
    """``CNPJ`` is for funds not adapted to CVM 175, so a class does not also get one."""
    assert "<doc:Prtry>CNPJ</doc:Prtry>" not in _written(_PORTFOLIO)


def test_write_50_keeps_a_plain_cnpj_that_differs_from_the_class() -> None:
    """A ``CNPJ`` that the reader would not derive from the class is still written."""
    cls_portfolio = replace(_PORTFOLIO, cnpj="11222333000181")
    assert replace(read_portfolios(write_50(cls_portfolio))[0], posicoes=()) == cls_portfolio


def test_write_50_writes_the_administrator_as_the_account_owner() -> None:
    """``cnpj_administrador`` is ``AcctOwnr``."""
    assert f"<doc:AcctOwnr><doc:PrtryId><doc:Id>{STR_ADMINISTRATOR}</doc:Id>" in _written(
        _PORTFOLIO
    )


def test_write_50_without_administrator_writes_no_account_owner() -> None:
    """The fund is not the administrator, so the writer does not invent an owner from it."""
    cls_portfolio = replace(_PORTFOLIO, cnpj_administrador=None)
    assert "AcctOwnr" not in _written(cls_portfolio)


def test_write_50_without_administrator_reads_back_without_one() -> None:
    """No administrator in, no administrator out."""
    cls_portfolio = replace(_PORTFOLIO, cnpj_administrador=None)
    assert read_portfolios(write_50(cls_portfolio))[0].cnpj_administrador is None


def test_read_50_person_holder_is_read_from_cpftitular() -> None:
    """A managed portfolio owned by a person is keyed by ``CPFTITULAR``, not the owner block."""
    cls_portfolio = _read_with(
        str_ids=_other_id("TIPOARQUIVO", str_id="POSICAOCARTEIRA")
        + _other_id("CPFTITULAR", str_id="123.456.789-09")
    )
    assert _ids(cls_portfolio) == ("12345678909", None, None, STR_ADMINISTRATOR)


def test_read_50_cpftitular_without_file_type_is_a_cpf_never_a_padded_cnpj() -> None:
    """A ``CPFTITULAR`` match is a person even when ``TIPOARQUIVO`` is missing."""
    cls_portfolio = _read_with(str_ids=_other_id("CPFTITULAR", str_id="123.456.789-09"))
    assert (cls_portfolio.tipo_carteira, *_ids(cls_portfolio)) == (
        None,
        "12345678909",
        None,
        None,
        STR_ADMINISTRATOR,
    )


def test_read_50_short_account_owner_is_not_read_as_the_administrator() -> None:
    """An ``AcctOwnr`` of up to 11 digits (a CPF) is not padded into an administrator CNPJ."""
    str_owner = STR_OWNER.replace(STR_ADMINISTRATOR, "12345678909")
    cls_portfolio = _read_with(str_ids=STR_FUND_ID, str_owner=str_owner)
    assert _ids(cls_portfolio) == ("11222333000181", None, None, None)


def test_write_50_person_holder_is_written_as_cpftitular_and_round_trips() -> None:
    """An 11-digit holder of a ``carteira`` is written under the person key of the manual."""
    cls_portfolio = Portfolio(
        versao="5.0",
        tipo_carteira="carteira",
        cnpj="12345678909",
        nome="CARTEIRA SINTETICA",
        data_posicao=date(2026, 12, 3),
        patrimonio_liquido=Decimal(100),
        valor_cota=Decimal(2),
    )
    str_xml = _written(cls_portfolio)
    assert (
        "<doc:Id>12345678909</doc:Id><doc:Tp><doc:Prtry>CPFTITULAR</doc:Prtry>" in str_xml,
        read_portfolios(str_xml.encode())[0].cnpj,
    ) == (True, "12345678909")


def test_write_50_cpf_holder_without_file_type_round_trips_as_a_cpf() -> None:
    """A CPF holder with no ``tipo_carteira`` is written as ``CPFTITULAR``, never as ``CNPJ``."""
    cls_portfolio = Portfolio(
        versao="5.0",
        tipo_carteira=None,
        cnpj="12345678909",
        nome=None,
        data_posicao=date(2026, 12, 3),
        patrimonio_liquido=Decimal(100),
        valor_cota=Decimal(2),
    )
    assert read_portfolios(write_50(cls_portfolio))[0].cnpj == "12345678909"


def test_write_50_explicit_fund_with_a_short_cnpj_is_still_written_as_a_cnpj() -> None:
    """A ``fundo`` is never written as a person: a short id stays under ``CNPJ``."""
    cls_portfolio = replace(_PORTFOLIO, cnpj="12345678909", cnpj_casca=None, cnpj_classe=None)
    str_xml = _written(cls_portfolio)
    assert (
        "<doc:Prtry>CNPJ</doc:Prtry>" in str_xml,
        "CPFTITULAR" in str_xml,
    ) == (True, False)


def test_write_50_without_cnpj_is_still_refused() -> None:
    """A portfolio with no fund CNPJ cannot be written, whatever its administrator."""
    cls_portfolio = replace(_PORTFOLIO, cnpj=None, cnpj_classe=None, cnpj_casca=None)
    with pytest.raises(ValueError, match="needs cnpj"):
        write_50(cls_portfolio)
