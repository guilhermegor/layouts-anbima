"""Public entry point: write a portfolio back out as an ANBIMA position file."""

from __future__ import annotations

from xml.etree.ElementTree import tostring  # noqa: S405 -- serialising only; parsing is defusedxml

from layouts_anbima._internal.utils.anbima_50_writer import build_50_root
from layouts_anbima._internal.utils.anbima_401 import build_401_root
from layouts_anbima._internal.utils.typing import type_checker
from layouts_anbima.portfolio import Portfolio


@type_checker
def write_401(cls_portfolio: Portfolio) -> bytes:
    """Write a portfolio as an ANBIMA position file 4.01 (``arquivoposicao_4_01``).

    The header comes from the portfolio, and each position becomes its ``bloco`` element. The
    raw ``Position.campos`` are written as they are, and the normalised fields fill the ones
    ``campos`` lacks, through the mapping the reader uses. ``Decimal`` values are written in
    plain notation and dates as ``YYYYMMDD``.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio to write: a fund or a managed portfolio, with 4.01 blocks.

    Returns
    -------
    bytes
        The UTF-8 XML document, holding that one portfolio.

    Raises
    ------
    ValueError
        When ``tipo_carteira`` is neither ``fundo`` nor ``carteira``, a position's ``bloco``
        is not a 4.01 block (for example one read from a 5.0 file), or ``cotas_adicionais`` is
        not empty.

    Examples
    --------
    >>> from layouts_anbima import read_portfolios, write_401
    >>> (cls_fundo,) = read_portfolios("FD12345678000199_20261203.xml")  # doctest: +SKIP
    >>> bytes_xml = write_401(cls_fundo)  # doctest: +SKIP
    """
    if cls_portfolio.cotas_adicionais:
        raise ValueError("write_401 has no place for cotas_adicionais; they would be dropped")
    return tostring(build_401_root(cls_portfolio), encoding="UTF-8", xml_declaration=True)


@type_checker
def write_50(cls_portfolio: Portfolio) -> bytes:
    """Write a portfolio as an ANBIMA position file 5.0 (ISO 20022 ``semt.003.001.04``).

    The statement is wrapped in the ``head.001.001.01`` business application header, filled from
    the portfolio, with one ``BalForSubAcct`` per position. ``lado`` becomes ``ShrtLngInd``
    (``C`` is ``LONG``, ``V`` is ``SHOR``) and ``valor`` is written as its absolute value in
    ``HldgVal/Amt``, with ``Sgn`` ``false`` when ``valor`` is negative. The raw
    ``Position.campos`` of a position read from a 5.0 file are written as they are, and the
    normalised fields fill what ``campos`` lacks. A position from a 4.01 file is written from
    its normalised fields alone.

    Parameters
    ----------
    cls_portfolio : Portfolio
        The portfolio to write.

    Returns
    -------
    bytes
        The UTF-8 XML document, holding that one portfolio.

    Raises
    ------
    ValueError
        When a position's ``lado`` is ``D`` (4.01 only), a ``Decimal`` is not finite, or
        ``cotas_adicionais`` is not empty.

    Examples
    --------
    >>> from layouts_anbima import read_portfolios, write_50
    >>> (cls_fundo,) = read_portfolios("FD12345678000199_20261203.xml")  # doctest: +SKIP
    >>> bytes_xml = write_50(cls_fundo)  # doctest: +SKIP
    """
    if cls_portfolio.cotas_adicionais:
        raise ValueError("write_50 writes one BalForAcct; cotas_adicionais would be dropped")
    return tostring(build_50_root(cls_portfolio), encoding="UTF-8", xml_declaration=True)
