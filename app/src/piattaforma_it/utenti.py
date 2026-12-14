"""Utenti e licenze di ogni software: inserimento a mano e import da Excel.

Regole:
- un software ("servizio") si collega alle righe del budget con lo stesso prodotto e
  fornitore: gli utenti restano quando si reimporta il budget;
- un'assegnazione è attiva finché non viene tolta; chi viene tolto resta tra gli ex utenti;
- import: per ogni software presente nel file, il file è l'elenco completo dei suoi utenti
  (chi non c'è viene tolto; le celle vuote non cancellano i dati già presenti); gli altri
  software non cambiano;
- nessun valore viene inventato: ciò che non si riesce a leggere genera un errore o un avviso.
"""

from __future__ import annotations

import io
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import openpyxl
from openpyxl.styles import Font
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .formati import oggi
from .importa_budget import (
    Avviso,
    ErroreImport,
    _data,
    _originale,
    _testo,
    apri_excel,
    normalizza,
    righe_foglio,
)
from .modelli import Assegnazione, Modifica, Servizio, Societa, VoceSoftware

FOGLIO = "Utenti"
EMAIL_VALIDA = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
# Voci dello storico modifiche dei software (entità "servizio").
CAMPI_STORICO = {
    "utente_aggiunto": "Utente aggiunto",
    "utente_tolto": "Utente tolto",
    "utenti_importati": "Import utenti",
}


def chiave_testo(testo: object) -> str:
    """Testo per i confronti: senza accenti, maiuscole, spazi e punteggiatura.

    Così «ED S.p.A.» e «ed spa», «Visio_plan» e «Visio plan» si riconoscono come uguali.
    """
    if testo is None:
        return ""
    t = unicodedata.normalize("NFKD", str(testo))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    return re.sub(r"[\W_]+", "", t)


def chiave_servizio(prodotto: object, fornitore: object) -> str:
    return f"{chiave_testo(prodotto)}|{chiave_testo(fornitore)}"


def chiave_utente(nome: str, email: str | None) -> str:
    return email.casefold() if email else f"nome:{chiave_testo(nome)}"


def descrizione(nome: str, licenza: str | None) -> str:
    return f"{nome} · {licenza}" if licenza else nome


def _conta(n: int, singolare: str, plurale: str) -> str:
    return f"{n} {singolare if n == 1 else plurale}"


# --------------------------------------------------------------------- consultazione


def servizio_di(sessione: Session, voce: VoceSoftware, crea: bool = False) -> Servizio | None:
    """Software della riga del budget; con `crea` lo registra se non esiste ancora."""
    chiave = chiave_servizio(voce.prodotto, voce.fornitore)
    servizio = sessione.scalar(select(Servizio).where(Servizio.chiave == chiave))
    if servizio is None and crea:
        servizio = Servizio(chiave=chiave, prodotto=voce.prodotto, fornitore=voce.fornitore)
        sessione.add(servizio)
        sessione.flush()
    return servizio


def assegnazioni(
    sessione: Session, servizio: Servizio | None, attive: bool = True
) -> list[Assegnazione]:
    """Utenti attivi (per licenza e nome) oppure ex utenti (dal più recente)."""
    if servizio is None:
        return []
    query = select(Assegnazione).where(Assegnazione.servizio_id == servizio.id)
    if attive:
        elenco = sessione.scalars(query.where(Assegnazione.al.is_(None))).all()
        return sorted(elenco, key=lambda a: (chiave_testo(a.licenza), chiave_testo(a.utente_nome)))
    query = query.where(Assegnazione.al.is_not(None))
    return list(sessione.scalars(query.order_by(Assegnazione.al.desc(), Assegnazione.id.desc())))


def _attive_per_servizio(sessione: Session) -> dict[int, int]:
    righe = sessione.execute(
        select(Assegnazione.servizio_id, func.count(Assegnazione.id))
        .where(Assegnazione.al.is_(None))
        .group_by(Assegnazione.servizio_id)
    ).all()
    return {servizio_id: numero for servizio_id, numero in righe}


def utenti_per_voce(sessione: Session, voci: list[VoceSoftware]) -> dict[int, int]:
    """Numero di utenti attivi per ogni riga del budget."""
    conteggi = _attive_per_servizio(sessione)
    per_chiave = {
        s.chiave: conteggi[s.id]
        for s in sessione.scalars(select(Servizio).where(Servizio.id.in_(list(conteggi))))
    }
    return {v.id: per_chiave.get(chiave_servizio(v.prodotto, v.fornitore), 0) for v in voci}


