"""Unit tests for the ANBIMA position file 4.01 writer.

Data is synthetic: the fixture under ``tests/unit/data`` and values built in the tests.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from layouts_anbima import Portfolio, Position, read_portfolios, write_50, write_401
from layouts_anbima._internal.utils.anbima_50 import DICT_SIDES, TUPLE_CODE_PRIORITY


PATH_FUNDO = Path(__file__).parent / "data" / "posicao_401_fundo.xml"
STR_SHORT = next(str_side for str_side, str_lado in DICT_SIDES.items() if str_lado == "V")
PATH_50 = Path(__file__).parent / "data" / "posicao_50_fundo.xml"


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
        valor_cota=Decimal("1.5"),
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


def _xml_50(*, cls_position: Position | None = None) -> str:
    """Return the 5.0 text of a fund holding the given position, if any.

    Parameters
    ----------
    cls_position : Position or None
        The single position of the synthetic fund.

    Returns
    -------
    str
        The decoded document.
    """
    return write_50(_portfolio(tuple_positions=tuple(filter(None, (cls_position,))))).decode()


def test_write_50_then_read_returns_the_same_portfolio() -> None:
    """Writing then reading the 5.0 fixture gives its portfolio back, positions included."""
    (cls_portfolio,) = read_portfolios(PATH_50)
    assert read_portfolios(write_50(cls_portfolio)) == [cls_portfolio]


@pytest.mark.parametrize(
    "str_expected",
    [
        "<?xml version='1.0' encoding='UTF-8'?>",
        "head.001.001.01",
        "<doc:SctiesBalAcctgRpt>",
        "<hdr:BizMsgIdr>FD11222333000181_20261203</hdr:BizMsgIdr>",
    ],
)
def test_write_50_emits_a_utf8_document_with_the_iso_20022_parts(*, str_expected: str) -> None:
    """The output has the UTF-8 declaration, the BAH and the ``semt.003.001.04`` statement.

    Parameters
    ----------
    str_expected : str
        Text expected in the output.
    """
    assert str_expected in _xml_50()


@pytest.mark.parametrize(
    ("decimal_valor", "str_sign"),
    [
        (Decimal("-1500.00"), '<doc:Amt Ccy="BRL">1500.00</doc:Amt><doc:Sgn>false</doc:Sgn>'),
        (Decimal("201.00"), '<doc:Amt Ccy="BRL">201.00</doc:Amt><doc:Sgn>true</doc:Sgn>'),
    ],
)
def test_write_50_writes_the_absolute_amount_and_its_sign(
    *, decimal_valor: Decimal, str_sign: str
) -> None:
    """``valor`` goes out as its absolute value, with ``Sgn`` false when negative.

    Parameters
    ----------
    decimal_valor : decimal.Decimal
        The signed amount of the position.
    str_sign : str
        Amount and sign elements expected.
    """
    assert str_sign in _xml_50(
        cls_position=Position(tipo="CASH", bloco="CASH", valor=decimal_valor)
    )


@pytest.mark.parametrize("decimal_valor", [Decimal("-1500.00"), Decimal("201.00")])
def test_write_50_amount_reads_back_signed(*, decimal_valor: Decimal) -> None:
    """The signed ``valor`` survives a round trip.

    Parameters
    ----------
    decimal_valor : decimal.Decimal
        The signed amount of the position.
    """
    cls_position = Position(tipo="CASH", bloco="CASH", valor=decimal_valor)
    assert read_portfolios(_xml_50(cls_position=cls_position).encode())[0].posicoes[0].valor == (
        decimal_valor
    )


@pytest.mark.parametrize(
    "str_expected",
    [f"<doc:ShrtLngInd>{STR_SHORT}</doc:ShrtLngInd>", "<doc:Sgn>true</doc:Sgn>"],
)
def test_write_50_does_not_negate_from_the_side(*, str_expected: str) -> None:
    """A short position with a positive ``valor`` keeps ``Sgn`` true: the side is not the sign.

    Parameters
    ----------
    str_expected : str
        Text expected in the output.
    """
    cls_position = Position(tipo="FUTU", bloco="FUTU", valor=Decimal("10"), lado="V")
    assert str_expected in _xml_50(cls_position=cls_position)


@pytest.mark.parametrize(
    ("str_field", "expected"),
    [
        ("codigo", "DOLF27"),
        ("isin", "BRBMEFDOL000"),
        ("cnpj", "55666777000145"),
        ("quantidade", Decimal("10")),
        ("preco_unitario", Decimal("5.123")),
        ("valor", Decimal("-1500.00")),
        ("lado", "V"),
        ("vencimento", date(2027, 1, 4)),
        ("bloco", "FUTU"),
    ],
)
def test_write_50_rebuilds_a_position_from_its_normalised_fields(
    *, str_field: str, expected: object
) -> None:
    """A position from another layout, with no raw fields, reads back with the same values.

    Parameters
    ----------
    str_field : str
        Position field checked.
    expected : object
        Value expected after the round trip.
    """
    cls_position = Position(
        tipo="FUTU",
        bloco="futuros",
        codigo="DOLF27",
        isin="BRBMEFDOL000",
        cnpj="55666777000145",
        quantidade=Decimal("10"),
        preco_unitario=Decimal("5.123"),
        valor=Decimal("-1500.00"),
        lado="V",
        vencimento=date(2027, 1, 4),
    )
    (cls_read,) = read_portfolios(write_50(_portfolio(tuple_positions=(cls_position,))))[
        0
    ].posicoes
    assert getattr(cls_read, str_field) == expected


@pytest.mark.parametrize(
    ("str_field", "expected"),
    [
        ("quantidade", Decimal("7.50")),
        ("preco_unitario", Decimal("9.9")),
        ("vencimento", date(2030, 1, 1)),
    ],
)
def test_write_50_keeps_the_raw_fields_over_the_normalised_ones(
    *, str_field: str, expected: object
) -> None:
    """A field in ``campos`` is not overwritten by the normalised value.

    Parameters
    ----------
    str_field : str
        Position field checked.
    expected : object
        The raw value expected.
    """
    cls_position = Position(
        tipo="CASH",
        bloco="CASH",
        quantidade=Decimal("5"),
        preco_unitario=Decimal("1"),
        vencimento=date(2027, 1, 4),
        campos={
            "AggtBal/Qty/Qty/Qty/Unit": "7.50",
            "PricDtls/Tp/Cd": "MRKT",
            "PricDtls/Val/Amt": "9.9",
            "FinInstrmAttrbts/MtrtyDt": "2030-01-01",
        },
    )
    (cls_read,) = read_portfolios(write_50(_portfolio(tuple_positions=(cls_position,))))[
        0
    ].posicoes
    assert getattr(cls_read, str_field) == expected


def test_write_50_keeps_a_repeated_leaf_repeated() -> None:
    """A ``path#2`` raw field comes back as the second occurrence."""
    cls_position = Position(
        tipo="CASH",
        bloco="CASH",
        campos={"PricDtls/Tp/Cd": "MRKT", "PricDtls/Tp/Cd#2": "PAR"},
    )
    (cls_read,) = read_portfolios(write_50(_portfolio(tuple_positions=(cls_position,))))[
        0
    ].posicoes
    assert cls_read.campos["PricDtls/Tp/Cd#2"] == "PAR"


