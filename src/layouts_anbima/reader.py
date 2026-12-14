"""Public entry point: detect the position-file version, read it, and build the frame."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from io import BufferedIOBase
from pathlib import Path
from xml.etree.ElementTree import Element  # noqa: S405 -- annotation only

import pandas as pd

from layouts_anbima._internal.utils.anbima_50 import is_50, local_name, read_50
from layouts_anbima._internal.utils.anbima_401 import is_401, read_401
from layouts_anbima._internal.utils.anbima_reader import (
    build_positions_frame,
    load_root,
    read_source_bytes,
    validate_xml,
)
from layouts_anbima._internal.utils.typing import type_checker
from layouts_anbima.portfolio import Portfolio


Source = str | Path | bytes | BufferedIOBase

_TUPLE_LAYOUTS = (
    (is_401, read_401, "sPosicao_401.xsd"),
    (is_50, read_50, "SchemaPosicaoAtivos_v2.xsd"),
)


@type_checker
def read_portfolios(
    source: Source, *, validate: bool = False, schema_dir: str | Path | None = None
) -> list[Portfolio]:
    """Read an ANBIMA position file, version 4.01 or 5.0, into portfolios.

    Parameters
    ----------
    source : Source
        A path (``str`` or ``pathlib.Path``), the file bytes or an open binary stream. The
        package reads only what it is given: fetching and storing files is the caller's job.
    validate : bool
        Validate the file against the official ANBIMA XSD before reading it (default
        ``False``). Needs the
        ``xsd`` extra (``lxml``) and ``schema_dir``.
    schema_dir : str or pathlib.Path, optional
        Folder holding the XSDs downloaded from ANBIMA: ``sPosicao_401.xsd`` for 4.01, and
        ``SchemaPosicaoAtivos_v2.xsd`` (root ``GalgoAssBalStmt``) with the schemas it imports
        for 5.0. They are not shipped
        with the package. Required when ``validate`` is true.

    Returns
    -------
    list of Portfolio
        One portfolio per fund or managed portfolio in the file.

    Raises
    ------
    ValueError
        When the XML is neither layout, a field holds an invalid number or date, the file
        fails XSD validation (the message lists each error with its line), the XSD cannot be
        loaded (the message names the file), or ``validate`` is true without ``schema_dir``.
    ImportError
        When ``validate`` is true and ``lxml`` is not installed.

    Examples
    --------
    >>> from layouts_anbima import read_portfolios
    >>> list_portfolios = read_portfolios("FD12345678000199_20261203.xml")  # doctest: +SKIP
    """
    if validate:
        return _read_validated(source, schema_dir=schema_dir)
    element_root = load_root(Path(source) if isinstance(source, str) else source)
    return _layout(element_root)[1](element_root)


@type_checker
def _layout(
    element_root: Element,
) -> tuple[Callable[[Element], bool], Callable[[Element], list[Portfolio]], str]:
    """Return the ``(is, read, xsd name)`` triple of the layout the root belongs to."""
    layout = next((tup for tup in _TUPLE_LAYOUTS if tup[0](element_root)), None)
    if layout is None:
        raise ValueError(
            f"root <{local_name(element_root.tag)}> is not an ANBIMA position file 4.01 or 5.0"
        )
    return layout


@type_checker
def _read_validated(source: Source, *, schema_dir: str | Path | None) -> list[Portfolio]:
    """Read ``source`` after validating its bytes against the matching ANBIMA XSD."""
    if schema_dir is None:
        raise ValueError("validate=True needs schema_dir, the folder with the ANBIMA XSDs")
    bytes_xml = read_source_bytes(source)
    element_root = load_root(bytes_xml)
    _, fn_read, name_schema = _layout(element_root)
    validate_xml(bytes_xml, path_schema=Path(schema_dir) / name_schema)
    return fn_read(element_root)


@type_checker
def positions_frame(list_portfolios: Iterable[Portfolio]) -> pd.DataFrame:
    """Flatten portfolios into one row per position.

    Parameters
    ----------
    list_portfolios : iterable of Portfolio
        Output of :func:`read_portfolios`, from one or many files.

    Returns
    -------
    pandas.DataFrame
        Portfolio columns (``versao``, ``tipo_carteira``, ``cnpj_carteira``,
        ``nome_carteira``, ``data_posicao``, ``patrimonio_liquido``), then the
        :class:`Position` fields and ``is_derivativo``. Amounts are ``Decimal``, dates are
        ``datetime.date``, ``is_derivativo`` is ``bool``. The raw ``campos`` stay on the
        model, out of the frame.
    """
    return build_positions_frame(list_portfolios)


@type_checker
def read_positions(
    source: Source, *, validate: bool = False, schema_dir: str | Path | None = None
) -> pd.DataFrame:
    """Read an ANBIMA position file straight into the positions frame.

    Parameters
    ----------
    source : Source
        As in :func:`read_portfolios`.
    validate : bool
        As in :func:`read_portfolios`.
    schema_dir : str or pathlib.Path, optional
        As in :func:`read_portfolios`.

    Returns
    -------
    pandas.DataFrame
        ``positions_frame(read_portfolios(source, ...))``.

    Raises
    ------
    ValueError
        As in :func:`read_portfolios`.
    """
    return positions_frame(read_portfolios(source, validate=validate, schema_dir=schema_dir))