def utenti_attivi_totali(sessione: Session) -> int:
    return sum(_attive_per_servizio(sessione).values())


def servizi_senza_budget(
    sessione: Session, chiavi_budget: set[str] | None = None
) -> list[tuple[Servizio, int]]:
    """Software con utenti attivi che non corrispondono a nessuna riga del budget."""
    if chiavi_budget is None:
        chiavi_budget = {
            chiave_servizio(prodotto, fornitore)
            for prodotto, fornitore in sessione.execute(
                select(VoceSoftware.prodotto, VoceSoftware.fornitore)
            )
        }
    conteggi = _attive_per_servizio(sessione)
    servizi = sessione.scalars(select(Servizio).where(Servizio.id.in_(list(conteggi)))).all()
    scollegati = [(s, conteggi[s.id]) for s in servizi if s.chiave not in chiavi_budget]
    return sorted(scollegati, key=lambda x: chiave_testo(x[0].prodotto))


# ------------------------------------------------------------------ inserimento a mano


@dataclass(frozen=True)
class DatiUtente:
    nome: str
    email: str | None
    societa_id: int | None
    licenza: str | None
    dal: date | None
    note: str | None
    ruolo: str | None = None
    ultimo_accesso: date | None = None

    @property
    def chiave(self) -> tuple[str, str]:
        """Stessa persona e stessa licenza: è la stessa assegnazione."""
        return chiave_utente(self.nome, self.email), chiave_testo(self.licenza)


def valida_utente(
    sessione: Session, servizio: Servizio | None, inseriti: dict[str, str]
) -> tuple[DatiUtente | None, dict[str, str]]:
    """Controlla i dati del modulo "Aggiungi un utente": (dati, errori per campo)."""
    errori: dict[str, str] = {}
    nome = " ".join(inseriti.get("nome", "").split())[:200]
    email = inseriti.get("email", "").strip().lower()
    if not nome:
        errori["nome"] = "Inserite nome e cognome."
    if email and (len(email) > 254 or not EMAIL_VALIDA.fullmatch(email)):
        errori["email"] = "Email non valida."

    societa_id = None
    if inseriti.get("societa"):
        try:
            societa_id = int(inseriti["societa"])
        except ValueError:
            societa_id = None
        if societa_id is None or sessione.get(Societa, societa_id) is None:
            errori["societa"] = "Scegliete una società dall'elenco."

    dal = None
    if inseriti.get("dal", "").strip():
        try:
            dal = date.fromisoformat(inseriti["dal"].strip())
        except ValueError:
            errori["dal"] = "Data non valida."

    ultimo_accesso = None
    if inseriti.get("ultimo_accesso", "").strip():
        try:
            ultimo_accesso = date.fromisoformat(inseriti["ultimo_accesso"].strip())
        except ValueError:
            errori["ultimo_accesso"] = "Data non valida."

    dati = DatiUtente(
        nome=nome,
        email=email or None,
        societa_id=societa_id,
        licenza=" ".join(inseriti.get("licenza", "").split())[:200] or None,
        dal=dal,
        note=inseriti.get("note", "").strip()[:1000] or None,
        ruolo=" ".join(inseriti.get("ruolo", "").split())[:100] or None,
        ultimo_accesso=ultimo_accesso,
    )
    if not errori:
        for a in assegnazioni(sessione, servizio):
            if (a.utente_chiave, chiave_testo(a.licenza)) == dati.chiave:
                errori["nome"] = f"{a.utente_nome} ha già questa licenza."
                break
    return (None, errori) if errori else (dati, {})


def aggiungi_utente(
    sessione: Session,
    servizio: Servizio,
    dati: DatiUtente,
    utente: str,
    fonte: str = "a mano",
    originali: dict[str, Any] | None = None,
    storico: bool = True,
) -> Assegnazione:
    assegnazione = Assegnazione(
        servizio_id=servizio.id,
        utente_nome=dati.nome,
        utente_email=dati.email,
        utente_chiave=chiave_utente(dati.nome, dati.email),
        societa_id=dati.societa_id,
        licenza=dati.licenza,
        ruolo=dati.ruolo,
        dal=dati.dal,
        ultimo_accesso=dati.ultimo_accesso,
        fonte=fonte[:300],
        note=dati.note,
        valori_originali=originali or {},
        creata_da=utente,
    )
    sessione.add(assegnazione)
    if storico:
        sessione.add(
            Modifica(
                utente=utente,
                entita="servizio",
                entita_id=servizio.id,
                campo="utente_aggiunto",
                prima=None,
                dopo=descrizione(dati.nome, dati.licenza),
            )
        )
    return assegnazione