def test_write_50_orders_the_position_children_as_the_xsd_does() -> None:
    """The children come out in schema order whatever the order of the fields."""
    cls_position = Position(
        tipo="CASH",
        bloco="CASH",
        isin="BRXXXXCTF000",
        valor=Decimal("1"),
        quantidade=Decimal("1"),
        campos={"AcctBaseCcyAmts/HldgVal/Amt": "1", "AggtBal/ShrtLngInd": "LONG"},
    )
    str_xml = _xml_50(cls_position=cls_position).partition("<doc:BalForSubAcct>")[2]
    assert (
        str_xml.index("<doc:FinInstrmId>")
        < str_xml.index("<doc:AggtBal>")
        < str_xml.index("<doc:AcctBaseCcyAmts>")
    )


def test_write_50_writes_the_isin_before_the_other_ids() -> None:
    """Inside ``FinInstrmId`` the ISIN precedes the ``OthrId`` entries."""
    cls_position = Position(tipo="CASH", bloco="CASH", isin="BRXXXXCTF000")
    str_xml = _xml_50(cls_position=cls_position).partition("<doc:BalForSubAcct>")[2]
    assert str_xml.index("<doc:ISIN>") < str_xml.index("<doc:OthrId>")


@pytest.mark.parametrize(
    ("str_tipo", "str_expected"),
    [
        ("FUTU", "<doc:XpryDt>2027-01-04</doc:XpryDt>"),
        ("GOVE", "<doc:MtrtyDt>2027-01-04</doc:MtrtyDt>"),
    ],
)
def test_write_50_writes_a_derivative_maturity_as_expiry(
    *, str_tipo: str, str_expected: str
) -> None:
    """A derivative's maturity is ``XpryDt``, any other's ``MtrtyDt``.

    Parameters
    ----------
    str_tipo : str
        Position type.
    str_expected : str
        Element expected.
    """
    cls_position = Position(tipo=str_tipo, bloco=str_tipo, vencimento=date(2027, 1, 4))
    assert str_expected in _xml_50(cls_position=cls_position)


