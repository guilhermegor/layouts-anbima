"""Unit tests for the ANBIMA position-file readers (4.01 and 5.0).

The XML under ``tests/unit/data`` is synthetic: fictitious CNPJs, names and values written to
exercise every mapped block. Real position files are private and never enter the repository.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal, localcontext
from io import BytesIO
import linecache
from pathlib import Path
import warnings

import pandas as pd
import pytest

from layouts_anbima import (
    Portfolio,
    Position,
    positions_frame,
    read_portfolios,
    read_positions,
)
from layouts_anbima._internal.utils.anbima_values import notional


PATH_DATA = Path(__file__).resolve().parent / "data"
PATH_401 = PATH_DATA / "posicao_401_fundo.xml"
PATH_50 = PATH_DATA / "posicao_50_fundo.xml"


def _position_401(str_bloco: str) -> Position:
    """Return the position of the synthetic 4.01 fund that came from ``str_bloco``.

    Parameters
    ----------
    str_bloco : str
        4.01 block name.

    Returns
    -------
    Position
        The position read from that block.
    """
    return {p.bloco: p for p in read_portfolios(PATH_401)[0].posicoes}[str_bloco]


@pytest.fixture
def list_portfolios_401() -> list[Portfolio]:
    """Return the portfolios of the synthetic 4.01 file.

    Returns
    -------
    list of Portfolio
        The fund, then the managed portfolio.
    """
    return read_portfolios(PATH_401)


@pytest.fixture
def cls_portfolio_50() -> Portfolio:
    """Return the only portfolio of the synthetic 5.0 file.

    Returns
    -------
    Portfolio
        The fund statement.
    """
    (cls_portfolio,) = read_portfolios(PATH_50)
    return cls_portfolio


@pytest.fixture
def df_positions() -> pd.DataFrame:
    """Return the positions frame of both synthetic files.

    Returns
    -------
    pandas.DataFrame
        Five 4.01 fund positions, one 4.01 portfolio position and two 5.0 positions.
    """
    return positions_frame([*read_portfolios(PATH_401), *read_portfolios(PATH_50)])


def test_read_401_fundo_and_carteira_become_portfolios_in_file_order(
    list_portfolios_401: list[Portfolio],
) -> None:
    """Both ``fundo`` and ``carteira`` become portfolios, in file order.

    Parameters
    ----------
    list_portfolios_401 : list of Portfolio
        Portfolios of the 4.01 file.
    """
    assert [(p.tipo_carteira, p.cnpj) for p in list_portfolios_401] == [
        ("fundo", "11222333000181"),
        ("carteira", "12345678909"),
    ]


@pytest.mark.parametrize(
    ("str_attr", "obj_expected"),
    [
        ("versao", "4.01"),
        ("data_posicao", date(2026, 12, 3)),
        ("patrimonio_liquido", Decimal("1234567.89")),
        ("valor_cota", Decimal("1.234567890")),
        ("cnpj_gestor", "33444555000163"),
        ("cnpj_administrador", "22333444000172"),
    ],
)
def test_read_401_header_field_is_typed_exactly(
    list_portfolios_401: list[Portfolio], *, str_attr: str, obj_expected: object
) -> None:
    """Header dates and amounts are typed exactly.

    Parameters
    ----------
    list_portfolios_401 : list of Portfolio
        Portfolios of the 4.01 file.
    str_attr : str
        Portfolio attribute.
    obj_expected : object
        Expected value.
    """
    assert getattr(list_portfolios_401[0], str_attr) == obj_expected


def test_read_401_non_position_blocks_are_skipped(list_portfolios_401: list[Portfolio]) -> None:
    """``despesas`` and ``provisao`` are not positions.

    Parameters
    ----------
    list_portfolios_401 : list of Portfolio
        Portfolios of the 4.01 file.
    """
    assert [p.bloco for p in list_portfolios_401[0].posicoes] == [
        "titpublico",
        "cotas",
        "futuros",
        "swap",
        "caixa",
    ]


@pytest.mark.parametrize(
    ("str_bloco", "str_attr", "obj_expected"),
    [
        ("titpublico", "tipo", "GOVE"),
        ("titpublico", "codigo", "210100"),
        ("titpublico", "quantidade", Decimal("31")),
        ("titpublico", "valor", Decimal("620000.00")),
        ("titpublico", "vencimento", date(2028, 9, 1)),
        ("cotas", "tipo", "SHAR"),
        ("cotas", "cnpj", "55666777000145"),
        ("cotas", "valor", Decimal("201.000000000000000000")),
        ("futuros", "tipo", "FUTU"),
        ("futuros", "codigo", "DOLF27"),
        ("futuros", "lado", "V"),
        ("swap", "valor", Decimal("-250000.50")),
        ("swap", "vencimento", date(2033, 1, 3)),
        ("swap", "cnpj", "77888999000127"),
    ],
)
def test_read_401_block_maps_onto_the_common_model(
    str_bloco: str, *, str_attr: str, obj_expected: object
) -> None:
    """Each block maps its own fields onto the common model.

    Parameters
    ----------
    str_bloco : str
        4.01 block name.
    str_attr : str
        Position attribute.
    obj_expected : object
        Expected value.
    """
    assert getattr(_position_401(str_bloco), str_attr) == obj_expected


def test_read_401_raw_fields_keep_the_hedge_flag() -> None:
    """Fields the model does not normalise stay available in ``campos``."""
    assert _position_401("futuros").campos["hedge"] == "S"


def test_read_401_only_derivative_blocks_are_derivatives(
    list_portfolios_401: list[Portfolio],
) -> None:
    """Only futures, options, swaps and forwards are derivatives.

    Parameters
    ----------
    list_portfolios_401 : list of Portfolio
        Portfolios of the 4.01 file.
    """
    assert [p.bloco for p in list_portfolios_401[0].posicoes if p.is_derivativo] == [
        "futuros",
        "swap",
    ]


@pytest.mark.parametrize(
    ("str_attr", "obj_expected"),
    [
        ("versao", "5.0"),
        ("tipo_carteira", None),
        ("cnpj", "11222333000181"),
        ("nome", "FUNDO SINTETICO PREV FIM"),
        ("data_posicao", date(2026, 12, 3)),
        ("patrimonio_liquido", Decimal("1234567.89")),
        ("valor_cota", Decimal("1234.56789")),
    ],
)
def test_read_50_header_maps_to_portfolio_fields(
    cls_portfolio_50: Portfolio, *, str_attr: str, obj_expected: object
) -> None:
    """The 5.0 statement header maps to the same portfolio fields.

    Parameters
    ----------
    cls_portfolio_50 : Portfolio
        The 5.0 fund statement.
    str_attr : str
        Portfolio attribute.
    obj_expected : object
        Expected value.
    """
    assert getattr(cls_portfolio_50, str_attr) == obj_expected


@pytest.mark.parametrize(
    ("int_index", "str_attr", "obj_expected"),
    [
        (0, "tipo", "SHAR"),
        (0, "cnpj", "55666777000145"),
        (0, "codigo", "55666777000145"),
        (0, "valor", Decimal("201.00")),
        (0, "is_derivativo", False),
        (1, "tipo", "FUTU"),
        (1, "codigo", "DOLF27"),
        (1, "lado", "V"),
        (1, "valor", Decimal("-1500.00")),
        (1, "vencimento", date(2027, 1, 4)),
        (1, "is_derivativo", True),
    ],
)
def test_read_50_position_maps_onto_the_common_model(
    cls_portfolio_50: Portfolio, *, int_index: int, str_attr: str, obj_expected: object
) -> None:
    """Level-1 type, code priority, side and signed value come from the 5.0 tree.

    Parameters
    ----------
    cls_portfolio_50 : Portfolio
        The 5.0 fund statement.
    int_index : int
        Position index in the statement.
    str_attr : str
        Position attribute.
    obj_expected : object
        Expected value.
    """
    assert getattr(cls_portfolio_50.posicoes[int_index], str_attr) == obj_expected


def test_read_50_other_ids_are_kept_by_type(cls_portfolio_50: Portfolio) -> None:
    """Each ``OthrId`` is kept in ``campos`` under its type.

    Parameters
    ----------
    cls_portfolio_50 : Portfolio
        The 5.0 fund statement.
    """
    assert cls_portfolio_50.posicoes[1].campos["OthrId:BVMF"] == "DOL"


@pytest.mark.parametrize("path_file", [PATH_401, PATH_50])
@pytest.mark.parametrize(
    "fn_source",
    [
        str,
        lambda path: path,
        lambda path: path.read_bytes(),
        lambda path: BytesIO(path.read_bytes()),
    ],
    ids=["str", "path", "bytes", "binary-stream"],
)
def test_read_portfolios_every_source_type_reads_the_same(
    path_file: Path, *, fn_source: Callable[[Path], object]
) -> None:
    """``str``, ``Path``, ``bytes`` and a binary stream give the same portfolios.

    Parameters
    ----------
    path_file : pathlib.Path
        Synthetic file.
    fn_source : Callable
        Turns the path into the source type under test.
    """
    assert read_portfolios(fn_source(path_file)) == read_portfolios(path_file)


def test_positions_frame_one_row_per_position(df_positions: pd.DataFrame) -> None:
    """The frame has one row per position of every portfolio.

    Parameters
    ----------
    df_positions : pandas.DataFrame
        Frame of both synthetic files.
    """
    assert len(df_positions) == 5 + 1 + 2


def test_positions_frame_derivative_flag_is_bool(df_positions: pd.DataFrame) -> None:
    """``is_derivativo`` is a real boolean column.

    Parameters
    ----------
    df_positions : pandas.DataFrame
        Frame of both synthetic files.
    """
    assert df_positions["is_derivativo"].dtype == bool


def test_positions_frame_counts_three_derivatives(df_positions: pd.DataFrame) -> None:
    """The 4.01 future and swap and the 5.0 future are flagged.

    Parameters
    ----------
    df_positions : pandas.DataFrame
        Frame of both synthetic files.
    """
    assert int(df_positions["is_derivativo"].sum()) == 3


def test_positions_frame_amounts_stay_decimal(df_positions: pd.DataFrame) -> None:
    """Amounts keep their exact ``Decimal`` type in the frame.

    Parameters
    ----------
    df_positions : pandas.DataFrame
        Frame of both synthetic files.
    """
    assert isinstance(df_positions.loc[0, "valor"], Decimal)


def test_positions_frame_leaves_raw_fields_out(df_positions: pd.DataFrame) -> None:
    """The raw ``campos`` stay on the model, out of the frame.

    Parameters
    ----------
    df_positions : pandas.DataFrame
        Frame of both synthetic files.
    """
    assert "campos" not in df_positions.columns


def test_read_positions_equals_frame_of_portfolios() -> None:
    """``read_positions`` equals ``positions_frame(read_portfolios(...))``."""
    assert read_positions(PATH_50).equals(positions_frame(read_portfolios(PATH_50)))


def test_read_portfolios_unknown_root_is_rejected() -> None:
    """An XML that is neither layout fails loudly."""
    with pytest.raises(ValueError, match="is not an ANBIMA position file"):
        read_portfolios(b"<outra><coisa/></outra>")


def test_read_portfolios_invalid_number_names_the_field() -> None:
    """A malformed amount raises instead of becoming a silent blank."""
    bytes_xml = PATH_401.read_bytes().replace(b"<patliq>1234567.89", b"<patliq>12,5")
    with pytest.raises(ValueError, match="patliq"):
        read_portfolios(bytes_xml)


_XSD_401 = """<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="arquivoposicao_4_01"><xs:complexType>
    <xs:choice minOccurs="0" maxOccurs="unbounded">
      <xs:element name="fundo" type="xs:anyType"/>
      <xs:element name="carteira" type="xs:anyType"/>
    </xs:choice>
  </xs:complexType></xs:element>
