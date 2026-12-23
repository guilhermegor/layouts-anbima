"""One quota series, class or subclass of a 5.0 statement, beyond the first ``BalForAcct``."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from layouts_anbima._internal.utils.typing import TypeChecker


@dataclass(frozen=True)
class Quota(metaclass=TypeChecker):
    """An extra ``BalForAcct`` block of a 5.0 statement: a quota series, class or subclass.

    The first ``BalForAcct`` fills the header of ``Portfolio``; each further one is read into
    one ``Quota`` in ``Portfolio.cotas_adicionais``, in file order.

    Parameters
    ----------
    isin : str or None
        ISIN of the quota (series, class or subclass).
    cnpj : str or None
        CNPJ the block declares for itself (``CNPJ``, ``CNPJTITULAR`` or ``CNPJCLASSE``), as
        bare digits. It is whatever the file writes, not a checked fund registration.
    nome : str or None
        Name of the quota (``FinInstrmId/Desc``).
    valor_cota : decimal.Decimal or None
        Quota value (``PricDtls`` ``NAVL``).
    quantidade : decimal.Decimal or None
        Quota count (``AggtBal/Qty``).
    """

    isin: str | None = None
    cnpj: str | None = None
    nome: str | None = None
    valor_cota: Decimal | None = None
    quantidade: Decimal | None = None
