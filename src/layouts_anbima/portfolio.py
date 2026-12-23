"""A portfolio and its positions, shared by versions 4.01 and 5.0 of the ANBIMA position file."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from layouts_anbima._internal.utils.typing import TypeChecker
from layouts_anbima.position import Position
from layouts_anbima.quota import Quota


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
        The fund's CNPJ, or the portfolio owner's CNPJ/CPF. Never the administrator's: ``None``
        when the file carries no identifier of the fund itself. A 5.0 file takes the first of
        ``CNPJ``, ``CNPJTITULAR``, ``CPFTITULAR`` (a person, read as a CPF), ``CNPJCLASSE`` and
        ``CNPJCASCA`` it carries.
    nome : str or None
        Fund or portfolio name.
    data_posicao : datetime.date
        Position date (data-base): the calendar date as written in the file, with
        no time-zone conversion. When the 5.0 ``StmtDtTm`` is a timestamp with a
        UTC offset, the reader keeps its first 10 characters, in the offset the
        file itself declares. The date is a reference date, not an instant:
        converting to UTC would file ``2026-12-14T22:00:00-03:00`` under the 15th,
        and converting to a fixed zone would assume one the package has no reason
        to. Consequence: a file that writes its timestamp in UTC (``Z``) from
        21:00 Brasilia time onwards reads as the next calendar day, because that is the
        date it wrote.
    patrimonio_liquido : decimal.Decimal or None
        Net asset value.
    valor_cota : decimal.Decimal or None
        Quota value (funds).
    cnpj_gestor : str or None
        Asset manager's CNPJ, when the layout carries it.
    cnpj_administrador : str or None
        Administrator's CNPJ, when the layout carries it (4.01 ``cnpjadm``; 5.0 ``AcctOwnr``).
    posicoes : tuple of Position
        Positions in file order.
    cotas_adicionais : tuple of Quota
        5.0 only: every ``BalForAcct`` after the first (the first fills the header above), in
        file order: the other series, classes or subclasses of the fund. Empty for a statement
        with one block and for 4.01. ``write_50`` refuses a portfolio that has any.
    cnpj_casca : str or None
        5.0 only: CNPJ of the shell fund (``CNPJCASCA``) of a statement adapted to CVM 175.
    cnpj_classe : str or None
        5.0 only: CNPJ of the fund class (``CNPJCLASSE``) of a statement adapted to CVM 175.
    isin : str or None
        ISIN of the fund quota the header describes: the first ``BalForAcct`` of a 5.0
        statement, or the 4.01 fund header ``isin``. Same name as ``Quota.isin``.
    quantidade : decimal.Decimal or None
        Quota count of that same quota: ``AggtBal/Qty`` of the first ``BalForAcct``, or the 4.01
        fund header ``quantidade``. Same name as ``Quota.quantidade``; it counts the header
        quota only, not ``cotas_adicionais``. A 4.01 ``carteira`` has none.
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
    cotas_adicionais: tuple[Quota, ...] = ()
    cnpj_casca: str | None = None
    cnpj_classe: str | None = None
    isin: str | None = None
    quantidade: Decimal | None = None