</xs:schema>"""


def test_read_portfolios_validate_needs_schema_dir() -> None:
    """``validate=True`` without a schema folder fails before reading anything."""
    with pytest.raises(ValueError, match="schema_dir"):
        read_portfolios(PATH_401, validate=True)


def test_read_portfolios_validate_accepts_a_conforming_file(tmp_path: Path) -> None:
    """A conforming file reads exactly as without validation."""
    pytest.importorskip("lxml")
    (tmp_path / "sPosicao_401.xsd").write_text(_XSD_401)
    assert read_portfolios(PATH_401, validate=True, schema_dir=tmp_path) == read_portfolios(
        PATH_401
    )


def test_read_portfolios_validate_names_element_and_line(tmp_path: Path) -> None:
    """A nonconforming file raises with the element and the line."""
    pytest.importorskip("lxml")
    (tmp_path / "sPosicao_401.xsd").write_text(_XSD_401)
    bytes_end = b"</arquivoposicao_4_01>"
    bytes_bad = PATH_401.read_bytes().replace(bytes_end, b"<bogus/>" + bytes_end)
    with pytest.raises(ValueError, match=r"line \d+: .*bogus"):
        read_portfolios(bytes_bad, validate=True, schema_dir=str(tmp_path))


def test_read_portfolios_validate_names_a_missing_schema(tmp_path: Path) -> None:
    """A schema missing from ``schema_dir`` raises a ValueError that names the file."""
    pytest.importorskip("lxml")
    with pytest.raises(ValueError, match="sPosicao_401.xsd"):
        read_portfolios(PATH_401, validate=True, schema_dir=tmp_path)


def test_read_positions_validates_when_asked(tmp_path: Path) -> None:
    """``read_positions`` forwards ``validate`` and ``schema_dir`` to the reader."""
    pytest.importorskip("lxml")
    with pytest.raises(ValueError, match="sPosicao_401.xsd"):
        read_positions(PATH_401, validate=True, schema_dir=tmp_path)


def test_read_portfolios_validate_wraps_an_lxml_parse_error(tmp_path: Path) -> None:
    """A document lxml cannot parse, though defusedxml accepted it, raises ValueError."""
    pytest.importorskip("lxml")
    (tmp_path / "sPosicao_401.xsd").write_text(_XSD_401)
    bytes_deep = (
        b"<arquivoposicao_4_01>" + b"<x>" * 300 + b"</x>" * 300 + b"</arquivoposicao_4_01>"
    )
    with pytest.raises(ValueError, match="cannot load the document"):
        read_portfolios(bytes_deep, validate=True, schema_dir=tmp_path)


PATH_401_BLOCKS = PATH_DATA / "posicao_401_blocos.xml"


def _by_block(bytes_xml: bytes) -> dict[str, Position]:
    """Return the 4.01 positions keyed by block name.

    Parameters
    ----------
    bytes_xml : bytes
        A 4.01 document.

    Returns
    -------
    dict[str, Position]
        Positions by block.
    """
    return {p.bloco: p for p in read_portfolios(bytes_xml)[0].posicoes}


def _read_with_warnings(bytes_xml: bytes, *, str_block: str) -> tuple[Position, list[str]]:
    """Read one 4.01 block, recording the ``UserWarning`` texts the read emits.

    Parameters
    ----------
    bytes_xml : bytes
        A 4.01 document.
    str_block : str
        Block to return.

    Returns
    -------
    tuple of (Position, list of str)
        The position and the warning messages.
    """
    with warnings.catch_warnings(record=True) as list_record:
        warnings.simplefilter("always")
        cls_position = _by_block(bytes_xml)[str_block]
    return cls_position, [
        str(cls_warning.message)
        for cls_warning in list_record
        if issubclass(cls_warning.category, UserWarning)
    ]


def _future_xml(*, str_total: str, str_classe: str) -> bytes:
    """Return the 4.01 fixture with the future's ``vltotalpos`` and ``classeoperacao`` set.

    Parameters
    ----------
    str_total : str
        New ``vltotalpos``.
    str_classe : str
        New ``classeoperacao`` text (may be empty).

    Returns
    -------
    bytes
        The edited document.
    """
    return (
        PATH_401.read_bytes()
        .replace(b"<vltotalpos>-2750000.00<", f"<vltotalpos>{str_total}<".encode(), 1)
        .replace(b"<classeoperacao>V<", f"<classeoperacao>{str_classe}<".encode(), 1)
    )


def _option_xml(*, str_quantidade: str, str_classe: str) -> bytes:
    """Return the 4.01 blocks fixture with the ``opcoesderiv`` option given a strike and side.

    The edit is confined to the ``opcoesderiv`` block, so it cannot land in another one.

    Parameters
    ----------
    str_quantidade : str
        New ``quantidade`` of the option.
    str_classe : str
        ``classeoperacao`` text to add (may be empty).

    Returns
    -------
    bytes
        The edited document.
    """
    bytes_head, bytes_rest = PATH_401_BLOCKS.read_bytes().split(b"<opcoesderiv>", 1)
    bytes_block, bytes_tail = bytes_rest.split(b"</opcoesderiv>", 1)
    bytes_block = bytes_block.replace(
        b"<quantidade>5.000000000</quantidade>",
        f"<quantidade>{str_quantidade}</quantidade><precoexercicio>12.50</precoexercicio>"
        f"<classeoperacao>{str_classe}</classeoperacao>".encode(),
        1,
    )
    return bytes_head + b"<opcoesderiv>" + bytes_block + b"</opcoesderiv>" + bytes_tail


def test_exposicao_401_future_is_the_reported_notional() -> None:
    """A 4.01 future's exposure is ``vltotalpos``, signed."""
    assert _by_block(PATH_401.read_bytes())["futuros"].exposicao == Decimal("-2750000.00")


