"""Impostazioni lette dalle variabili d'ambiente."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Impostazioni:
    cartella_dati: Path
    url_database: str
    # Limite del file Excel caricato dalla pagina Importa (byte).
    dimensione_massima_import: int = 10 * 1024 * 1024

    @classmethod
    def da_ambiente(cls) -> Impostazioni:
        cartella = Path(os.environ.get("PIATTAFORMA_DATI", "dati")).resolve()
        url = (
            os.environ.get("PIATTAFORMA_DATABASE_URL") or f"sqlite:///{cartella / 'piattaforma.db'}"
        )
        return cls(cartella_dati=cartella, url_database=url)
