"""Seam owning the public reader's vendors: ``defusedxml`` parsing and the ``pandas`` frame.

Parsing goes through :mod:`defusedxml`, never bare :mod:`xml.etree.ElementTree`, because a
position file is an external input (entity expansion, external entity resolution).
"""

from __future__ import annotations

from collections.abc import Generator, Iterable
from contextlib import contextmanager
from dataclasses import fields
from io import BufferedIOBase
from pathlib import Path
from types import ModuleType
from xml.etree.ElementTree import Element  # noqa: S405 -- annotation only; parsing uses defusedxml

from defusedxml.ElementTree import fromstring, parse
import pandas as pd

from layouts_anbima._internal.utils.typing import type_checker
from layouts_anbima.portfolio import Portfolio
from layouts_anbima.position import Position


TUPLE_PORTFOLIO_COLUMNS = (
    "versao",
    "tipo_carteira",
    "cnpj_carteira",
    "nome_carteira",
    "data_posicao",
    "patrimonio_liquido",
)
TUPLE_POSITION_COLUMNS = (
    *(cls_field.name for cls_field in fields(Position) if cls_field.name != "campos"),
    "is_derivativo",
)


@type_checker
def load_root(source: Path | bytes | BufferedIOBase) -> Element:
    """Parse an XML document into its root element.

    Parameters
    ----------
    source : pathlib.Path, bytes or io.BufferedIOBase
        A file path, the document bytes or an open binary stream.

    Returns
    -------
    xml.etree.ElementTree.Element
        The document root.
    """
    if isinstance(source, bytes):
        return fromstring(source)
    return parse(source).getroot()


@type_checker
def read_source_bytes(source: str | Path | bytes | BufferedIOBase) -> bytes:
    """Return the document bytes, whatever form the source takes.

    Parameters
    ----------
    source : str, pathlib.Path, bytes or io.BufferedIOBase
        A file path, the document bytes or an open binary stream.

    Returns
    -------
    bytes
        The whole document.
    """
    if isinstance(source, bytes):
        return source
    return source.read() if isinstance(source, BufferedIOBase) else Path(source).read_bytes()


@type_checker
def _load_etree() -> ModuleType:
    """Import ``lxml.etree``, the optional ``xsd`` extra.

    Returns
    -------
    ModuleType
        ``lxml.etree``.

    Raises
    ------
    ImportError
        When the extra is not installed.
    """
    try:
        from lxml import etree  # type: ignore[import-untyped]  # noqa: PLC0415
    except ImportError as err:
        raise ImportError("validate=True needs lxml: pip install 'layouts-anbima[xsd]'") from err
    return etree


@contextmanager
@type_checker
def _lxml_errors(*, etree: ModuleType, str_what: str) -> Generator[None]:
    """Turn an ``lxml`` or ``OSError`` failure into a ``ValueError`` that names what failed.

    Parameters
    ----------
    etree : types.ModuleType
        The ``lxml.etree`` module.
    str_what : str
        What was being loaded, for example ``the XSD <path>``.

    Yields
    ------
    None
        Control, while the schema is loaded.

    Raises
    ------
    ValueError
        When ``lxml`` cannot read or parse what is being loaded.
    """
    try:
        yield
    except (OSError, etree.LxmlError) as err:
        raise ValueError(f"cannot load {str_what}: {err}") from err


@type_checker
def validate_xml(bytes_xml: bytes, *, path_schema: Path) -> None:
    """Validate a document against an XSD, with ``lxml`` and no entity or network access.

    Call this only after :func:`load_root` accepted the same bytes: ``defusedxml`` has already
    rejected entity declarations. It still accepts a bare DTD, so the parser here is the guard
    for that case: it loads no DTD and resolves neither entities nor network locations.

    Parameters
    ----------
    bytes_xml : bytes
        The document.
    path_schema : pathlib.Path
        The entry XSD; schemas it imports are read from disk beside it.

    Raises
    ------
    ValueError
        When the document does not conform, or the schema, one it imports or the document cannot
        be read by ``lxml``; the message names what failed or lists each error with its line.
    """
    etree = _load_etree()
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    with _lxml_errors(etree=etree, str_what=f"the XSD {path_schema}"):
        schema = etree.XMLSchema(etree.parse(str(path_schema), parser))
    with _lxml_errors(etree=etree, str_what="the document for XSD validation"):
        element_doc = etree.fromstring(bytes_xml, parser)
    if not schema.validate(element_doc):
        list_errors = [f"line {err.line}: {err.message}" for err in schema.error_log]
        raise ValueError("XSD validation failed:\n" + "\n".join(list_errors))


@type_checker
def build_positions_frame(list_portfolios: Iterable[Portfolio]) -> pd.DataFrame:
    """Flatten portfolios into one row per position.

    Parameters
    ----------
    list_portfolios : iterable of Portfolio
        Portfolios from one or many files.

    Returns
    -------
    pandas.DataFrame
        ``TUPLE_PORTFOLIO_COLUMNS`` followed by ``TUPLE_POSITION_COLUMNS``. Amounts are
        ``Decimal`` (``object`` dtype), dates are ``datetime.date``, ``is_derivativo`` is
        ``bool``. The raw ``campos`` stay on the model, out of the frame.
    """
    list_records = [
        _position_record(cls_portfolio, cls_position=cls_position)
        for cls_portfolio in list_portfolios
        for cls_position in cls_portfolio.posicoes
    ]
    df_positions = pd.DataFrame.from_records(
        list_records, columns=[*TUPLE_PORTFOLIO_COLUMNS, *TUPLE_POSITION_COLUMNS]
    )
    return df_positions.astype({"is_derivativo": "bool"})


@type_checker
def _position_record(cls_portfolio: Portfolio, *, cls_position: Position) -> dict[str, object]:
    """Return one frame row: the portfolio columns, then the position columns.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The position's portfolio.
    cls_position : Position
        The position.

    Returns
    -------
    dict[str, object]
        Column value by column name.
    """
    return {
        "versao": cls_portfolio.versao,
        "tipo_carteira": cls_portfolio.tipo_carteira,
        "cnpj_carteira": cls_portfolio.cnpj,
        "nome_carteira": cls_portfolio.nome,
        "data_posicao": cls_portfolio.data_posicao,
        "patrimonio_liquido": cls_portfolio.patrimonio_liquido,
        **{str_col: getattr(cls_position, str_col) for str_col in TUPLE_POSITION_COLUMNS},
    }