@pytest.mark.parametrize(
    ("str_total", "str_lado", "str_expected"),
    [
        ("2750000.00", "V", "-2750000.00"),
        ("2750000.00", "C", "2750000.00"),
        ("-2750000.00", "V", "-2750000.00"),
        ("-2750000.00", "C", "2750000.00"),
    ],
)
def test_exposicao_401_future_is_signed_by_lado(
    *, str_total: str, str_lado: str, str_expected: str
) -> None:
    """The sign comes from ``classeoperacao``, whatever sign ``vltotalpos`` was written with.

    Parameters
    ----------
    str_total : str
        ``vltotalpos`` as written.
    str_lado : str
        ``classeoperacao`` of the future.
    str_expected : str
        Expected ``exposicao``.
    """
    bytes_xml = (
        PATH_401.read_bytes()
        .replace(b"<vltotalpos>-2750000.00<", f"<vltotalpos>{str_total}<".encode())
        .replace(b"<classeoperacao>V<", f"<classeoperacao>{str_lado}<".encode())
    )
    assert _by_block(bytes_xml)["futuros"].exposicao == Decimal(str_expected)


@pytest.mark.parametrize(("str_lado", "str_expected"), [("V", "-2750000.01"), ("C", "2750000.01")])
def test_exposicao_401_future_sign_ignores_the_decimal_context(
    *, str_lado: str, str_expected: str
) -> None:
    """The signed notional keeps every digit under a narrow caller context.

    Parameters
    ----------
    str_lado : str
        ``classeoperacao`` of the future.
    str_expected : str
        Expected ``exposicao``, which needs 9 digits.
    """
    bytes_xml = (
        PATH_401.read_bytes()
        .replace(b"<vltotalpos>-2750000.00<", b"<vltotalpos>2750000.01<")
        .replace(b"<classeoperacao>V<", f"<classeoperacao>{str_lado}<".encode())
    )
    with localcontext() as ctx_decimal:
        ctx_decimal.prec = 6
        assert _by_block(bytes_xml)["futuros"].exposicao == Decimal(str_expected)


