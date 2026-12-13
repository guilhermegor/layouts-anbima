"""A portfolio and its positions, shared by versions 4.01 and 5.0 of the ANBIMA position file."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from layouts_anbima._internal.utils.typing import TypeChecker
from layouts_anbima.position import Position


@dataclass(frozen=True)
class Portfolio(metaclass=TypeChecker):
    """A fund or managed portfolio and its positions on one date.

    Parameters
    ----------
    versao : str
        ``4.01`` or ``5.0``.
    tipo_carteira : str or None
        ``fundo`` (fund) or ``carteira`` (managed portfolio). A 5.0 file without
        ``TIPOARQUIVO`` gives ``None``; any other 5.0 value is kept as written.
    cnpj : str or None
        The fund's CNPJ, or the portfolio owner's CNPJ/CPF.
    nome : str or None
        Fund or portfolio name.
    data_posicao : datetime.date
        Position date.
    patrimonio_liquido : decimal.Decimal or None
        Net asset value.
    valor_cota : decimal.Decimal or None
        Quota value (funds).
    cnpj_gestor : str or None
        Asset manager's CNPJ, when the layout carries it.
    cnpj_administrador : str or None
        Administrator's CNPJ, when the layout carries it.
    posicoes : tuple of Position
        Positions in file order.
    """

    versao: str
    tipo_carteira: str | None
    cnpj: str | None
    nome: str | None
    data_posicao: date
    patrimonio_liquido: Decimal | None = None
    valor_cota: Decimal | None = None
    cnpj_gestor: str | None = None
    cnpj_administrador: str | None = None
    posicoes: tuple[Position, ...] = ()
