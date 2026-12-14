"""Connessione al database (SQLite in locale, Azure SQL in produzione)."""

from __future__ import annotations

import warnings

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.exc import SAWarning
from sqlalchemy.orm import Session, sessionmaker

from .modelli import Base


def crea_motore(url: str) -> Engine:
    if not url.startswith("sqlite"):
        return create_engine(url, pool_pre_ping=True)

    # SQLite salva i decimali come numeri a virgola mobile: per importi e quantità
    # di questa demo la precisione basta (SQLAlchemy riporta la scala della colonna).
    warnings.filterwarnings("ignore", category=SAWarning, message=".*Decimal objects natively.*")
    motore = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(motore, "connect")
    def _chiavi_esterne(connessione, _record) -> None:
        cursore = connessione.cursor()
        cursore.execute("PRAGMA foreign_keys=ON")
        cursore.close()

    return motore


def _aggiungi_colonne_mancanti(motore: Engine) -> None:
    """Aggiunge a un database della demo già esistente le colonne introdotte dopo.

    Solo colonne vuote ammesse (nullable) e solo SQLite: in produzione lo schema lo gestirà
    Alembic. Così un aggiornamento della demo non obbliga a cancellare i dati importati.
    """
    if motore.dialect.name != "sqlite":
        return
    ispettore = inspect(motore)
    with motore.begin() as connessione:
        for tabella in Base.metadata.sorted_tables:
            if not ispettore.has_table(tabella.name):
                continue
            esistenti = {c["name"] for c in ispettore.get_columns(tabella.name)}
            for colonna in tabella.columns:
                if colonna.name not in esistenti and colonna.nullable and not colonna.foreign_keys:
                    tipo = colonna.type.compile(dialect=motore.dialect)
                    connessione.execute(
                        text(f'ALTER TABLE "{tabella.name}" ADD COLUMN "{colonna.name}" {tipo}')
                    )


def prepara_database(motore: Engine) -> sessionmaker[Session]:
    # Finché lo schema cambia a ogni demo si crea da zero; le migrazioni (Alembic)
    # arrivano prima del primo rilascio in produzione.
    Base.metadata.create_all(motore)
    _aggiungi_colonne_mancanti(motore)
    return sessionmaker(bind=motore, expire_on_commit=False)