@pytest.mark.parametrize("str_total", ["2750000.00", "-2750000.00"])
def test_exposicao_401_future_with_unrecognised_lado_keeps_value_and_warns_once(
    *, str_total: str
) -> None:
    """An unrecognised side keeps ``vltotalpos`` as written (neither short nor long), once.

    Parameters
    ----------
    str_total : str
        ``vltotalpos`` as written; both signs, so a short and a long both differ from one.
    """
    cls_future, list_messages = _read_with_warnings(
        _future_xml(str_total=str_total, str_classe="X"), str_block="futuros"
    )
    assert (cls_future.exposicao, ["'X'" in str_message for str_message in list_messages]) == (
        Decimal(str_total),
        [True],
    )


def test_exposicao_401_unrecognised_lado_warning_names_the_position() -> None:
    """The message carries the block and the asset, so a batch read can be traced."""
    _, list_messages = _read_with_warnings(
        _future_xml(str_total="2750000.00", str_classe="X"), str_block="futuros"
    )
    assert [str_message.startswith("futuros DOL") for str_message in list_messages] == [True]


def test_exposicao_401_unrecognised_lado_warning_points_at_the_exposure_call() -> None:
    """The warning names the line that called the check, not the type checker's wrapper."""
    with warnings.catch_warnings(record=True) as list_record:
        warnings.simplefilter("always")
        _by_block(_future_xml(str_total="2750000.00", str_classe="X"))
    assert [
        linecache.getline(cls_warning.filename, cls_warning.lineno).strip()
        for cls_warning in list_record
        if "classeoperacao" in str(cls_warning.message)
    ] == ["_warn_side_missing(dict_campos, cls_position=cls_position)"]


