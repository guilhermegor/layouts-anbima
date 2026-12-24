"""Convert ANBIMA XML text into optional text, exact ``Decimal`` and ``date`` values."""

from __future__ import annotations

from datetime import date, datetime
from decimal import (
    ROUND_DOWN,
    Context,
    Decimal,
    Inexact,
    InvalidOperation,
    Overflow,
    localcontext,
)
from math import prod
import re

from layouts_anbima._internal.utils.br_identifiers import unmask_cnpj, unmask_cpf
from layouts_anbima._internal.utils.typing import type_checker


RE_FINITE_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d{1,3})?")
CTX_EXACT = Context(prec=80, rounding=ROUND_DOWN, traps=[Inexact, InvalidOperation, Overflow])
DICT_SIGNS = {"V": Decimal(-1)}
INT_LEN_CPF = 11
INT_LEN_COMPACT_DATE = len("YYYYMMDD")


@type_checker
def to_text(str_raw: str | None) -> str | None:
    """Return the stripped text, or ``None`` when it is missing or blank.

    Parameters
    ----------
    str_raw : str or None
        Element text as the parser returned it.

    Returns
    -------
    str or None
        The stripped text; ``None`` for a missing or blank value.
    """
    return (str_raw or "").strip() or None


@type_checker
def to_cnpj(str_raw: str | None) -> str | None:
    """Return a CNPJ without its mask; ``None`` when missing or blank.

    Parameters
    ----------
    str_raw : str or None
        Element text.

    Returns
    -------
    str or None
        The bare CNPJ (14 characters, alphanumeric-aware), or ``None``.
    """
    str_clean = to_text(str_raw)
    return None if str_clean is None else unmask_cnpj(str_clean)


@type_checker
def to_party_cnpj(str_raw: str | None) -> str | None:
    """Return a party's CNPJ without its mask; ``None`` when missing or not a CNPJ.

    An administrator is a company, so a value of up to 11 characters (a CPF, as an old
    ``write_50`` wrote for the holder of a person-owned portfolio) is not read, rather than
    padded into a CNPJ the file never named.

    Parameters
    ----------
    str_raw : str or None
        Element text.

    Returns
    -------
    str or None
        The bare CNPJ (14 characters, alphanumeric-aware), or ``None``.
    """
    str_clean = to_text(str_raw)
    if str_clean is None or sum(str_char.isalnum() for str_char in str_clean) <= INT_LEN_CPF:
        return None
    return unmask_cnpj(str_clean)


@type_checker
def to_holder_id(str_raw: str | None, *, bool_person: bool) -> str | None:
    """Return a portfolio holder's CNPJ or CPF without its mask; ``None`` when missing.

    Only a managed portfolio can belong to a person, so a fund's id is always a CNPJ: a CNPJ
    that lost its leading zeros is padded back, never read as a CPF.

    Parameters
    ----------
    str_raw : str or None
        Element text.
    bool_person : bool
        Whether the holder may be a person (``carteira``); up to 11 digits is then a CPF.

    Returns
    -------
    str or None
        The bare CPF (11 digits) or CNPJ (14 characters), or ``None``.
    """
    str_clean = to_text(str_raw)
    if str_clean is None:
        return None
    str_digits = "".join(str_char for str_char in str_clean if str_char.isalnum())
    bool_cpf = bool_person and len(str_digits) <= INT_LEN_CPF
    return unmask_cpf(str_clean) if bool_cpf else unmask_cnpj(str_clean)


@type_checker
def to_decimal(str_raw: str | None, *, str_field: str) -> Decimal | None:
    """Return the text as an exact ``Decimal``, or ``None`` when blank.

    Parameters
    ----------
    str_raw : str or None
        Element text.
    str_field : str
        Field name, quoted in the error message.

    Returns
    -------
    decimal.Decimal or None
        The value; ``None`` for a missing or blank field.

    Raises
    ------
    ValueError
        When the text is not a finite number.
    """
    str_clean = to_text(str_raw)
    return None if str_clean is None else _finite_decimal(str_clean, str_field=str_field)


@type_checker
def to_date(str_raw: str | None, *, str_field: str) -> date | None:
    """Return ``YYYYMMDD`` (4.01) or ``YYYY-MM-DD`` (5.0) as a ``date``; blank is ``None``.

    An all-zero date (``00000000``), which some systems write for "no date", is ``None``.

    Parameters
    ----------
    str_raw : str or None
        Element text.
    str_field : str
        Field name, quoted in the error message.

    Returns
    -------
    datetime.date or None
        The date; ``None`` for a missing, blank or all-zero field.

    Raises
    ------
    ValueError
        When the text is neither format.
    """
    str_clean = to_text(str_raw)
    if str_clean is None or set(str_clean) <= {"0", "-"}:
        return None
    return _parse_date(str_clean, str_field=str_field)


@type_checker
def _finite_decimal(str_clean: str, *, str_field: str) -> Decimal:
    """Parse a finite number; ``NaN``, infinities and locale commas are rejected.

    Parameters
    ----------
    str_clean : str
        Non-blank stripped text.
    str_field : str
        Field name, quoted in the error message.

    Returns
    -------
    decimal.Decimal
        The exact value.

    Raises
    ------
    ValueError
        When the text is not a plain finite number.
    """
    if not RE_FINITE_NUMBER.fullmatch(str_clean):
        raise ValueError(f"field {str_field!r}: invalid number {str_clean!r}")
    return Decimal(str_clean)


@type_checker
def _parse_date(str_clean: str, *, str_field: str) -> date:
    """Parse a compact (``YYYYMMDD``) or ISO (``YYYY-MM-DD``, maybe with a time) date.

    Parameters
    ----------
    str_clean : str
        Non-blank stripped text.
    str_field : str
        Field name, quoted in the error message.

    Returns
    -------
    datetime.date
        The date.

    Raises
    ------
    ValueError
        When the text is neither format.
    """
    bool_compact = len(str_clean) == INT_LEN_COMPACT_DATE and str_clean.isdigit()
    try:
        return datetime.strptime(
            _date_head(str_clean), "%Y%m%d" if bool_compact else "%Y-%m-%d"
        ).date()
    except ValueError as exc:
        raise ValueError(f"field {str_field!r}: invalid date {str_clean!r}") from exc


@type_checker
def _date_head(str_clean: str) -> str:
    """Return the date part of an ISO date or date-time, or the text itself if it has junk.

    Parameters
    ----------
    str_clean : str
        Stripped, non-blank text.

    Returns
    -------
    str
        The first 10 characters when the text is exactly 10 long or continues with a ``T``, a
        space (a time part) or a timezone (``Z``, ``+hh:mm``, ``-hh:mm``);
        otherwise the whole text, so parsing rejects the trailing junk.
    """
    return str_clean[:10] if str_clean[10:11] in {"", "T", " ", "Z", "+", "-"} else str_clean


@type_checker
def notional(tuple_factors: tuple[Decimal | None, ...], *, str_lado: str | None) -> Decimal | None:
    """Multiply the factors into a notional, negative for a short.

    Parameters
    ----------
    tuple_factors : tuple of (Decimal or None)
        Quantity, price and contract size.
    str_lado : str or None
        Position side; ``V`` (short) negates the result.

    Returns
    -------
    decimal.Decimal or None
        The product; ``None`` when any factor is missing, never a guess.
    """
    if None in tuple_factors:
        return None
    with localcontext(CTX_EXACT):
        return prod(
            (decimal_factor for decimal_factor in tuple_factors if decimal_factor is not None),
            start=DICT_SIGNS.get(str_lado or "", Decimal(1)),
        )