def togli_utente(sessione: Session, assegnazione: Assegnazione, utente: str) -> None:
    """L'utente non ha più la licenza: resta tra gli ex utenti con la data di oggi."""
    assegnazione.al = oggi()
    sessione.add(
        Modifica(
            utente=utente,
            entita="servizio",
            entita_id=assegnazione.servizio_id,
            campo="utente_tolto",
            prima=descrizione(assegnazione.utente_nome, assegnazione.licenza),
            dopo=None,
        )
    )


# ------------------------------------------------------------------------ import Excel


@dataclass(frozen=True)
class ColonnaUtenti:
    campo: str
    titoli: tuple[str, ...]  # titoli accettati; il primo è quello del modello
    obbligatoria: bool
    spiegazione: str


COLONNE = (
    ColonnaUtenti(
        "software",
        ("Software", "Prodotto / Licenza", "Prodotto"),
        True,
        "Nome del software come nel budget: vedete il foglio «Software del budget».",
    ),
    ColonnaUtenti(
        "fornitore",
        ("Fornitore", "Vendor"),
        False,
        "Serve solo se lo stesso nome è nel budget con più fornitori (es. VPN).",
    ),
    ColonnaUtenti("nome", ("Utente", "Nome e cognome", "Nome"), True, "Nome e cognome."),
    ColonnaUtenti(
        "email",
        ("Email", "E-mail", "Mail"),
        False,
        "Consigliata: riconosce la persona da un import all'altro anche se il nome è scritto "
        "in modo diverso.",
    ),
    ColonnaUtenti(
        "societa", ("Società", "Societa"), False, "Società della persona, scritta come nel budget."
    ),
    ColonnaUtenti(
        "licenza",
        ("Licenza", "Tipo licenza", "Piano", "Edizione"),
        False,
        "Licenza o piano della persona, es. «Pro», «Standard», «Business Premium».",
    ),
    ColonnaUtenti(
        "ruolo",
        ("User role", "Ruolo", "Ruolo utente", "Role"),
        False,
        "Ruolo della persona nel software, es. «Admin», «Member».",
    ),
    ColonnaUtenti(
        "dal",
        ("Dal", "Data assegnazione"),
        False,
        "Data da cui ha la licenza: gg/mm/aaaa oppure aaaa-mm-gg, anche con l'ora "
        "(es. 2024-02-12 11:56:23 UTC).",
    ),
    ColonnaUtenti(
        "ultimo_accesso",
        ("Last Access", "Ultimo accesso", "Last login", "Ultimo login"),
        False,
        "Data dell'ultimo accesso al software, nello stesso formato di «Dal».",
    ),
    ColonnaUtenti("note", ("Note",), False, "Testo libero."),
)


@dataclass
class RigaUtente:
    riga: int
    dati: DatiUtente
    originali: dict[str, Any]


@dataclass
class PianoServizio:
    """Cosa cambia per un software presente nel file."""

    chiave: str
    prodotto: str
    fornitore: str | None
    righe: list[RigaUtente] = field(default_factory=list)
    nuovi: list[RigaUtente] = field(default_factory=list)
    tolti: list[Assegnazione] = field(default_factory=list)
    aggiornati: list[tuple[Assegnazione, dict[str, Any]]] = field(default_factory=list)
    invariati: int = 0


@dataclass
class EsitoUtenti:
    nome_file: str
    foglio: str
    piani: list[PianoServizio]
    avvisi: list[Avviso]
    fogli_non_letti: list[str]

    @property
    def errori(self) -> list[Avviso]:
        return [a for a in self.avvisi if a.gravita == "errore"]

    @property
    def righe(self) -> int:
        return sum(len(p.righe) for p in self.piani)

    @property
    def nuovi(self) -> int:
        return sum(len(p.nuovi) for p in self.piani)

    @property
    def tolti(self) -> int:
        return sum(len(p.tolti) for p in self.piani)

    @property
    def aggiornati(self) -> int:
        return sum(len(p.aggiornati) for p in self.piani)

    @property
    def invariati(self) -> int:
        return sum(p.invariati for p in self.piani)