@pytest.mark.parametrize("str_total", ["2750000.00", "-2750000.00"])
def test_exposicao_401_future_with_empty_lado_keeps_value_without_warning(
    *, str_total: str
) -> None:
    """A future with no side reads as written, with no warning.

    Parameters
    ----------
    str_total : str
        ``vltotalpos`` as written.
    """
    cls_future, list_messages = _read_with_warnings(
        _future_xml(str_total=str_total, str_classe=""), str_block="futuros"
    )
    assert (cls_future.exposicao, list_messages) == (Decimal(str_total), [])


@pytest.mark.parametrize(
    ("str_classe", "int_warnings"),
    [("D", 0), ("T", 1)],
)
def test_exposicao_401_loan_leg_codes_warn_only_when_no_side_resolves(
    *, str_classe: str, int_warnings: int
) -> None:
    """``D`` resolves to a held side and stays silent; an undecidable ``T`` warns.

    Parameters
    ----------
    str_classe : str
        ``classeoperacao`` of the future.
    int_warnings : int
        Expected number of warnings. The fixture's quantity is positive and its adjustment
        negative, so a borrower's side cannot be told.
    """
    _, list_messages = _read_with_warnings(
        _future_xml(str_total="2750000.00", str_classe=str_classe), str_block="futuros"
    )
    assert len(list_messages) == int_warnings