_PORTFOLIO_FULL = Portfolio(
    versao="5.0",
    tipo_carteira="fundo",
    cnpj="11222333000181",
    nome="FUNDO SINTETICO",
    data_posicao=date(2026, 12, 3),
    patrimonio_liquido=Decimal("-10.50"),
    valor_cota=Decimal("1.12345"),
    cnpj_gestor="44555666000154",
    cnpj_administrador="55666777000145",
)


@pytest.mark.parametrize(
    "str_expected",
    [
        "<hdr:Fr><hdr:OrgId><hdr:Id><hdr:OrgId><hdr:Othr><hdr:Id>55666777000145",
        "<hdr:To><hdr:OrgId><hdr:Id><hdr:OrgId><hdr:Othr><hdr:Id>44555666000154",
        "<doc:Desc>FUNDO SINTETICO</doc:Desc>",
        "1.12345",
    ],
)
def test_write_50_fills_the_header_from_the_portfolio(*, str_expected: str) -> None:
    """Quota value, name and the BAH parties come from the portfolio.

    Parameters
    ----------
    str_expected : str
        Text expected in the output.
    """
    assert str_expected in write_50(_PORTFOLIO_FULL).decode()


def test_write_50_reads_back_the_net_asset_and_quota_values() -> None:
    """Net asset value (negative here) and quota value survive a round trip."""
    (cls_back,) = read_portfolios(write_50(_PORTFOLIO_FULL))
    assert (cls_back.patrimonio_liquido, cls_back.valor_cota) == (
        _PORTFOLIO_FULL.patrimonio_liquido,
        _PORTFOLIO_FULL.valor_cota,
    )


@pytest.mark.parametrize(
    ("str_lado", "str_side"), [(str_lado, str_side) for str_side, str_lado in DICT_SIDES.items()]
)
def test_write_50_writes_the_side_through_the_inverse_of_dict_sides(
    *, str_lado: str, str_side: str
) -> None:
    """``lado`` becomes ``ShrtLngInd``.

    Parameters
    ----------
    str_lado : str
        Side of the position.
    str_side : str
        ``ShrtLngInd`` text expected.
    """
    cls_position = Position(tipo="FUTU", bloco="FUTU", lado=str_lado)
    assert f"<doc:ShrtLngInd>{str_side}</doc:ShrtLngInd>" in _xml_50(cls_position=cls_position)


@pytest.mark.parametrize("str_lado", ["X", "D"])
def test_write_50_rejects_a_side_the_layout_does_not_have(
    monkeypatch: pytest.MonkeyPatch, *, str_lado: str
) -> None:
    """A side other than ``C`` and ``V`` has no ``ShrtLngInd``; ``D`` is a leg, not a side.

    The constructor already refuses these, so its check is switched off to reach the writer.

    Parameters
    ----------
    monkeypatch : pytest.MonkeyPatch
        Pytest fixture.
    str_lado : str
        A side the layout does not have.
    """
    monkeypatch.setattr(Position, "__post_init__", lambda self: None)
    with pytest.raises(ValueError, match="lado"):
        _xml_50(cls_position=Position(tipo="LOAN", bloco="LOAN", lado=str_lado))


def test_write_50_writes_a_lender_as_long() -> None:
    """The lender (``doador``, 4.01 ``D``) keeps a claim on the asset, so it is ``LONG``."""
    cls_position = Position(tipo="LOAN", bloco="LOAN", ponta_emprestimo="doador")
    assert "<doc:ShrtLngInd>LONG</doc:ShrtLngInd>" in _xml_50(cls_position=cls_position)


