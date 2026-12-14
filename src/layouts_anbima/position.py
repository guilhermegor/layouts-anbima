"""One portfolio position, shared by versions 4.01 and 5.0 of the ANBIMA position file."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from layouts_anbima._internal.utils.typing import TypeChecker


TUPLE_DERIVATIVE_TYPES = ("FUTU", "OPTN", "SWAP", "FWRD")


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
        Unit price.
    valor : decimal.Decimal or None
        Signed amount the position adds to the portfolio's assets, the same in both layout
        versions. For a future it is the daily adjustment (4.01 ``vlajuste``, which the
        manual adds to the header's ``valorativos``), not the notional, which stays in
        ``campos`` (``vltotalpos``). For a swap it is the asset leg minus the liability leg;
        for quotas, quantity times unit price.
    lado : str or None
        ``C`` (long) or ``V`` (short); 4.01 also allows ``D`` (doado, the lender in a
        securities loan). ``None`` when the layout does not say.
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

    @property
    def is_derivativo(self) -> bool:
        """Whether the position is a derivative (future, option, swap or forward)."""
        return self.tipo in TUPLE_DERIVATIVE_TYPES
