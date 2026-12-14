"""Controlli sui dati: segnalano cosa verificare o completare, senza cambiare nulla."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .formati import euro, numero
from .importa_budget import TOLLERANZA, normalizza
from .modelli import Attivita, VoceSoftware
from .utenti import servizi_senza_budget

# Tipo di controllo -> (titolo, categoria). Le categorie: "verificare" sono dati
# incoerenti da chiarire con chi ha compilato il file, "completare" sono dati mancanti.
TIPI: dict[str, tuple[str, str]] = {
    "budget_incoerente": ("Budget diverso da quantità × costo unitario", "verificare"),
    "qta_non_intera": ("Quantità non intera", "verificare"),
    "doppio_conteggio": ("Stessa attività in più fogli di origine", "verificare"),
    "utenti_senza_budget": ("Utenti su software non più nel budget", "verificare"),
    "rinnovo_mancante": ("Data di rinnovo mancante", "completare"),
    "responsabile_mancante": ("Responsabile mancante", "completare"),
}


@dataclass(frozen=True)
class Segnalazione:
    tipo: str
    messaggio: str
    entita: str  # "voce_software", "attivita" oppure "servizio"
    entita_id: int
    nome: str
    societa: str | None
    breve: str | None = None  # versione corta per gli elenchi

    @property
    def titolo(self) -> str:
        return TIPI[self.tipo][0]

    @property
    def categoria(self) -> str:
        return TIPI[self.tipo][1]


def controlla_software(voce: VoceSoftware) -> list[Segnalazione]:
    risultato: list[Segnalazione] = []
    societa = voce.societa.nome if voce.societa else None
    nome = voce.prodotto
    if voce.fornitore and normalizza(voce.fornitore) != normalizza(voce.prodotto):
        nome = f"{voce.prodotto} · {voce.fornitore}"

    def segnala(tipo: str, messaggio: str) -> None:
        risultato.append(Segnalazione(tipo, messaggio, "voce_software", voce.id, nome, societa))

    for anno, quantita, budget in (
        (2026, voce.qta_2026, voce.budget_2026_eur),
        (2027, voce.qta_2027, voce.budget_2027_eur),
    ):
        if quantita is not None and quantita != quantita.to_integral_value():
            segnala(
                "qta_non_intera",
                f"Quantità {anno} = {numero(quantita)}: non è un numero intero di licenze. "
                "È una stima? Serve il numero reale.",
            )
        if quantita is None or voce.costo_unitario_eur is None:
            continue
        atteso = quantita * voce.costo_unitario_eur
        calcolo = f"{numero(quantita)} × {euro(voce.costo_unitario_eur)} = {euro(atteso)}"
        if budget is None:
            if atteso != 0:
                segnala("budget_incoerente", f"Budget {anno} vuoto, ma {calcolo}.")
        elif abs(budget - atteso) > TOLLERANZA:
            segnala("budget_incoerente", f"Budget {anno} {euro(budget)}, ma {calcolo}.")

    if voce.data_rinnovo is None:
        nel_file = (voce.valori_originali or {}).get("Data rinnovo")
        dettaglio = f" Nel file c'è scritto «{nel_file}»." if nel_file else ""
        segnala("rinnovo_mancante", f"Data di rinnovo non inserita.{dettaglio}")
    if not voce.responsabile:
        segnala("responsabile_mancante", "Responsabile (owner) non inserito.")
    return risultato


def controlla_attivita(elenco: Iterable[Attivita]) -> list[Segnalazione]:
    """Segnala la stessa attività, per la stessa società, in più fogli di origine."""
    gruppi: dict[tuple[str, int | None], list[Attivita]] = defaultdict(list)
    for attivita in elenco:
        gruppi[(normalizza(attivita.nome), attivita.societa_id)].append(attivita)

    risultato: list[Segnalazione] = []
    for membri in gruppi.values():
        origini = {m.origine for m in membri}
        if len(origini) < 2:
            continue
        for attivita in membri:
            altre = [m for m in membri if m.origine != attivita.origine]
            dettaglio = ", ".join(
                f"{m.origine} ({euro(m.budget_2027_eur or Decimal(0))} nel 2027)" for m in altre
            )
            origini_altre = ", ".join(sorted({str(m.origine) for m in altre}))
            risultato.append(
                Segnalazione(
                    "doppio_conteggio",
                    f"Presente anche con origine {dettaglio}: verificare che non sia contata "
                    "due volte nel totale.",
                    "attivita",
                    attivita.id,
                    attivita.nome,
                    attivita.societa.nome if attivita.societa else None,
                    breve=f"Anche con origine {origini_altre}: possibile doppio conteggio",
                )
            )
    return risultato


def tutti_i_controlli(sessione: Session) -> list[Segnalazione]:
    voci = sessione.scalars(select(VoceSoftware).order_by(VoceSoftware.id)).all()
    attivita = sessione.scalars(select(Attivita).order_by(Attivita.id)).all()
    segnalazioni = [s for voce in voci for s in controlla_software(voce)]
    segnalazioni += controlla_attivita(attivita)
    for servizio, n_utenti in servizi_senza_budget(sessione):
        quanti = "1 utente registrato" if n_utenti == 1 else f"{n_utenti} utenti registrati"
        segnalazioni.append(
            Segnalazione(
                "utenti_senza_budget",
                f"{quanti}, ma il software non è nel budget attuale con questo nome e "
                "fornitore: correggete il nome nel file del budget e reimportatelo per "
                "ricollegare gli utenti.",
                "servizio",
                servizio.id,
                f"{servizio.prodotto} · {servizio.fornitore}"
                if servizio.fornitore
                else servizio.prodotto,
                None,
            )
        )
    ordine = list(TIPI)
    return sorted(segnalazioni, key=lambda s: ordine.index(s.tipo))