def test_write_50_writes_one_balance_per_position() -> None:
    """Each position gets its own ``BalForSubAcct``."""
    tuple_positions = tuple(Position(tipo="CASH", bloco="CASH") for _ in range(3))
    str_xml = write_50(_portfolio(tuple_positions=tuple_positions)).decode()
    assert str_xml.count("<doc:BalForSubAcct>") == 3


def test_write_50_writes_the_code_under_the_first_priority_type() -> None:
    """The trading code goes under the first type of the priority shared with the reader."""
    cls_position = Position(tipo="EQUI", bloco="EQUI", codigo="PETR4")
    assert (
        f"<doc:Id>PETR4</doc:Id><doc:Tp><doc:Prtry>{TUPLE_CODE_PRIORITY[0]}</doc:Prtry>"
        in _xml_50(cls_position=cls_position)
    )


def test_write_50_does_not_duplicate_a_code_a_priority_id_already_gives() -> None:
    """A priority id in ``campos`` is not given a second, first-priority code."""
    cls_position = Position(
        tipo="EQUI", bloco="EQUI", codigo="PETR", campos={"OthrId:BVMF": "PETR"}
    )
    assert TUPLE_CODE_PRIORITY[0] not in _xml_50(cls_position=cls_position)


def test_write_50_does_not_duplicate_a_quota_code_given_by_its_cnpj() -> None:
    """A quota's code is its CNPJ, so it gets no first-priority id."""
    cls_position = Position(
        tipo="SHAR", bloco="SHAR", codigo="55666777000145", cnpj="55666777000145"
    )
    assert TUPLE_CODE_PRIORITY[0] not in _xml_50(cls_position=cls_position)


def test_write_50_writes_a_datetime_maturity_as_a_plain_date() -> None:
    """A ``datetime`` maturity comes out as ``YYYY-MM-DD``, with no time."""
    cls_position = Position(tipo="GOVE", bloco="GOVE", vencimento=datetime(2028, 9, 1, 10, 30))
    assert "<doc:MtrtyDt>2028-09-01</doc:MtrtyDt>" in _xml_50(cls_position=cls_position)


def test_write_50_writes_a_datetime_position_date_as_a_plain_date() -> None:
    """A ``datetime`` position date keeps the BAH and the statement dates valid."""
    cls_portfolio = Portfolio(
        versao="5.0",
        tipo_carteira="fundo",
        cnpj="11222333000181",
        nome=None,
        data_posicao=datetime(2026, 12, 3, 10, 30),
        patrimonio_liquido=Decimal("10"),
        valor_cota=Decimal("1"),
    )
    assert "<hdr:CreDt>2026-12-03T00:00:00Z</hdr:CreDt>" in write_50(cls_portfolio).decode()


def test_write_50_keeps_a_foreign_currency_read_from_the_file() -> None:
    """A ``Ccy`` kept in ``campos`` (here on a qualified price key) is written back."""
    cls_position = Position(
        tipo="CASH",
        bloco="CASH",
        campos={
            "PricDtls/Tp/Cd": "MRKT",
            "PricDtls/Val/Amt": "2",
            "PricDtls[MRKT]/Val/Amt@Ccy": "USD",
        },
    )
    assert '<doc:Amt Ccy="USD">2</doc:Amt>' in _xml_50(cls_position=cls_position)


def test_write_50_round_trips_a_managed_portfolio_owned_by_a_person() -> None:
    """A ``carteira`` keeps its kind and its CPF."""
    cls_portfolio = Portfolio(
        versao="5.0",
        tipo_carteira="carteira",
        cnpj="12345678909",
        nome=None,
        data_posicao=date(2026, 12, 3),
        patrimonio_liquido=Decimal("10"),
        valor_cota=Decimal("2.5"),
        quantidade=Decimal("4"),
    )
    assert read_portfolios(write_50(cls_portfolio)) == [cls_portfolio]


@pytest.mark.parametrize(
    "dict_missing",
    [
        {"cnpj": None},
        {"patrimonio_liquido": None},
        {"valor_cota": None},
        {"valor_cota": Decimal("0")},
    ],
)
def test_write_50_refuses_a_portfolio_without_what_the_header_needs(
    *, dict_missing: dict[str, object]
) -> None:
    """The fund header makes the CNPJ, the net asset value and the quota value mandatory.

    Parameters
    ----------
    dict_missing : dict[str, object]
        The portfolio field taken away, or zeroed.
    """
    cls_portfolio = replace(_portfolio(), **dict_missing)
    with pytest.raises(ValueError, match="write_50 needs"):
        write_50(cls_portfolio)