def _trova_intestazione(righe: list[tuple[Any, ...]], foglio: str) -> tuple[int, dict[str, int]]:
    for indice, riga in enumerate(righe[:20]):
        titoli = {normalizza(v): pos for pos, v in enumerate(riga) if normalizza(v)}
        posizioni: dict[str, int] = {}
        for colonna in COLONNE:
            for titolo in colonna.titoli:
                if normalizza(titolo) in titoli:
                    posizioni[colonna.campo] = titoli[normalizza(titolo)]
                    break
        if all(c.campo in posizioni for c in COLONNE if c.obbligatoria):
            return indice, posizioni
    raise ErroreImport(
        f"Foglio «{foglio}»: non trovo la riga di intestazione con le colonne «Software» e "
        "«Utente». Usate il modello scaricabile dalla pagina Importa Excel."
    )


def _cambi(assegnazione: Assegnazione, dati: DatiUtente) -> dict[str, Any]:
    """Campi da aggiornare: le celle vuote del file non cancellano i dati già presenti."""
    nuovi = {
        "utente_nome": dati.nome,
        "utente_email": dati.email,
        "societa_id": dati.societa_id,
        "licenza": dati.licenza,
        "ruolo": dati.ruolo,
        "dal": dati.dal,
        "ultimo_accesso": dati.ultimo_accesso,
        "note": dati.note,
    }
    return {
        campo: valore
        for campo, valore in nuovi.items()
        if valore is not None and getattr(assegnazione, campo) != valore
    }


