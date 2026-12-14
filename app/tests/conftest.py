"""Dati di prova: un file Excel con la stessa struttura del budget, tutto inventato."""

from __future__ import annotations

import io

import openpyxl
import pytest
from fastapi.testclient import TestClient

from piattaforma_it.config import Impostazioni
from piattaforma_it.main import create_app

INTESTAZIONE_SOFTWARE = [
    "Origine", "Società", "Department", "Prodotto / Licenza", "Vendor", "Tipo licenza",
    "Qty 2026", "Qty 2027", "Costo unit. EUR/anno", "Budget 2026 EUR", "Budget 2027 EUR",
    "Data rinnovo", "Owner", "Status", "Note",
]  # fmt: skip

RIGHE_SOFTWARE = [
    # quantità 2027 non intera (12,5 × 100 = 1.250: budget coerente)
    ["SW", "Alfa S.p.A.", "Vendite", "CRM", "Fornitore Uno", None, 10, 12.5, 100, 1000, 1250,
     None, None, None, "da estendere"],
    # budget 2027 incoerente: 2 × 50 = 100, ma 0
    ["SW", "Alfa S.p.A.", "HR", "Gestionale HR", "Fornitore Due", "Subscription", 1, 2, 50, 50, 0,
     "ancora da confermare", None, None, None],
    # tutto coerente, con data e responsabile
    ["IT", "Beta Srl", "IT", "Antivirus", "Fornitore Tre", "user", 5, 5, 20, 100, 100,
     "31/03/2027", "Anna Esempio", "attivo", None],
]  # fmt: skip

INTESTAZIONE_ATTIVITA = [
    "Origine", "Società", "Department", "Attività / Progetto", "Vendor", "Tipologia",
    "CAPEX / OPEX", "Budget 2026 / Act 2026 EUR", "Budget 2027 EUR", "Note",
]  # fmt: skip

RIGHE_ATTIVITA = [
    ["IT", "Alfa S.p.A.", "IT", "Test di sicurezza", None, None, None, 0, 1000, None],
    ["Digital", "Alfa S.p.A.", None, "Test di sicurezza", None, None, None, 0, 500, None],
    ["IT", "Beta Srl", "IT", "Test di sicurezza", None, None, None, 0, 300, None],
    ["ERP", "Alfa S.p.A.", "All", "Progetto gestionale", "Fornitore Uno", None, "CAPEX", 200,
     2000, "fase 1"],
]  # fmt: skip


def crea_excel(
    righe_software=None,
    righe_attivita=None,
    totale_software=None,
    totale_attivita=None,
    colonne_software=None,
    altri_fogli=("Liste",),
) -> bytes:
    """Crea un xlsx come il budget: titolo, intestazione in riga 4, righe, riga TOTALE."""
    righe_software = RIGHE_SOFTWARE if righe_software is None else righe_software
    righe_attivita = RIGHE_ATTIVITA if righe_attivita is None else righe_attivita
    cartella = openpyxl.Workbook()
    cartella.remove(cartella.active)
    for nome in altri_fogli:
        cartella.create_sheet(nome).append(["valori da non leggere"])

    def foglio(nome, intestazione, righe, colonne_totali, totali):
        ws = cartella.create_sheet(nome)
        ws.append([f"{nome.upper()} · BUDGET (EUR)"])
        ws.append(["Descrizione del foglio"])
        ws.append([])
        ws.append(intestazione)
        for riga in righe:
            ws.append(riga)
        ws.append([])
        riga_totale = [None] * len(intestazione)
        # "TOTALE" nella prima colonna libera prima dei totali (come nel file vero)
        libere = [i for i in range(len(intestazione)) if i not in colonne_totali]
        riga_totale[max(i for i in libere if i < min(colonne_totali))] = "TOTALE"
        for posizione, valore in zip(colonne_totali, totali, strict=True):
            riga_totale[posizione] = valore
        ws.append(riga_totale)

    intestazione_sw = colonne_software or INTESTAZIONE_SOFTWARE
    pos_sw = (intestazione_sw.index("Budget 2026 EUR"), intestazione_sw.index("Budget 2027 EUR"))
    if totale_software is None:
        totale_software = tuple(sum((r[p] or 0) for r in righe_software) for p in pos_sw)
    foglio("Software e Licenze", intestazione_sw, righe_software, pos_sw, totale_software)

    pos_at = (7, 8)
    if totale_attivita is None:
        totale_attivita = tuple(sum((r[p] or 0) for r in righe_attivita) for p in pos_at)
    foglio("Attività", INTESTAZIONE_ATTIVITA, righe_attivita, pos_at, totale_attivita)

    buffer = io.BytesIO()
    cartella.save(buffer)
    return buffer.getvalue()


@pytest.fixture
def excel() -> bytes:
    return crea_excel()


@pytest.fixture
def client(tmp_path):
    impostazioni = Impostazioni(
        cartella_dati=tmp_path, url_database=f"sqlite:///{tmp_path / 'prova.db'}"
    )
    with TestClient(create_app(impostazioni)) as c:
        yield c


def importa(client: TestClient, contenuto: bytes, nome: str = "budget.xlsx"):
    """Carica il file, legge il token dall'anteprima e conferma."""
    risposta = client.post("/importa", files={"file": (nome, contenuto)})
    assert risposta.status_code == 200, risposta.text
    token = risposta.text.split('name="token" value="')[1].split('"')[0]
    return client.post("/importa/conferma", data={"token": token}, follow_redirects=False)