@pytest.mark.parametrize("str_tag", ["<doc:Desc>", "<hdr:Id>", "<doc:Nm>FUNDO"])
def test_write_50_leaves_out_what_the_portfolio_does_not_have(*, str_tag: str) -> None:
    """A portfolio with no name, administrator or manager gets no element for them.

    Parameters
    ----------
    str_tag : str
        Text that must not appear.
    """
    cls_portfolio = replace(_portfolio(), nome=None)
    assert str_tag not in write_50(cls_portfolio).decode()


def test_write_50_leaves_the_header_parties_empty_when_unknown() -> None:
    """``Fr`` and ``To`` are mandatory; with no CNPJ they hold an empty ``OrgId``."""
    assert "<hdr:Fr><hdr:OrgId /></hdr:Fr>" in _xml_50()


def test_write_50_rejects_a_non_finite_decimal() -> None:
    """``NaN`` is refused instead of written."""
    cls_position = Position(tipo="CASH", bloco="CASH", valor=Decimal("NaN"))
    with pytest.raises(ValueError, match="non-finite"):
        _xml_50(cls_position=cls_position)


def test_write_50_puts_the_side_before_the_quantity_for_a_normalised_position() -> None:
    """``ShrtLngInd`` precedes ``Qty`` in ``AggtBal`` even when it is written last."""
    cls_position = Position(tipo="FUTU", bloco="futuros", quantidade=Decimal("10"), lado="V")
    str_xml = _xml_50(cls_position=cls_position)
    assert str_xml.index("<doc:ShrtLngInd>") < str_xml.index("<doc:Qty>")


def test_write_50_gives_a_face_amount_no_currency() -> None:
    """``FaceAmt`` is an implied-currency amount: it carries no ``Ccy`` attribute."""
    cls_position = Position(
        tipo="GOVE", bloco="GOVE", campos={"AggtBal/Qty/Qty/Qty/FaceAmt": "100"}
    )
    assert "<doc:FaceAmt>100</doc:FaceAmt>" in _xml_50(cls_position=cls_position)


@pytest.mark.parametrize(
    ("decimal_valor", "str_expected"),
    [
        (Decimal("1.12345"), '<doc:Amt Ccy="BRL">1.12345</doc:Amt>'),
        (Decimal("-9.999999"), '<doc:Amt Ccy="BRL">9.99999</doc:Amt>'),
        (Decimal("1E+7"), '<doc:Amt Ccy="BRL">10000000</doc:Amt>'),
    ],
)
def test_write_50_cuts_an_amount_to_5_decimals_without_rounding_up(
    *, decimal_valor: Decimal, str_expected: str
) -> None:
    """Excess decimal places of a financial amount are truncated (``ROUND_DOWN``).

    Parameters
    ----------
    decimal_valor : decimal.Decimal
        The amount of the position.
    str_expected : str
        Amount element expected.
    """
    cls_position = Position(tipo="CASH", bloco="CASH", valor=decimal_valor)
    assert str_expected in _xml_50(cls_position=cls_position)


def test_write_50_accepts_an_amount_of_13_integer_digits() -> None:
    """The largest amount that fits the schema is written."""
    cls_position = Position(tipo="CASH", bloco="CASH", valor=Decimal("9999999999999.99999"))
    assert "9999999999999.99999" in _xml_50(cls_position=cls_position)


def test_write_50_refuses_an_amount_over_13_integer_digits() -> None:
    """An amount with more than 13 integer digits is refused."""
    cls_position = Position(tipo="CASH", bloco="CASH", valor=Decimal("10000000000000"))
    with pytest.raises(ValueError, match="integer digits"):
        _xml_50(cls_position=cls_position)


def _repeated_prices() -> Position:
    """Return a position read with two price groups, the market one in USD."""
    return Position(
        tipo="EQUI",
        bloco="EQUI",
        campos={
            "PricDtls/Tp/Cd": "MRKT",
            "PricDtls/Val/Amt": "2",
            "PricDtls/ValTp/ValTp": "PARV",
            "PricDtls/Tp/Cd#2": "NAVL",
            "PricDtls/Val/Amt#2": "3",
            "PricDtls/ValTp/ValTp#2": "PARV",
            "PricDtls[MRKT]/Val/Amt@Ccy": "USD",
        },
    )