@pytest.mark.parametrize(
    ("str_quantidade", "str_expected"), [("5.000000000", "62.50"), ("-5.000000000", "-62.50")]
)
def test_exposicao_401_option_with_unrecognised_lado_keeps_value_and_warns_once(
    *, str_quantidade: str, str_expected: str
) -> None:
    """An option with an unrecognised side keeps quantity times strike as written, once.

    Parameters
    ----------
    str_quantidade : str
        Option quantity; both signs, so a short differs from the written value either way.
    str_expected : str
        Expected ``exposicao``.
    """
    cls_option, list_messages = _read_with_warnings(
        _option_xml(str_quantidade=str_quantidade, str_classe="X"), str_block="opcoesderiv"
    )
    assert (cls_option.exposicao, ["'X'" in str_message for str_message in list_messages]) == (
        Decimal(str_expected),
        [True],
    )


def test_exposicao_401_option_with_empty_lado_does_not_warn() -> None:
    """An option with no side reads as written, with no warning."""
    _, list_messages = _read_with_warnings(
        _option_xml(str_quantidade="5.000000000", str_classe=""), str_block="opcoesderiv"
    )
    assert list_messages == []


def test_exposicao_401_future_without_notional_does_not_warn_on_unrecognised_lado() -> None:
    """A future with no ``vltotalpos`` has no notional to mislead, so it stays silent."""
    bytes_xml = (
        PATH_401.read_bytes()
        .replace(b"<classeoperacao>V<", b"<classeoperacao>X<", 1)
        .replace(b"vltotalpos", b"vlxxxxxxxx")
    )
    _, list_messages = _read_with_warnings(bytes_xml, str_block="futuros")
    assert list_messages == []


def test_notional_ignores_the_callers_decimal_context() -> None:
    """The product keeps every digit under a narrow caller context."""
    with localcontext() as ctx_decimal:
        ctx_decimal.prec = 6
        decimal_notional = notional(
            (Decimal("1234567"), Decimal("1.234567"), Decimal(1)), str_lado="C"
        )
    assert decimal_notional == Decimal("1524155.677489")


