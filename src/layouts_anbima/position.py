"""One portfolio position, shared by versions 4.01 and 5.0 of the ANBIMA position file."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from layouts_anbima._internal.utils.typing import TypeChecker, type_checker


TUPLE_DERIVATIVE_TYPES = ("FUTU", "OPTN", "SWAP", "FWRD")
TUPLE_PRICE_TYPES = ("MRKT", "INDC", "OFFR", "BIDE")
TUPLE_LOAN_LEGS = ("doador", "tomador")
TUPLE_SIDES = ("C", "V")


@type_checker
def _check_vocabulary(
    *, str_name: str, str_value: str | None, tuple_allowed: tuple[str, ...]
) -> None:
    """Refuse a value outside a field's documented vocabulary; ``None`` always passes.

    Parameters
    ----------
    str_name : str
        The field name, for the message.
    str_value : str or None
        The value to check.
    tuple_allowed : tuple of str
        The allowed values.

    Raises
    ------
    ValueError
        When ``str_value`` is set and not in ``tuple_allowed``.
    """
    if str_value is not None and str_value not in tuple_allowed:
        raise ValueError(f"{str_name} {str_value!r} is not one of {tuple_allowed}")


@dataclass(frozen=True)
class Position(metaclass=TypeChecker):
    """One portfolio position, normalised across the layout versions.

    Field names keep the ANBIMA (Portuguese) vocabulary, so a frame column reads the same as
    the manual.

    Parameters
    ----------
    tipo : str
        ANBIMA level-1 code (``GOVE``, ``CORP``, ``DEBE``, ``EQUI``, ``SHAR``, ``CASH``,
        ``REAL``, ``LOAN``, ``FUTU``, ``OPTN``, ``SWAP``, ``FWRD``, ``OTHR``).
    bloco : str
        Where it came from: the 4.01 element (``futuros``, ``cotas``...) or the 5.0
        ``TABELA NIVEL 1`` value.
    codigo : str or None
        Trading code (ticker, ``codativo``, ``coddeb``, ``ativo`` + ``serie``; the invested
        fund's CNPJ for quotas).
    isin : str or None
        ISIN of the asset.
    cnpj : str or None
        Related CNPJ: issuer, invested fund (quotas) or counterparty (swap).
    quantidade : decimal.Decimal or None
        Total quantity (available plus pledged, when the layout splits them).
    preco_unitario : decimal.Decimal or None
        Unit price; ``tipo_preco`` says which one.
    valor : decimal.Decimal or None
        Signed amount the position adds to the portfolio's assets, the same in both layout
        versions. For a future it is the daily adjustment (4.01 ``vlajuste``, which the
        manual adds to the header's ``valorativos``), not the notional, which stays in
        ``campos`` (``vltotalpos``). For a swap it is the asset leg minus the liability leg;
        for quotas, quantity times unit price.
    lado : str or None
        ``C`` (long, 5.0 ``LONG``) or ``V`` (short, 5.0 ``SHOR``), the same in both layout
        versions. It is the side **in the unit of** ``preco_unitario``, never re-signed by the
        reader: for the rate futures (``DI1``, ``DAP``, ``DDI``, ``FRC``), which trade in rate
        but are kept in PU, it is the PU side, so a consumer thinking in rate inverts it. The
        4.01 lending codes ``D``/``T`` never appear here: they become ``ponta_emprestimo``
        and a side. ``None`` when the layout does not say or cannot be decided.
    vencimento : datetime.date or None
        Maturity (or exercise date, for flexible options).
    campos : dict of str to str
        Every field read from the block, unconverted, for what the model does not normalise.
    valor_nominal : decimal.Decimal or None
        Nominal (face) amount, from the 5.0 ``FaceAmt``; kept apart from ``quantidade``, which
        is always a unit count. ``None`` when the layout gives none.
    exposicao : decimal.Decimal or None
        Notional exposure, signed like ``valor`` (negative for a short). Futures: quantity times
        unit price times contract size (5.0), or the file's ``vltotalpos`` (4.01). Options:
        quantity times strike times contract size, plain notional, not delta-adjusted. Every
        other asset class: equal to ``valor``. ``None`` when the file lacks an input.
    tipo_preco : str or None
        Which price ``preco_unitario`` holds, in the 5.0 ``PricDtls/Tp/Cd`` vocabulary: ``MRKT``
        (marked to market), ``INDC`` (marked on the curve), ``OFFR`` (purchase / operation PU)
        or ``BIDE`` (sale PU). ``None`` when there is no price.
    ponta_emprestimo : str or None
        Leg of a securities loan: ``doador`` (lender, 4.01 ``D``) or ``tomador`` (borrower, 4.01
        ``T``). ``None`` outside 4.01 lending, and for a 5.0 ``LOAN``, whose file does not say.

    Raises
    ------
    ValueError
        When ``tipo_preco`` or ``ponta_emprestimo`` is not one of the values above.
    """

    tipo: str
    bloco: str
    codigo: str | None = None
    isin: str | None = None
    cnpj: str | None = None
    quantidade: Decimal | None = None
    preco_unitario: Decimal | None = None
    valor: Decimal | None = None
    lado: str | None = None
    vencimento: date | None = None
    campos: dict[str, str] = field(default_factory=dict, hash=False)
    valor_nominal: Decimal | None = None
    exposicao: Decimal | None = None
    tipo_preco: str | None = None
    ponta_emprestimo: str | None = None

    def __post_init__(self) -> None:
        """Refuse a side, price type or loan leg outside the documented vocabulary."""
        _check_vocabulary(str_name="lado", str_value=self.lado, tuple_allowed=TUPLE_SIDES)
        _check_vocabulary(
            str_name="tipo_preco", str_value=self.tipo_preco, tuple_allowed=TUPLE_PRICE_TYPES
        )
        _check_vocabulary(
            str_name="ponta_emprestimo",
            str_value=self.ponta_emprestimo,
            tuple_allowed=TUPLE_LOAN_LEGS,
        )

    @property
    def is_derivativo(self) -> bool:
        """Whether the position is a derivative (future, option, swap or forward)."""
        return self.tipo in TUPLE_DERIVATIVE_TYPES