def leggi_file_utenti(sessione: Session, contenuto: bytes, nome_file: str) -> EsitoUtenti:
    """Legge il file e calcola cosa cambierebbe, senza salvare nulla (anteprima)."""
    cartella = apri_excel(contenuto)
    try:
        nomi = list(cartella.sheetnames)
        per_nome = {normalizza(n): n for n in nomi}
        if normalizza(FOGLIO) in per_nome:
            nome_foglio = per_nome[normalizza(FOGLIO)]
        elif len(nomi) == 1:
            nome_foglio = nomi[0]
        else:
            raise ErroreImport(
                f"Nel file manca il foglio «{FOGLIO}»: usate il modello scaricabile dalla "
                "pagina Importa Excel."
            )
        righe = righe_foglio(cartella[nome_foglio])
    finally:
        cartella.close()
    non_letti = [n for n in nomi if n != nome_foglio]
    indice_intestazione, posizioni = _trova_intestazione(righe, nome_foglio)

    # Software del budget attuale, raggruppati per nome (senza accenti e maiuscole).
    voci_per_nome: dict[str, dict[str, VoceSoftware]] = defaultdict(dict)
    for voce in sessione.scalars(select(VoceSoftware).order_by(VoceSoftware.id)):
        chiave = chiave_servizio(voce.prodotto, voce.fornitore)
        voci_per_nome[chiave_testo(voce.prodotto)].setdefault(chiave, voce)
    societa = {chiave_testo(s.nome): s for s in sessione.scalars(select(Societa))}

    avvisi: list[Avviso] = []
    piani: dict[str, PianoServizio] = {}
    gia_lette: dict[tuple[str, tuple[str, str]], int] = {}

    for indice in range(indice_intestazione + 1, len(righe)):
        riga = righe[indice]
        numero = indice + 1
        if not any(v is not None and str(v).strip() for v in riga):
            continue

        def avviso(messaggio: str, gravita: str = "attenzione", numero: int = numero) -> None:
            avvisi.append(Avviso(nome_foglio, numero, messaggio, gravita))

        grezzi = {
            c.campo: riga[posizioni[c.campo]]
            if c.campo in posizioni and posizioni[c.campo] < len(riga)
            else None
            for c in COLONNE
        }
        originali = {
            c.titoli[0]: _originale(grezzi[c.campo]) for c in COLONNE if grezzi[c.campo] is not None
        }
        software = _testo(grezzi["software"])
        fornitore = _testo(grezzi["fornitore"])
        nome = _testo(grezzi["nome"])
        email = (_testo(grezzi["email"]) or "").lower() or None
        valida = True
        if not software:
            avviso("Manca il software: riga non importata.", "errore")
            valida = False
        if not nome:
            avviso("Manca il nome dell'utente: riga non importata.", "errore")
            valida = False
        if email and (len(email) > 254 or not EMAIL_VALIDA.fullmatch(email)):
            avviso(f"Email non valida («{email}»): correggetela o lasciatela vuota.", "errore")
            valida = False

        voce = None
        if software:
            candidati = voci_per_nome.get(chiave_testo(software), {})
            scelti = candidati
            if fornitore:
                scelti = {
                    k: v
                    for k, v in candidati.items()
                    if chiave_testo(v.fornitore) == chiave_testo(fornitore)
                }
            if len(scelti) == 1:
                voce = next(iter(scelti.values()))
            elif not candidati:
                avviso(
                    f"Il software «{software}» non è nel budget attuale: controllate il nome "
                    "nel foglio «Software del budget» del modello.",
                    "errore",
                )
            elif not scelti:
                nel_budget = ", ".join(
                    sorted(
                        f"«{v.fornitore}»" if v.fornitore else "vuoto" for v in candidati.values()
                    )
                )
                avviso(
                    f"«{software}» è nel budget con fornitore {nel_budget}, non «{fornitore}».",
                    "errore",
                )
            else:
                fornitori = ", ".join(
                    sorted(v.fornitore or "senza fornitore" for v in scelti.values())
                )
                avviso(
                    f"«{software}» è nel budget con più fornitori ({fornitori}): indicate il "
                    "fornitore nella colonna «Fornitore».",
                    "errore",
                )

        societa_id = None
        if testo_societa := _testo(grezzi["societa"]):
            trovata = societa.get(chiave_testo(testo_societa))
            if trovata is None:
                avviso(f"Società «{testo_societa}» non trovata nel budget: il campo resta vuoto.")
            else:
                societa_id = trovata.id
        dal, errore_data = _data(grezzi["dal"])
        if errore_data:
            avviso(f"«Dal»: {errore_data}, il campo resta vuoto.")
        ultimo_accesso, errore_accesso = _data(grezzi["ultimo_accesso"])
        if errore_accesso:
            avviso(f"«Last Access»: {errore_accesso}, il campo resta vuoto.")
        if not valida or voce is None:
            continue

        licenza = _testo(grezzi["licenza"])
        note = _testo(grezzi["note"])
        ruolo = _testo(grezzi["ruolo"])
        dati = DatiUtente(
            nome=nome[:200],
            email=email,
            societa_id=societa_id,
            licenza=licenza[:200] if licenza else None,
            dal=dal,
            note=note[:1000] if note else None,
            ruolo=ruolo[:100] if ruolo else None,
            ultimo_accesso=ultimo_accesso,
        )
        chiave = chiave_servizio(voce.prodotto, voce.fornitore)
        if prima := gia_lette.get((chiave, dati.chiave)):
            avviso(f"Stesso utente e stessa licenza della riga {prima}: contata una volta.")
            continue
        gia_lette[(chiave, dati.chiave)] = numero
        piano = piani.setdefault(chiave, PianoServizio(chiave, voce.prodotto, voce.fornitore))
        piano.righe.append(RigaUtente(numero, dati, originali))

    servizi = {
        s.chiave: s
        for s in sessione.scalars(select(Servizio).where(Servizio.chiave.in_(list(piani))))
    }
    for chiave, piano in piani.items():
        attuali = {
            (a.utente_chiave, chiave_testo(a.licenza)): a
            for a in assegnazioni(sessione, servizi.get(chiave))
        }
        nel_file = set()
        for riga_letta in piano.righe:
            nel_file.add(riga_letta.dati.chiave)
            attuale = attuali.get(riga_letta.dati.chiave)
            if attuale is None:
                piano.nuovi.append(riga_letta)
            elif cambi := _cambi(attuale, riga_letta.dati):
                piano.aggiornati.append((attuale, cambi))
            else:
                piano.invariati += 1
        piano.tolti = [a for k, a in attuali.items() if k not in nel_file]

    ordinati = sorted(piani.values(), key=lambda p: (chiave_testo(p.prodotto), p.chiave))
    return EsitoUtenti(nome_file, nome_foglio, ordinati, avvisi, non_letti)