def test_exposicao_401_future_without_notional_is_none() -> None:
    """No ``vltotalpos`` means no exposure, never a guess."""
    bytes_xml = PATH_401.read_bytes().replace(b"vltotalpos", b"vlxxxxxxxx")
    assert _by_block(bytes_xml)["futuros"].exposicao is None


def test_exposicao_401_option_is_quantity_times_strike() -> None:
    """An option's exposure is plain notional: quantity times ``precoexercicio``."""
    bytes_xml = PATH_401_BLOCKS.read_bytes().replace(
        b"<quantidade>5.000000000</quantidade>",
        b"<quantidade>5.000000000</quantidade><precoexercicio>12.50</precoexercicio>",
        1,
    )
    assert _by_block(bytes_xml)["opcoesderiv"].exposicao == Decimal("62.50")


def test_exposicao_401_option_without_strike_is_none() -> None:
    """An option the file gives no strike for has no exposure."""
    assert _by_block(PATH_401_BLOCKS.read_bytes())["opcoesderiv"].exposicao is None


@pytest.mark.parametrize("path_file", [PATH_401, PATH_401_BLOCKS, PATH_50])
def test_exposicao_401_other_classes_equal_valor(path_file: Path) -> None:
    """Every position that is not a future or an option has ``exposicao == valor``.

    Parameters
    ----------
    path_file : pathlib.Path
        Fixture to read, 4.01 or 5.0.
    """
    list_others = [
        cls_position
        for cls_position in read_portfolios(path_file)[0].posicoes
        if cls_position.tipo not in {"FUTU", "OPTN"}
    ]
    list_valor = [cls_position.valor for cls_position in list_others]
    bool_has_valor = any(decimal_valor is not None for decimal_valor in list_valor)
    list_exposicao = [cls_position.exposicao for cls_position in list_others]
    assert (bool_has_valor, list_exposicao) == (True, list_valor)


def _read_50_side(str_side: str | None) -> tuple[Position, list[str]]:
    """Read the synthetic 5.0 fund with its future's ``ShrtLngInd`` replaced, recording warnings.

    Parameters
    ----------
    str_side : str or None
        New ``ShrtLngInd`` text; ``None`` removes the element.

    Returns
    -------
    tuple of (Position, list of str)
        The future and the ``UserWarning`` texts the read emits.
    """
    str_old = "<doc:ShrtLngInd>SHOR</doc:ShrtLngInd>"
    str_new = "" if str_side is None else f"<doc:ShrtLngInd>{str_side}</doc:ShrtLngInd>"
    bytes_xml = PATH_50.read_text(encoding="utf-8").replace(str_old, str_new).encode()
    with warnings.catch_warnings(record=True) as list_record:
        warnings.simplefilter("always")
        list_positions = read_portfolios(bytes_xml)[0].posicoes
    return next(p for p in list_positions if p.tipo == "FUTU"), [
        str(cls_warning.message)
        for cls_warning in list_record
        if issubclass(cls_warning.category, UserWarning)
    ]


def test_side_50_unrecognised_shrtlngind_reads_as_none() -> None:
    """An unrecognised ``ShrtLngInd`` keeps the position with ``lado=None``."""
    cls_future, _ = _read_50_side("SHRT")
    assert cls_future.lado is None


def test_side_50_unrecognised_shrtlngind_warns_once_naming_the_code() -> None:
    """The warning is emitted once and names the unrecognised code."""
    _, list_messages = _read_50_side("SHRT")
    assert [("'SHRT'" in str_message) for str_message in list_messages] == [True]


def test_side_50_absent_shrtlngind_does_not_warn() -> None:
    """A position with no ``ShrtLngInd`` reads as before, with warnings as errors."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        cls_future, _ = _read_50_side(None)
    assert cls_future.lado is None


def test_side_50_recognised_shrtlngind_does_not_warn() -> None:
    """A recognised code reads its side and stays silent."""
    cls_future, list_messages = _read_50_side("SHOR")
    assert (cls_future.lado, list_messages) == ("V", [])
