"""Creazione e modifica delle voci del budget fatte nell'app, ed estrazione del file Excel.

Vale per le due liste: «Software e licenze» e «Attività e progetti». Ogni cosa cambiata
resta nello storico della voce; una voce creata a mano si riconosce dalla riga «creata»
nello storico e un nuovo import del budget non la cancella.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import openpyxl
from openpyxl.styles import Font
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import formati
from .importa_budget import (
    ATTIVITA,
    CAMPI_IMPORTI_ATTIVITA,
    CAMPI_IMPORTI_SOFTWARE,
    SOFTWARE,
    DefinizioneFoglio,
    normalizza,
    numero_da_testo,
)
from .modelli import Assegnazione, Attivita, Modifica, Servizio, Societa, VoceSoftware
from .utenti import chiave_servizio


@dataclass(frozen=True)
class CampoDati:
    nome: str
    etichetta: str
    massimo: int
    obbligatorio: bool = False
    tipo: str = "testo"  # "testo", "area" (più righe) oppure "scelta" (solo i valori dell'elenco)
    lista: str | None = None  # nome dell'elenco di suggerimenti (o di scelte)


@dataclass(frozen=True)
class TipoVoce:
    chiave: str  # "software" o "attivita"
    modello: type
    entita: str
    base_url: str
    campi: tuple[CampoDati, ...]
    importi: tuple[str, ...]
    nome_campo: str
    titolo_nuova: str
    definizione: DefinizioneFoglio


CAMPI_SOFTWARE = (
    CampoDati("prodotto", "Prodotto / licenza", 255, obbligatorio=True),
    CampoDati("fornitore", "Fornitore", 255),
    CampoDati("societa", "Società", 100, obbligatorio=True, lista="societa"),
    CampoDati("reparto", "Reparto", 100),
    CampoDati("origine", "Origine (foglio del budget)", 50, lista="origine"),
    CampoDati("tipo_licenza", "Tipo di licenza", 100),
    CampoDati("stato", "Stato", 50, tipo="scelta", lista="stati"),
    CampoDati("note", "Note", 2000, tipo="area"),
)
CAMPI_ATTIVITA = (
    CampoDati("nome", "Attività / progetto", 255, obbligatorio=True),
    CampoDati("fornitore", "Fornitore", 255),
    CampoDati("societa", "Società", 100, obbligatorio=True, lista="societa"),
    CampoDati("reparto", "Reparto", 100),
    CampoDati("origine", "Origine (foglio del budget)", 50, lista="origine"),
    CampoDati("tipologia", "Tipologia", 100),
    CampoDati("capex_opex", "CAPEX / OPEX", 20, lista="capex_opex"),
    CampoDati("stato", "Stato", 50, tipo="scelta", lista="stati"),
    CampoDati("note", "Note", 2000, tipo="area"),
)
TIPO_SOFTWARE = TipoVoce(
    "software", VoceSoftware, "voce_software", "/software", CAMPI_SOFTWARE,
    CAMPI_IMPORTI_SOFTWARE, "prodotto", "Nuovo software o licenza", SOFTWARE,
)  # fmt: skip
TIPO_ATTIVITA = TipoVoce(
    "attivita", Attivita, "attivita", "/attivita", CAMPI_ATTIVITA,
    CAMPI_IMPORTI_ATTIVITA, "nome", "Nuova attività o progetto", ATTIVITA,
)  # fmt: skip

ETICHETTE_DATI = {c.nome: c.etichetta for c in CAMPI_SOFTWARE + CAMPI_ATTIVITA} | {
    "creata": "Voce",
}

STATI = ("Informazioni mancanti", "Da approvare", "Approvato")


@dataclass(frozen=True)
class Stima:
    """Stima della spesa 2026: già speso + da spendere, confrontata con il budget 2026."""

    totale: Decimal
    differenza: Decimal | None  # stima − budget; None se il budget manca
    esito: str | None  # "under", "in_linea", "over" o None


ESITI = {"under": "Under budget", "in_linea": "In linea", "over": "Over budget"}


def stima_budget(oggetto: Any) -> Stima | None:
    """None se non è stato inserito né «già speso» né «da spendere» (un solo valore vale
    come totale: l'altro conta zero)."""
    speso = oggetto.speso_2026_eur
    da_spendere = oggetto.da_spendere_2026_eur
    if speso is None and da_spendere is None:
        return None
    totale = (speso or Decimal(0)) + (da_spendere or Decimal(0))
    if oggetto.budget_2026_eur is None:
        return Stima(totale, None, None)
    differenza = totale - oggetto.budget_2026_eur
    esito = "under" if differenza < 0 else "over" if differenza > 0 else "in_linea"
    return Stima(totale, differenza, esito)


# ----------------------------------------------------------------- importi a mano

LIMITI_IMPORTI = {"qta": (Decimal("999999999.999"), 3), "importo": (Decimal("999999999999.99"), 2)}


def leggi_importi(
    campi: tuple[str, ...], inseriti: dict[str, str]
) -> tuple[dict[str, Decimal | None], dict[str, str]]:
    """Legge quantità, costo e budget scritti a mano (anche 1.250,50). Vuoto = nessun valore.

    Un campo che non c'è in `inseriti` non viene toccato.
    """
    nuovi: dict[str, Decimal | None] = {}
    errori: dict[str, str] = {}
    for campo in campi:
        if campo not in inseriti:
            continue
        numero, errore = numero_da_testo(inseriti[campo])
        if errore or (numero is not None and not numero.is_finite()):
            errori[campo] = "Inserite un numero, per esempio 1.250,50."
            continue
        if numero is not None:
            massimo, decimali = LIMITI_IMPORTI["qta" if campo.startswith("qta") else "importo"]
            if numero < 0:
                errori[campo] = "Il valore non può essere negativo."
                continue
            if numero > massimo:
                errori[campo] = "Il valore è troppo grande."
                continue
            if numero != numero.quantize(Decimal(1).scaleb(-decimali)):
                errori[campo] = f"Al massimo {decimali} decimali."
                continue
        nuovi[campo] = numero
    return nuovi, errori


def con_budget_calcolato(
    attuali: Any, nuovi: dict[str, Decimal | None]
) -> dict[str, Decimal | None]:
    """Ricalcola il budget di un anno (quantità × costo) quando cambiano quantità o costo.

    Se chi salva ha scritto un budget diverso da quello che c'era, resta il suo. Il calcolo si
    fa solo se quantità e costo ci sono; `attuali` è la voce già salvata, o None per una nuova.
    """
    risultato = dict(nuovi)
    vecchio_costo = getattr(attuali, "costo_unitario_eur", None)
    costo = risultato.get("costo_unitario_eur", vecchio_costo)
    for anno in (2026, 2027):
        vecchia_quantita = getattr(attuali, f"qta_{anno}", None)
        quantita = risultato.get(f"qta_{anno}", vecchia_quantita)
        if quantita is None or costo is None:
            continue
        if quantita == vecchia_quantita and costo == vecchio_costo and attuali is not None:
            continue
        campo = f"budget_{anno}_eur"
        if campo in risultato:
            attuale = getattr(attuali, campo, None)
            inviato = risultato[campo]
            if not (inviato is None and attuale is None) and not (
                inviato is not None and attuale is not None and inviato == attuale
            ):
                continue  # ha scritto un budget suo: resta quello
        risultato[campo] = (quantita * costo).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return risultato


def testo_importo(campo: str, valore: Decimal | None) -> str | None:
    if valore is None:
        return None
    return formati.numero(valore) if campo.startswith("qta") else formati.euro(valore)


# ------------------------------------------------------------------ dati generali


def valori_dati(tipo: TipoVoce, oggetto: Any) -> dict[str, str]:
    """I dati generali di una voce, pronti per le caselle del modulo."""
    risultato = {}
    for c in tipo.campi:
        if c.nome == "societa":
            valore = oggetto.societa.nome if oggetto.societa else None
        else:
            valore = getattr(oggetto, c.nome)
        risultato[c.nome] = valore or ""
    return risultato


def leggi_testi(
    tipo: TipoVoce, inseriti: dict[str, str], attuale: Any = None
) -> tuple[dict[str, str | None], dict[str, str]]:
    """Controlla i dati generali. Un campo non inviato vale vuoto.

    Per il campo a scelta vale solo uno stato dell'elenco (o quello già salvato).
    """
    valori: dict[str, str | None] = {}
    errori: dict[str, str] = {}
    for c in tipo.campi:
        testo = inseriti.get(c.nome, "").strip()
        if c.tipo == "testo":
            testo = re.sub(r"\s+", " ", testo)
        if not testo and c.obbligatorio:
            errori[c.nome] = "Campo obbligatorio."
        elif len(testo) > c.massimo:
            errori[c.nome] = f"Al massimo {c.massimo} caratteri."
        elif (
            c.tipo == "scelta"
            and testo
            and testo not in STATI
            and testo != getattr(attuale, c.nome, None)
        ):
            errori[c.nome] = "Scegliete uno stato dall'elenco."
        valori[c.nome] = testo or None
    return valori, errori


def _societa(sessione: Session, nome: str) -> Societa:
    """La società con questo nome (senza badare a maiuscole), creandola se non c'è."""
    for s in sessione.scalars(select(Societa)):
        if normalizza(s.nome) == normalizza(nome):
            return s
    nuova = Societa(nome=nome)
    sessione.add(nuova)
    return nuova


def _ha_utenti(sessione: Session, servizio: Servizio) -> bool:
    return bool(
        sessione.scalar(
            select(func.count())
            .select_from(Assegnazione)
            .where(Assegnazione.servizio_id == servizio.id)
        )
    )


def _spostamento_servizio(
    sessione: Session, voce: VoceSoftware, prodotto: str, fornitore: str | None
) -> tuple[Servizio | None, Servizio | None, str | None]:
    """Cosa succede agli utenti se si cambia nome o fornitore di un software.

    Restituisce (servizio da rinominare, servizio da eliminare perché vuoto, errore).
    Gli utenti si ritrovano dal nome: se la voce è l'ultima con quel nome, il suo elenco
    la segue; se il software è anche in altre società, l'elenco resta con le altre.
    """
    vecchia = chiave_servizio(voce.prodotto, voce.fornitore)
    nuova = chiave_servizio(prodotto, fornitore)
    if vecchia == nuova:
        return None, None, None
    ci_sono_altre = any(
        v.id != voce.id and chiave_servizio(v.prodotto, v.fornitore) == vecchia
        for v in sessione.scalars(select(VoceSoftware))
    )
    servizio = sessione.scalar(select(Servizio).where(Servizio.chiave == vecchia))
    if ci_sono_altre or servizio is None:
        return None, None, None
    esistente = sessione.scalar(select(Servizio).where(Servizio.chiave == nuova))
    if esistente is None:
        return servizio, None, None
    if _ha_utenti(sessione, esistente) and _ha_utenti(sessione, servizio):
        return (
            None,
            None,
            "Esiste già un software con questo nome e fornitore con i suoi utenti: non posso "
            "unire i due elenchi. Togliete gli utenti da uno dei due o scegliete un altro nome.",
        )
    if _ha_utenti(sessione, servizio):
        return servizio, esistente, None  # l'elenco della voce prende il posto di quello vuoto
    return None, servizio, None  # l'elenco vuoto non serve più


def controlla_nome_software(
    sessione: Session, voce: VoceSoftware, valori: dict[str, str | None]
) -> str | None:
    """Errore da mostrare se il cambio di nome fa incontrare due elenchi di utenti."""
    return _spostamento_servizio(sessione, voce, valori["prodotto"] or "", valori["fornitore"])[2]


def _storico(sessione: Session, tipo: TipoVoce, oggetto: Any, utente: str, campo: str, prima, dopo):
    sessione.add(
        Modifica(
            utente=utente,
            entita=tipo.entita,
            entita_id=oggetto.id,
            campo=campo,
            prima=prima,
            dopo=dopo,
        )
    )


def applica_dati(
    sessione: Session,
    tipo: TipoVoce,
    oggetto: Any,
    valori: dict[str, str | None],
    utente: str,
) -> None:
    """Salva i dati generali di una voce, con una riga di storico per ogni campo cambiato."""
    if tipo is TIPO_SOFTWARE:
        da_rinominare, da_eliminare, _ = _spostamento_servizio(
            sessione, oggetto, valori["prodotto"] or "", valori["fornitore"]
        )
        if da_eliminare is not None:
            sessione.delete(da_eliminare)
            sessione.flush()
        if da_rinominare is not None:
            da_rinominare.chiave = chiave_servizio(valori["prodotto"], valori["fornitore"])
            da_rinominare.prodotto = valori["prodotto"] or ""
            da_rinominare.fornitore = valori["fornitore"]
    for c in tipo.campi:
        nuovo = valori[c.nome]
        if c.nome == "societa":
            vecchio = oggetto.societa.nome if oggetto.societa else None
            if normalizza(vecchio) == normalizza(nuovo):
                continue
            oggetto.societa = _societa(sessione, nuovo or "")
            nuovo = oggetto.societa.nome
        else:
            vecchio = getattr(oggetto, c.nome)
            if vecchio == nuovo:
                continue
            setattr(oggetto, c.nome, nuovo)
        _storico(sessione, tipo, oggetto, utente, c.nome, vecchio, nuovo)


def crea_voce(
    sessione: Session,
    tipo: TipoVoce,
    valori: dict[str, str | None],
    importi: dict[str, Decimal | None],
    utente: str,
) -> Any:
    """Aggiunge una voce nuova, scritta a mano. Il budget non la cancellerà."""
    campi = {c.nome: valori[c.nome] for c in tipo.campi if c.nome != "societa"}
    oggetto = tipo.modello(
        **campi,
        **importi,
        societa=_societa(sessione, valori["societa"] or ""),
        valori_originali={},
    )
    sessione.add(oggetto)
    sessione.flush()
    _storico(sessione, tipo, oggetto, utente, "creata", None, "creata a mano nell'app")
    return oggetto


# --------------------------------------------------------------------- estrazione


def estrai_budget(sessione: Session) -> bytes:
    """File Excel con i due fogli del budget, nello stesso formato che l'app sa importare."""
    cartella = openpyxl.Workbook()
    cartella.remove(cartella.active)
    for tipo in (TIPO_SOFTWARE, TIPO_ATTIVITA):
        definizione = tipo.definizione
        foglio = cartella.create_sheet(definizione.nome)
        foglio.append([f"{definizione.nome.upper()} · BUDGET (EUR)"])
        foglio.append([f"Estratto dalla Piattaforma IT il {formati.data_it(formati.oggi())}"])
        foglio.append([])
        foglio.append([c.intestazione for c in definizione.colonne])
        for cella in foglio[4]:
            cella.font = Font(bold=True)

        campi = [c.campo for c in definizione.colonne]
        totali = {campo: Decimal(0) for campo in definizione.colonne_totali}
        for oggetto in sessione.scalars(select(tipo.modello).order_by(tipo.modello.id)):
            riga = []
            for campo in campi:
                valore = (
                    oggetto.societa.nome
                    if campo == "societa" and oggetto.societa
                    else (None if campo == "societa" else getattr(oggetto, campo))
                )
                if campo in totali and valore is not None:
                    totali[campo] += valore
                riga.append(float(valore) if isinstance(valore, Decimal) else valore)
            foglio.append(riga)

        posizioni_totali = [campi.index(c) for c in definizione.colonne_totali]
        riga_totale: list[Any] = [None] * len(campi)
        riga_totale[max(i for i in range(min(posizioni_totali)))] = "TOTALE"
        for campo, posizione in zip(definizione.colonne_totali, posizioni_totali, strict=True):
            riga_totale[posizione] = float(totali[campo])
        foglio.append([])
        foglio.append(riga_totale)
        for cella in foglio[foglio.max_row]:
            cella.font = Font(bold=True)

        foglio.freeze_panes = "A5"
        for riga in foglio.iter_rows(min_row=5):
            for cella in riga:
                if isinstance(cella.value, float):
                    cella.number_format = "#,##0.##"
                elif isinstance(cella.value, date):
                    cella.number_format = "DD/MM/YYYY"
        for colonna in foglio.iter_cols(min_row=4):
            larghezza = max(len(str(c.value or "")) for c in colonna)
            foglio.column_dimensions[colonna[0].column_letter].width = min(
                max(larghezza + 2, 10), 50
            )
    buffer = io.BytesIO()
    cartella.save(buffer)
    return buffer.getvalue()
