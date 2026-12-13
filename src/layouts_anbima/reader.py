"""Public entry point: detect the position-file version, read it, and build the frame."""

from __future__ import annotations

from collections.abc import Iterable
from io import BufferedIOBase
from pathlib import Path

import pandas as pd

from layouts_anbima._internal.utils.anbima_50 import is_50, local_name, read_50
from layouts_anbima._internal.utils.anbima_401 import is_401, read_401
from layouts_anbima._internal.utils.anbima_reader import build_positions_frame, load_root
from layouts_anbima._internal.utils.typing import type_checker
from layouts_anbima.portfolio import Portfolio


Source = str | Path | bytes | BufferedIOBase

_TUPLE_LAYOUTS = ((is_401, read_401), (is_50, read_50))


@type_checker
def read_portfolios(source: Source) -> list[Portfolio]:
    """Read an ANBIMA position file, version 4.01 or 5.0, into portfolios.

    Parameters
    ----------
    source : Source
        A path (``str`` or ``pathlib.Path``), the file bytes or an open binary stream. The
        package reads only what it is given: fetching and storing files is the caller's job.

    Returns
    -------
    list of Portfolio
        One portfolio per fund or managed portfolio in the file.

    Raises
    ------
    ValueError
        When the XML is neither layout, or a field holds an invalid number or date.

    Examples
    --------
    >>> from layouts_anbima import read_portfolios
    >>> list_portfolios = read_portfolios("FD12345678000199_20261203.xml")  # doctest: +SKIP
    """
    element_root = load_root(Path(source) if isinstance(source, str) else source)
    fn_read = next((fn_read for fn_is, fn_read in _TUPLE_LAYOUTS if fn_is(element_root)), None)
    if fn_read is None:
        raise ValueError(
            f"root <{local_name(element_root.tag)}> is not an ANBIMA position file 4.01 or 5.0"
        )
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
def read_positions(source: Source) -> pd.DataFrame:
    """Read an ANBIMA position file straight into the positions frame.

    Parameters
    ----------
    source : Source
        As in :func:`read_portfolios`.

    Returns
    -------
    pandas.DataFrame
        ``positions_frame(read_portfolios(source))``.

    Raises
    ------
    ValueError
        As in :func:`read_portfolios`.
    """
    return positions_frame(read_portfolios(source))