def salva_import_utenti(sessione: Session, esito: EsitoUtenti, utente: str) -> None:
    if esito.errori:
        raise ErroreImport("Il file ha errori: correggeteli prima di importare.")
    fonte = f"import: {esito.nome_file}"
    giorno = oggi()
    for piano in esito.piani:
        servizio = sessione.scalar(select(Servizio).where(Servizio.chiave == piano.chiave))
        if servizio is None:
            servizio = Servizio(
                chiave=piano.chiave, prodotto=piano.prodotto, fornitore=piano.fornitore
            )
            sessione.add(servizio)
            sessione.flush()
        for riga_letta in piano.nuovi:
            aggiungi_utente(
                sessione, servizio, riga_letta.dati, utente, fonte, riga_letta.originali, False
            )
        for assegnazione in piano.tolti:
            assegnazione.al = giorno
        for assegnazione, cambi in piano.aggiornati:
            for campo, valore in cambi.items():
                setattr(assegnazione, campo, valore)
        riepilogo = ", ".join(
            (
                _conta(len(piano.nuovi), "aggiunto", "aggiunti"),
                _conta(len(piano.tolti), "tolto", "tolti"),
                _conta(len(piano.aggiornati), "aggiornato", "aggiornati"),
                _conta(piano.invariati, "invariato", "invariati"),
            )
        )
        sessione.add(
            Modifica(
                utente=utente,
                entita="servizio",
                entita_id=servizio.id,
                campo="utenti_importati",
                prima=None,
                dopo=f"{esito.nome_file}: {riepilogo}",
            )
        )


def crea_modello(sessione: Session) -> bytes:
    """Modello Excel: foglio "Utenti" vuoto, istruzioni e software del budget attuale."""
    cartella = openpyxl.Workbook()
    foglio = cartella.active
    foglio.title = FOGLIO
    foglio.append([c.titoli[0] for c in COLONNE])
    for cella, larghezza in zip(foglio[1], (28, 20, 26, 32, 22, 22, 14, 14, 14, 30), strict=True):
        cella.font = Font(bold=True)
        foglio.column_dimensions[cella.column_letter].width = larghezza
    foglio.freeze_panes = "A2"

    istruzioni = cartella.create_sheet("Istruzioni")
    for riga in (
        ["Come compilare il foglio «Utenti»"],
        [],
        ["Una riga per ogni persona e licenza: chi ha due licenze dello stesso software ha "
         "due righe."],
        ["Per ogni software presente nel file, l'elenco sostituisce quello attuale: chi non è nel "
         "file viene tolto (resta tra gli ex utenti, con la data)."],
        ["I software che non sono nel file non cambiano. Le celle vuote non cancellano i dati già "
         "presenti."],
        ["Prima di salvare, l'app mostra un'anteprima con chi viene aggiunto, aggiornato o tolto."],
        [],
        ["Colonna", "Obbligatoria", "Cosa inserire"],
        *[[c.titoli[0], "sì" if c.obbligatoria else "no", c.spiegazione] for c in COLONNE],
    ):  # fmt: skip
        istruzioni.append(riga)
    istruzioni["A1"].font = Font(bold=True, size=13)
    for cella in istruzioni[8]:
        cella.font = Font(bold=True)
    istruzioni.column_dimensions["A"].width = 22
    istruzioni.column_dimensions["B"].width = 13
    istruzioni.column_dimensions["C"].width = 90

    elenco = cartella.create_sheet("Software del budget")
    elenco.append(["Software", "Fornitore", "Società", "Utenti registrati"])
    for cella in elenco[1]:
        cella.font = Font(bold=True)
    voci = sessione.scalars(select(VoceSoftware).order_by(VoceSoftware.prodotto)).all()
    conteggi = utenti_per_voce(sessione, list(voci))
    per_chiave: dict[str, list[VoceSoftware]] = defaultdict(list)
    for voce in voci:
        per_chiave[chiave_servizio(voce.prodotto, voce.fornitore)].append(voce)
    for gruppo in sorted(per_chiave.values(), key=lambda g: chiave_testo(g[0].prodotto)):
        societa = sorted({v.societa.nome for v in gruppo if v.societa})
        elenco.append(
            [gruppo[0].prodotto, gruppo[0].fornitore, ", ".join(societa), conteggi[gruppo[0].id]]
        )
    for colonna, larghezza in zip("ABCD", (40, 28, 40, 16), strict=True):
        elenco.column_dimensions[colonna].width = larghezza
    elenco.freeze_panes = "A2"

    buffer = io.BytesIO()
    cartella.save(buffer)
    return buffer.getvalue()
