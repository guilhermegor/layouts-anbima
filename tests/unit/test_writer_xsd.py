"""The 5.0 writer against the XSDs ANBIMA's validator applies.

The schemas are vendored under ``tests/fixtures/xsd`` (see ``NOTICE.md``). The synthetic fixture is
always checked; ANBIMA's own example files are checked when they are placed under
``tests/fixtures/anbima_official/`` (see ``tests/fixtures/README.md``). The folder of the schemas
can be overridden with ``LAYOUTS_ANBIMA_XSD_DIR``.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from functools import cache
import os
from pathlib import Path

import pytest

from layouts_anbima import Position, read_portfolios, write_50


etree = pytest.importorskip("lxml.etree")

PATH_DATA = Path(__file__).parent / "data"
PATH_XSD = Path(
    os.environ.get("LAYOUTS_ANBIMA_XSD_DIR")
    or Path(__file__).resolve().parents[1] / "fixtures" / "xsd" / "50"
)
PATH_OFFICIAL = Path(__file__).resolve().parents[1] / "fixtures" / "anbima_official"
STR_SCHEMA = "SchemaPosicaoAtivos_v2.xsd"
LIST_OFFICIAL_50 = [
    "FC34271171000177_20250430_20250617153239_v5.xml",
    "CT12345678901_20250430_20250617170846_v500.xml",
]


@cache
def _schema() -> etree.XMLSchema:
    """Return the compiled 5.0 schema.

    Returns
    -------
    lxml.etree.XMLSchema
        The schema of ``SchemaPosicaoAtivos_v2.xsd``.
    """
    return etree.XMLSchema(etree.parse(str(PATH_XSD / STR_SCHEMA)))


def _errors(bytes_xml: bytes) -> list[str]:
    """Return the schema errors of a document, empty when it is valid.

    Parameters
    ----------
    bytes_xml : bytes
        The document.

    Returns
    -------
    list of str
        One ``path: message`` per error.
    """
    cls_schema = _schema()
    cls_schema.validate(etree.fromstring(bytes_xml))
    return [f"{cls_error.path}: {cls_error.message}" for cls_error in cls_schema.error_log]


def _priced(cls_position: Position) -> Position:
    """Give a position a price when the fixture has none: the schema makes ``PricDtls`` mandatory.

    Parameters
    ----------
    cls_position : Position
        A position read from the fixture.

    Returns
    -------
    Position
        The position, priced.
    """
    return replace(cls_position, preco_unitario=cls_position.preco_unitario or Decimal(1))


def test_write_50_of_the_synthetic_fund_validates_against_the_schema() -> None:
    """The output of the synthetic fixture, read then written, has no schema error."""
    (cls_fund,) = read_portfolios(PATH_DATA / "posicao_50_fundo.xml")
    cls_priced = replace(cls_fund, posicoes=tuple(map(_priced, cls_fund.posicoes)))
    assert _errors(write_50(cls_priced)) == []


@pytest.fixture(params=LIST_OFFICIAL_50)
def path_official(  # complexity-ok: skip when the unredistributable sample is absent
    request: pytest.FixtureRequest,
) -> Path:
    """Return one official 5.0 example, skipping when the file is absent.

    Parameters
    ----------
    request : pytest.FixtureRequest
        Carries the file name.

    Returns
    -------
    pathlib.Path
        The existing file.
    """
    path_file = PATH_OFFICIAL / request.param
    if not path_file.is_file():
        pytest.skip(f"{request.param} not present; see tests/fixtures/README.md")
    return path_file


def test_write_50_of_an_official_example_validates_against_the_schema(path_official: Path) -> None:
    """Reading ANBIMA's example then writing it gives a document the schema accepts.

    Parameters
    ----------
    path_official : pathlib.Path
        The official example.
    """
    (cls_portfolio,) = read_portfolios(path_official)
    assert _errors(write_50(cls_portfolio)) == []


def test_write_50_of_13_decimal_prices_validates_against_the_schema() -> None:
    """A unit price and a quota value of 13 decimals, the widest the schema allows, are valid."""
    (cls_fund,) = read_portfolios(PATH_DATA / "posicao_50_fundo.xml")
    decimal_wide = Decimal("1.1234567890123")
    cls_wide = replace(
        cls_fund,
        valor_cota=decimal_wide,
        posicoes=tuple(
            replace(cls_position, preco_unitario=decimal_wide)
            for cls_position in cls_fund.posicoes
        ),
    )
    assert _errors(write_50(cls_wide)) == []


@pytest.mark.parametrize(
    "decimal_wide",
    [
        Decimal("12345.1234567890123"),
        Decimal("130000.12345678901234"),
        Decimal("9999999999999.99999999999999"),
    ],
)
def test_write_50_of_prices_at_and_over_18_total_digits_validates_against_the_schema(
    *, decimal_wide: Decimal
) -> None:
    """A price at 18 digits, or over it and cut to fit, is valid; index-point futures included.

    Parameters
    ----------
    decimal_wide : decimal.Decimal
        Price and quota value written.
    """
    (cls_fund,) = read_portfolios(PATH_DATA / "posicao_50_fundo.xml")
    cls_wide = replace(
        cls_fund,
        valor_cota=decimal_wide,
        posicoes=tuple(
            replace(cls_position, preco_unitario=decimal_wide)
            for cls_position in cls_fund.posicoes
        ),
    )
    assert _errors(write_50(cls_wide)) == []