def test_write_50_replays_a_repeated_group_as_two_groups() -> None:
    """Two prices in ``campos`` come out as two ``PricDtls``, not one holding both."""
    str_xml = _xml_50(cls_position=_repeated_prices()).partition("<doc:SubAcctDtls>")[2]
    assert str_xml.count("<doc:PricDtls>") == 2


def test_write_50_puts_the_currency_on_the_price_of_its_type() -> None:
    """The ``Ccy`` kept for the market price lands on that price, the other keeps ``BRL``."""
    str_xml = _xml_50(cls_position=_repeated_prices())
    assert (
        str_xml.count('<doc:Amt Ccy="USD">2</doc:Amt>')
        + str_xml.count('<doc:Amt Ccy="BRL">3</doc:Amt>')
        == 2
    )


def test_write_50_starts_a_group_when_the_choice_arm_changes() -> None:
    """A ``Prtry`` type after a ``Cd`` type is a new ``BalBrkdwn``, not a second arm."""
    cls_position = Position(
        tipo="CASH",
        bloco="CASH",
        campos={
            "BalBrkdwn/SubBalTp/Cd": "AWAS",
            "BalBrkdwn/SubBalTp/Prtry/Id": "EXPN",
        },
    )
    assert _xml_50(cls_position=cls_position).count("<doc:BalBrkdwn>") == 2


def test_write_50_keeps_the_ids_of_the_index_in_the_iso_namespace() -> None:
    """``Indx/Prtry/Id`` takes the ISO 20022 namespace, the rest of the extension ``posatbr``."""
    cls_position = Position(
        tipo="SWAP",
        bloco="SWAP",
        campos={
            "SplmtryData/Envlp/BalForSubAcctBrData/Swap/LongPos/Indx/Prtry/Id": "SDT",
            "SplmtryData/Envlp/BalForSubAcctBrData/Swap/LongPos/Indx/Rt": "2",
        },
    )
    assert "<posatbr:Prtry><doc:Id>SDT</doc:Id></posatbr:Prtry><posatbr:Rt>2" in _xml_50(
        cls_position=cls_position
    )


def test_write_50_leaves_an_extension_amount_without_currency() -> None:
    """An amount inside the ANBIMA extension has no ``Ccy`` attribute."""
    cls_position = Position(
        tipo="REAL",
        bloco="REAL",
        campos={"SplmtryData/Envlp/BalForSubAcctBrData/RealStatePrtfl/Lease/Amt": "5"},
    )
    assert "<posatbr:Amt>5</posatbr:Amt>" in _xml_50(cls_position=cls_position)


def test_write_50_keeps_a_known_group_before_the_amounts_whatever_the_field_order() -> None:
    """``SfkpgPlc`` precedes ``AcctBaseCcyAmts`` even when ``campos`` lists it after."""
    cls_position = Position(
        tipo="CASH",
        bloco="CASH",
        campos={"AcctBaseCcyAmts/HldgVal/Amt": "1", "SfkpgPlc/Prtry/Id": "X"},
    )
    str_xml = _xml_50(cls_position=cls_position).partition("<doc:SubAcctDtls>")[2]
    assert str_xml.index("<doc:SfkpgPlc>") < str_xml.index("<doc:AcctBaseCcyAmts>")


def test_write_50_writes_a_price_beside_a_raw_price_type() -> None:
    """A raw price type does not stop the normalised price value from being written."""
    cls_position = Position(
        tipo="CASH",
        bloco="CASH",
        preco_unitario=Decimal("2"),
        campos={"PricDtls/Tp/Cd": "MRKT"},
    )
    assert '<doc:Amt Ccy="BRL">2</doc:Amt>' in _xml_50(cls_position=cls_position)


def test_write_50_keeps_the_ticker_of_a_quota_that_differs_from_its_cnpj() -> None:
    """A quota whose code is not its CNPJ keeps the code under the first priority type."""
    cls_position = Position(tipo="SHAR", bloco="SHAR", codigo="ABCD11", cnpj="55666777000145")
    assert f"<doc:Prtry>{TUPLE_CODE_PRIORITY[0]}</doc:Prtry>" in _xml_50(cls_position=cls_position)


