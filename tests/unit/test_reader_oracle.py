"""Anti-tautology oracle: the reader against ANBIMA's own published example files.

The three example files come from ANBIMA's "Manual_Exemplos-Site_v2.zip" (see
``tests/fixtures/README.md``). They are not committed: ANBIMA publishes no licence that allows
redistribution, so the tests skip until the files are placed under
``tests/fixtures/anbima_official/``. The expected values below were counted from the XML with a
generic parser, never produced by the reader under test.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import hashlib
from pathlib import Path

import pytest

from layouts_anbima import Portfolio, read_portfolios


PATH_OFFICIAL = Path(__file__).resolve().parents[1] / "fixtures" / "anbima_official"

STR_FUND_50 = "FC34271171000177_20250430_20250617153239_v5.xml"
STR_PORTFOLIO_50 = "CT12345678901_20250430_20250617170846_v500.xml"
STR_PORTFOLIO_401 = (
    "CT12345678901_20250430_20250617195018_Carteira Administrada Fundacao Previdencia.xml"
)

DICT_SHA256 = {
    STR_FUND_50: "4b9c1cbbd33ab87e54505ccf429eb697a6efefd4b78ed93ae57aa4f14a33420b",
    STR_PORTFOLIO_50: "8de05f47fa35ba1c3389cdc315924c22ac7d1e80c0036db87d4de134cd5e68c2",
    STR_PORTFOLIO_401: "26e9399e07208e06d3e73e308335e03896032f4e5c5a07875bcb35a0e5c30081",
}


def _require(
    str_name: str,
) -> Path:  # complexity-ok: skip when the unredistributable sample is absent
    """Return one official example path, skipping the test when the file is absent.

    Parameters
    ----------
    str_name : str
        File name under ``tests/fixtures/anbima_official``.

    Returns
    -------
    pathlib.Path
        The existing file.
    """
    path_file = PATH_OFFICIAL / str_name
    if not path_file.is_file():
        pytest.skip(f"{str_name} not present; see tests/fixtures/README.md")
    return path_file


@pytest.fixture(params=sorted(DICT_SHA256))
def path_official(request: pytest.FixtureRequest) -> Path:
    """Return one official example file, skipping when it is absent.

    Parameters
    ----------
    request : pytest.FixtureRequest
        Carries the file name.

    Returns
    -------
    pathlib.Path
        The pinned file.
    """
    return _require(request.param)


def _portfolio(str_name: str) -> Portfolio:
    """Read the only portfolio of one official example, skipping when it is absent.

    Parameters
    ----------
    str_name : str
        File name under ``tests/fixtures/anbima_official``.

    Returns
    -------
    Portfolio
        The single portfolio of the file.
    """
    path_file = _require(str_name)
    (cls_portfolio,) = read_portfolios(path_file)
    return cls_portfolio


def test_official_example_is_the_published_file(path_official: Path) -> None:
    """The file on disk is byte-identical to the one ANBIMA published.

    Parameters
    ----------
    path_official : pathlib.Path
        An official example file.
    """
    assert (
        hashlib.sha256(path_official.read_bytes()).hexdigest() == DICT_SHA256[path_official.name]
    )


@pytest.mark.parametrize(
    ("str_name", "int_expected"),
    [(STR_FUND_50, 24), (STR_PORTFOLIO_50, 24), (STR_PORTFOLIO_401, 23)],
)
def test_official_example_position_count_matches_the_file(
    *, str_name: str, int_expected: int
) -> None:
    """One position per ``BalForSubAcct`` (5.0) or per asset block after ``header`` (4.01).

    Parameters
    ----------
    str_name : str
        Example file name.
    int_expected : int
        Count taken from the XML itself.
    """
    assert len(_portfolio(str_name).posicoes) == int_expected


@pytest.mark.parametrize(
    ("str_name", "str_attr", "obj_expected"),
    [
        (STR_FUND_50, "versao", "5.0"),
        (STR_FUND_50, "cnpj", "34271171000177"),
        (STR_FUND_50, "nome", "Fundo Teste ANBIMA Multimercado"),
        (STR_FUND_50, "data_posicao", date(2025, 4, 30)),
        (STR_PORTFOLIO_50, "nome", "Carteira Administrada Fundacao Previdencia"),
        (STR_PORTFOLIO_50, "tipo_carteira", "carteira"),
        (STR_PORTFOLIO_50, "cnpj", "34271171000177"),
        (STR_PORTFOLIO_50, "data_posicao", date(2025, 4, 30)),
        (STR_PORTFOLIO_401, "versao", "4.01"),
        (STR_PORTFOLIO_401, "tipo_carteira", "carteira"),
        (STR_PORTFOLIO_401, "cnpj", "34271171000177"),
        (STR_PORTFOLIO_401, "data_posicao", date(2025, 4, 30)),
        (STR_PORTFOLIO_401, "patrimonio_liquido", Decimal("0.00")),
    ],
)
def test_official_example_header_matches_the_file(
    *, str_name: str, str_attr: str, obj_expected: object
) -> None:
    """Header fields equal the literal text of the file's header.

    Parameters
    ----------
    str_name : str
        Example file name.
    str_attr : str
        Portfolio attribute.
    obj_expected : object
        Value read by eye from the XML header.
    """
    assert getattr(_portfolio(str_name), str_attr) == obj_expected
