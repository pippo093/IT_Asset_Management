"""Modelli del database."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Importo = Numeric(14, 2)
Quantita = Numeric(12, 3)


def adesso() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Societa(Base):
    __tablename__ = "societa"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(100), unique=True)


class Importazione(Base):
    """Un import del file Excel del budget, con gli avvisi trovati."""

    __tablename__ = "importazione"

    id: Mapped[int] = mapped_column(primary_key=True)
    creata_il: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=adesso)
    utente: Mapped[str] = mapped_column(String(200))
    nome_file: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    righe_software: Mapped[int] = mapped_column(Integer)
    righe_attivita: Mapped[int] = mapped_column(Integer)
    # Elenco di avvisi: {"foglio", "riga", "messaggio", "gravita"}.
    avvisi: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)


class VoceSoftware(Base):
    """Una riga del foglio "Software e Licenze": prodotto, licenza o abbonamento."""

    __tablename__ = "voce_software"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Dati dal budget (si aggiornano reimportando l'Excel).
    origine: Mapped[str | None] = mapped_column(String(50))
    societa_id: Mapped[int | None] = mapped_column(ForeignKey("societa.id"))
    reparto: Mapped[str | None] = mapped_column(String(100))
    prodotto: Mapped[str] = mapped_column(String(255))
    fornitore: Mapped[str | None] = mapped_column(String(255))
    tipo_licenza: Mapped[str | None] = mapped_column(String(100))
    qta_2026: Mapped[Decimal | None] = mapped_column(Quantita)
    qta_2027: Mapped[Decimal | None] = mapped_column(Quantita)
    costo_unitario_eur: Mapped[Decimal | None] = mapped_column(Importo)
    budget_2026_eur: Mapped[Decimal | None] = mapped_column(Importo)
    budget_2027_eur: Mapped[Decimal | None] = mapped_column(Importo)
    speso_2026_eur: Mapped[Decimal | None] = mapped_column(Importo)
    da_spendere_2026_eur: Mapped[Decimal | None] = mapped_column(Importo)
    note: Mapped[str | None] = mapped_column(Text)
    # Dati di gestione: nell'Excel ci sono le prime tre colonne (vuote), gli altri
    # campi sono quelli concordati per gli abbonamenti. Si modificano nell'app.
    data_rinnovo: Mapped[date | None] = mapped_column(Date)
    responsabile: Mapped[str | None] = mapped_column(String(200))
    stato: Mapped[str | None] = mapped_column(String(50))
    frequenza: Mapped[str | None] = mapped_column(String(20))
    preavviso_giorni: Mapped[int | None] = mapped_column(Integer)
    valuta: Mapped[str | None] = mapped_column(String(3))
    # Provenienza: riga del foglio e valori così come erano nel file.
    riga_excel: Mapped[int | None] = mapped_column(Integer)
    valori_originali: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    importazione_id: Mapped[int | None] = mapped_column(ForeignKey("importazione.id"))

    societa: Mapped[Societa | None] = relationship(lazy="joined")


class Attivita(Base):
    """Una riga del foglio "Attività": servizio, progetto o voce di spesa."""

    __tablename__ = "attivita"

    id: Mapped[int] = mapped_column(primary_key=True)
    origine: Mapped[str | None] = mapped_column(String(50))
    societa_id: Mapped[int | None] = mapped_column(ForeignKey("societa.id"))
    reparto: Mapped[str | None] = mapped_column(String(100))
    nome: Mapped[str] = mapped_column(String(255))
    fornitore: Mapped[str | None] = mapped_column(String(255))
    tipologia: Mapped[str | None] = mapped_column(String(100))
    capex_opex: Mapped[str | None] = mapped_column(String(20))
    budget_2026_eur: Mapped[Decimal | None] = mapped_column(Importo)
    budget_2027_eur: Mapped[Decimal | None] = mapped_column(Importo)
    speso_2026_eur: Mapped[Decimal | None] = mapped_column(Importo)
    da_spendere_2026_eur: Mapped[Decimal | None] = mapped_column(Importo)
    stato: Mapped[str | None] = mapped_column(String(50))
    note: Mapped[str | None] = mapped_column(Text)
    riga_excel: Mapped[int | None] = mapped_column(Integer)
    valori_originali: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    importazione_id: Mapped[int | None] = mapped_column(ForeignKey("importazione.id"))

    societa: Mapped[Societa | None] = relationship(lazy="joined")


class Modifica(Base):
    """Storico delle modifiche fatte nell'app: chi, quando, campo, prima e dopo."""

    __tablename__ = "modifica"

    id: Mapped[int] = mapped_column(primary_key=True)
    quando: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=adesso)
    utente: Mapped[str] = mapped_column(String(200))
    entita: Mapped[str] = mapped_column(String(50))
    entita_id: Mapped[int] = mapped_column(Integer, index=True)
    campo: Mapped[str] = mapped_column(String(50))
    prima: Mapped[str | None] = mapped_column(Text)
    dopo: Mapped[str | None] = mapped_column(Text)


class Servizio(Base):
    """Software o servizio a cui si assegnano utenti.

    Non si cancella quando si reimporta il budget: si collega alle righe del foglio
    "Software e Licenze" con lo stesso prodotto e fornitore (campo "chiave").
    """

    __tablename__ = "servizio"

    id: Mapped[int] = mapped_column(primary_key=True)
    chiave: Mapped[str] = mapped_column(String(600), unique=True)
    prodotto: Mapped[str] = mapped_column(String(255))
    fornitore: Mapped[str | None] = mapped_column(String(255))


class Assegnazione(Base):
    """Un utente che ha un software, con la sua licenza. È attiva finché "al" è vuoto."""

    __tablename__ = "assegnazione"

    id: Mapped[int] = mapped_column(primary_key=True)
    servizio_id: Mapped[int] = mapped_column(ForeignKey("servizio.id"), index=True)
    utente_nome: Mapped[str] = mapped_column(String(200))
    utente_email: Mapped[str | None] = mapped_column(String(254))
    # Chi è la persona: l'email in minuscolo oppure, se manca, il nome normalizzato.
    utente_chiave: Mapped[str] = mapped_column(String(260), index=True)
    societa_id: Mapped[int | None] = mapped_column(ForeignKey("societa.id"))
    licenza: Mapped[str | None] = mapped_column(String(200))
    ruolo: Mapped[str | None] = mapped_column(String(100))  # es. Admin, Member
    dal: Mapped[date | None] = mapped_column(Date)
    ultimo_accesso: Mapped[date | None] = mapped_column(Date)
    al: Mapped[date | None] = mapped_column(Date)  # data in cui è stata tolta
    fonte: Mapped[str] = mapped_column(String(300))  # "a mano" oppure "import: <file>"
    note: Mapped[str | None] = mapped_column(Text)
    valori_originali: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    creata_il: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=adesso)
    creata_da: Mapped[str] = mapped_column(String(200))

    servizio: Mapped[Servizio] = relationship()
    societa: Mapped[Societa | None] = relationship(lazy="joined")