def test_write_50_writes_the_nominal_amount_as_face_amount() -> None:
    """``valor_nominal`` of a position with no unit count is written as ``FaceAmt``."""
    cls_position = Position(tipo="GOVE", bloco="GOVE", valor_nominal=Decimal("100"))
    assert "<doc:FaceAmt>100</doc:FaceAmt>" in _xml_50(cls_position=cls_position)


def test_write_50_keeps_the_unit_count_over_the_nominal_amount() -> None:
    """``Unit`` and ``FaceAmt`` are alternatives: a position with a unit count gets no face."""
    cls_position = Position(
        tipo="GOVE", bloco="GOVE", quantidade=Decimal("3"), valor_nominal=Decimal("100")
    )
    assert "FaceAmt" not in _xml_50(cls_position=cls_position)


def test_write_50_writes_the_manager_as_account_servicer_and_reads_it_back() -> None:
    """``cnpj_gestor`` becomes ``AcctSvcr`` and comes back from the reader."""
    cls_portfolio = replace(_portfolio(), cnpj_gestor="44555666000154")
    assert read_portfolios(write_50(cls_portfolio))[0].cnpj_gestor == "44555666000154"


@pytest.mark.parametrize(
    ("decimal_price", "str_expected"),
    [
        (Decimal("2.12345678"), "2.12345678"),
        (Decimal("1.1234567890123"), "1.1234567890123"),
        (Decimal("1.12345678901239"), "1.1234567890123"),
        (Decimal("12345.1234567890123"), "12345.1234567890123"),
        (Decimal("123456.1234567890123"), "123456.123456789012"),
        (Decimal("130000.12345678901234"), "130000.123456789012"),
        (Decimal("1234567890123.1234567890123"), "1234567890123.12345"),
    ],
)
def test_write_50_position_price_keeps_up_to_13_decimals_and_cuts_beyond(
    *, decimal_price: Decimal, str_expected: str
) -> None:
    """A position price keeps 13 places and truncates (never rounds up) past them.

    Parameters
    ----------
    decimal_price : decimal.Decimal
        The unit price of the position.
    str_expected : str
        Text expected in the ``Amt`` element.
    """
    cls_position = Position(
        tipo="CASH", bloco="CASH", valor=Decimal(1), preco_unitario=decimal_price
    )
    assert f'<doc:Val><doc:Amt Ccy="BRL">{str_expected}</doc:Amt>' in _xml_50(
        cls_position=cls_position
    )


@pytest.mark.parametrize(
    ("decimal_quota", "str_expected"),
    [
        (Decimal("1.23456789"), "1.23456789"),
        (Decimal("1.12345678901239"), "1.1234567890123"),
    ],
)
def test_write_50_quota_value_keeps_up_to_13_decimals_and_cuts_beyond(
    *, decimal_quota: Decimal, str_expected: str
) -> None:
    """The fund quota value keeps 13 places and truncates (never rounds up) past them.

    Parameters
    ----------
    decimal_quota : decimal.Decimal
        The quota value of the fund.
    str_expected : str
        Text expected in the ``Amt`` element.
    """
    cls_portfolio = replace(_portfolio(), valor_cota=decimal_quota)
    assert (
        f'<doc:Val><doc:Amt Ccy="BRL">{str_expected}</doc:Amt>' in write_50(cls_portfolio).decode()
    )


def test_write_50_position_value_stays_at_5_decimals() -> None:
    """A plain amount (``AggtBal``/``Val``) keeps the 5-place cut: only the price is wider."""
    cls_position = Position(
        tipo="CASH", bloco="CASH", valor=Decimal("1.123456789"), preco_unitario=Decimal(1)
    )
    assert '<doc:Amt Ccy="BRL">1.12345</doc:Amt>' in _xml_50(cls_position=cls_position)


@pytest.mark.parametrize(
    "decimal_price", [Decimal("2.1234567890123"), Decimal("12345.1234567890123")]
)
def test_write_50_price_of_13_decimals_reads_back_unchanged(*, decimal_price: Decimal) -> None:
    """A price within both schema limits survives write then read.

    Parameters
    ----------
    decimal_price : decimal.Decimal
        The unit price of the position.
    """
    cls_position = Position(
        tipo="CASH", bloco="CASH", valor=Decimal(1), preco_unitario=decimal_price
    )
    assert read_portfolios(_xml_50(cls_position=cls_position).encode())[0].posicoes[
        0
    ].preco_unitario == (decimal_price)
