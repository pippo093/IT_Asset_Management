"""Import del file Excel del budget IT: fogli "Software e Licenze" e "Attività".

Regole:
- si leggono solo questi due fogli, gli altri non vengono aperti;
- le colonne si riconoscono dal titolo (riga di intestazione), non dalla posizione;
- si legge fino alla riga TOTALE e si controlla che i totali calcolati coincidano;
- nessun valore viene inventato: ciò che non si riesce a leggere resta vuoto e genera
  un avviso, con il valore originale conservato nella voce.
"""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
import warnings
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from .formati import FUSO_ORARIO, euro
from .modelli import Attivita, Importazione, Modifica, Societa, VoceSoftware

TOLLERANZA = Decimal("0.5")
MAX_RIGHE = 5000
# Entità del budget: le loro modifiche fatte nell'app sopravvivono a un nuovo import.
ENTITA_DEL_BUDGET = ("voce_software", "attivita")
# Limite sul contenuto decompresso dell'xlsx (protezione da file anomali).
MAX_DECOMPRESSO = 100 * 1024 * 1024


class ErroreImport(Exception):
    """Il file non si può importare (formato, fogli o colonne mancanti)."""


@dataclass(frozen=True)
class Colonna:
    intestazione: str
    campo: str
    tipo: str  # "testo", "numero" oppure "data"
    obbligatoria: bool = False


@dataclass(frozen=True)
class DefinizioneFoglio:
    chiave: str
    nome: str
    campo_nome: str
    colonne: tuple[Colonna, ...]
    colonne_totali: tuple[str, ...]


SOFTWARE = DefinizioneFoglio(
    chiave="software",
    nome="Software e Licenze",
    campo_nome="prodotto",
    colonne=(
        Colonna("Origine", "origine", "testo"),
        Colonna("Società", "societa", "testo", obbligatoria=True),
        Colonna("Department", "reparto", "testo"),
        Colonna("Prodotto / Licenza", "prodotto", "testo", obbligatoria=True),
        Colonna("Vendor", "fornitore", "testo"),
        Colonna("Tipo licenza", "tipo_licenza", "testo"),
        Colonna("Qty 2026", "qta_2026", "numero"),
        Colonna("Qty 2027", "qta_2027", "numero"),
        Colonna("Costo unit. EUR/anno", "costo_unitario_eur", "numero"),
        Colonna("Budget 2026 EUR", "budget_2026_eur", "numero", obbligatoria=True),
        Colonna("Budget 2027 EUR", "budget_2027_eur", "numero", obbligatoria=True),
        Colonna("Data rinnovo", "data_rinnovo", "data"),
        Colonna("Owner", "responsabile", "testo"),
        Colonna("Status", "stato", "testo"),
        Colonna("Note", "note", "testo"),
    ),
    colonne_totali=("budget_2026_eur", "budget_2027_eur"),
)

ATTIVITA = DefinizioneFoglio(
    chiave="attivita",
    nome="Attività",
    campo_nome="nome",
    colonne=(
        Colonna("Origine", "origine", "testo"),
        Colonna("Società", "societa", "testo", obbligatoria=True),
        Colonna("Department", "reparto", "testo"),
        Colonna("Attività / Progetto", "nome", "testo", obbligatoria=True),
        Colonna("Vendor", "fornitore", "testo"),
        Colonna("Tipologia", "tipologia", "testo"),
        Colonna("CAPEX / OPEX", "capex_opex", "testo"),
        Colonna("Budget 2026 / Act 2026 EUR", "budget_2026_eur", "numero", obbligatoria=True),
        Colonna("Budget 2027 EUR", "budget_2027_eur", "numero", obbligatoria=True),
        Colonna("Note", "note", "testo"),
    ),
    colonne_totali=("budget_2026_eur", "budget_2027_eur"),
)

FOGLI = (SOFTWARE, ATTIVITA)


@dataclass
class Avviso:
    foglio: str
    riga: int | None
    messaggio: str
    gravita: str = "attenzione"  # "errore", "attenzione" oppure "info"

    def come_dict(self) -> dict[str, Any]:
        return {
            "foglio": self.foglio,
            "riga": self.riga,
            "messaggio": self.messaggio,
            "gravita": self.gravita,
        }


@dataclass
class RigaLetta:
    riga: int
    valori: dict[str, Any]
    originali: dict[str, Any]


@dataclass
class EsitoFoglio:
    definizione: DefinizioneFoglio
    righe: list[RigaLetta] = field(default_factory=list)
    totali_file: dict[str, Decimal | None] = field(default_factory=dict)
    totali_calcolati: dict[str, Decimal] = field(default_factory=dict)

    @property
    def totali_coerenti(self) -> bool | None:
        """True se i totali del file coincidono, None se il file non ha la riga TOTALE."""
        if not self.totali_file:
            return None
        for campo, atteso in self.totali_file.items():
            if (
                atteso is None
                or abs(atteso - self.totali_calcolati.get(campo, Decimal(0))) > TOLLERANZA
            ):
                return False
        return True


@dataclass
class EsitoImport:
    nome_file: str
    sha256: str
    fogli: dict[str, EsitoFoglio]
    fogli_non_letti: list[str]
    avvisi: list[Avviso]

    @property
    def software(self) -> EsitoFoglio:
        return self.fogli[SOFTWARE.chiave]

    @property
    def attivita(self) -> EsitoFoglio:
        return self.fogli[ATTIVITA.chiave]

    @property
    def errori(self) -> list[Avviso]:
        return [a for a in self.avvisi if a.gravita == "errore"]


def normalizza(testo: object) -> str:
    if testo is None:
        return ""
    t = unicodedata.normalize("NFKC", str(testo)).casefold()
    return re.sub(r"\s+", " ", t).strip()


def _testo(valore: object) -> str | None:
    if valore is None:
        return None
    if isinstance(valore, date):  # comprende anche datetime
        testo = valore.strftime("%d/%m/%Y")
    elif isinstance(valore, float) and valore.is_integer():
        testo = str(int(valore))
    else:
        testo = str(valore)
    testo = re.sub(r"\s+", " ", testo).strip()
    return testo or None


def _numero(valore: object) -> tuple[Decimal | None, str | None]:
    """Restituisce (numero, errore). Accetta numeri Excel e testi come 1.234,56."""
    if valore is None or (isinstance(valore, str) and not valore.strip()):
        return None, None
    if isinstance(valore, bool):
        return None, f"non è un numero («{valore}»)"
    if isinstance(valore, int):
        return Decimal(valore), None
    if isinstance(valore, float):
        return Decimal(repr(valore)), None
    if isinstance(valore, str):
        testo = valore.strip().replace("€", "").replace(" ", "").replace(" ", "")
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", testo) or re.fullmatch(r"-?\d+,\d+", testo):
            testo = testo.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", testo):
            testo = testo.replace(",", "")
        try:
            return Decimal(testo), None
        except InvalidOperation:
            return None, f"non è un numero («{valore}»)"
    return None, f"non è un numero («{valore}»)"


def _data(valore: object) -> tuple[date | None, str | None]:
    """Restituisce (data, errore). I testi si leggono come giorno/mese/anno."""
    if valore is None or (isinstance(valore, str) and not valore.strip()):
        return None, None
    if isinstance(valore, datetime):
        return valore.date(), None
    if isinstance(valore, date):
        return valore, None
    if isinstance(valore, str):
        testo = valore.strip()
        for formato in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(testo, formato).date(), None
            except ValueError:
                continue
        # Data e ora, anche in UTC come negli export dei programmi: es. 2024-02-12 11:56:23 UTC
        in_utc = bool(re.search(r"\s*(UTC|Z)$", testo))
        senza_fuso = re.sub(r"\s*(UTC|Z)$", "", testo)
        for formato in (
            "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M",
            "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
        ):  # fmt: skip
            try:
                momento = datetime.strptime(senza_fuso, formato)
            except ValueError:
                continue
            if in_utc:
                momento = momento.replace(tzinfo=UTC).astimezone(FUSO_ORARIO)
            return momento.date(), None
    return None, f"non è una data («{valore}»)"


def _originale(valore: object) -> Any:
    """Valore del file in forma salvabile in JSON."""
    if valore is None or isinstance(valore, (bool, int, str)):
        return valore
    if isinstance(valore, float):
        return int(valore) if valore.is_integer() else valore
    if isinstance(valore, (datetime, date)):
        return valore.isoformat()
    return str(valore)


def _trova_intestazione(
    righe: list[tuple[Any, ...]], definizione: DefinizioneFoglio
) -> tuple[int, dict[str, int]]:
    """Indice della riga di intestazione e posizione di ogni campo."""
    obbligatorie = {normalizza(c.intestazione) for c in definizione.colonne if c.obbligatoria}
    for indice, riga in enumerate(righe[:20]):
        titoli = {normalizza(v): pos for pos, v in enumerate(riga) if normalizza(v)}
        if obbligatorie <= titoli.keys():
            posizioni = {}
            for colonna in definizione.colonne:
                pos = titoli.get(normalizza(colonna.intestazione))
                if pos is not None:
                    posizioni[colonna.campo] = pos
            return indice, posizioni
    mancanti = ", ".join(f"«{c.intestazione}»" for c in definizione.colonne if c.obbligatoria)
    raise ErroreImport(
        f"Foglio «{definizione.nome}»: non trovo la riga di intestazione con le colonne {mancanti}."
    )


def _leggi_foglio(foglio, definizione: DefinizioneFoglio, avvisi: list[Avviso]) -> EsitoFoglio:
    esito = EsitoFoglio(definizione)
    righe = righe_foglio(foglio)
    indice_intestazione, posizioni = _trova_intestazione(righe, definizione)

    for colonna in definizione.colonne:
        if colonna.campo not in posizioni:
            avvisi.append(
                Avviso(
                    definizione.nome,
                    indice_intestazione + 1,
                    f"Colonna «{colonna.intestazione}» non trovata: il campo resta vuoto.",
                    "info",
                )
            )

    trovato_totale = False
    for indice in range(indice_intestazione + 1, len(righe)):
        riga = righe[indice]
        numero_riga = indice + 1
        if not any(v is not None and str(v).strip() for v in riga):
            continue
        if any(normalizza(v) == "totale" for v in riga):
            trovato_totale = True
            for campo in definizione.colonne_totali:
                pos = posizioni.get(campo)
                valore = riga[pos] if pos is not None and pos < len(riga) else None
                esito.totali_file[campo], _ = _numero(valore)
            break

        valori: dict[str, Any] = {}
        originali: dict[str, Any] = {}
        for colonna in definizione.colonne:
            pos = posizioni.get(colonna.campo)
            grezzo = riga[pos] if pos is not None and pos < len(riga) else None
            if grezzo is not None:
                originali[colonna.intestazione] = _originale(grezzo)
            if colonna.tipo == "numero":
                valore, errore = _numero(grezzo)
            elif colonna.tipo == "data":
                valore, errore = _data(grezzo)
            else:
                valore, errore = _testo(grezzo), None
            if errore:
                avvisi.append(
                    Avviso(
                        definizione.nome,
                        numero_riga,
                        f"«{colonna.intestazione}»: {errore}, il campo resta vuoto.",
                    )
                )
            valori[colonna.campo] = valore

        if not valori.get(definizione.campo_nome):
            avvisi.append(
                Avviso(
                    definizione.nome,
                    numero_riga,
                    "Riga senza nome del prodotto o dell'attività: non importata.",
                    "errore",
                )
            )
            continue
        if not valori.get("societa"):
            avvisi.append(Avviso(definizione.nome, numero_riga, "Riga senza società."))
        esito.righe.append(RigaLetta(numero_riga, valori, originali))

    for campo in definizione.colonne_totali:
        esito.totali_calcolati[campo] = sum(
            (r.valori[campo] for r in esito.righe if r.valori.get(campo) is not None), Decimal(0)
        )

    if not trovato_totale:
        avvisi.append(
            Avviso(
                definizione.nome, None, "Riga TOTALE non trovata: totali non verificati.", "info"
            )
        )
    elif esito.totali_coerenti:
        avvisi.append(
            Avviso(
                definizione.nome, None, "Totali uguali a quelli della riga TOTALE del file.", "info"
            )
        )
    else:
        for campo in definizione.colonne_totali:
            atteso = esito.totali_file.get(campo)
            calcolato = esito.totali_calcolati[campo]
            if atteso is None:
                avvisi.append(
                    Avviso(
                        definizione.nome,
                        None,
                        "La riga TOTALE non ha un valore leggibile: se il file è stato creato "
                        "da un programma, apritelo e salvatelo in Excel e riprovate.",
                        "errore",
                    )
                )
                break
            if abs(atteso - calcolato) > TOLLERANZA:
                avvisi.append(
                    Avviso(
                        definizione.nome,
                        None,
                        f"Totale diverso dal file ({campo}): file {euro(atteso)}, "
                        f"righe importate {euro(calcolato)}.",
                        "errore",
                    )
                )
    return esito


def apri_excel(contenuto: bytes):
    """Apre un .xlsx caricato (sola lettura), dopo i controlli di formato e dimensione."""
    if not zipfile.is_zipfile(io.BytesIO(contenuto)):
        raise ErroreImport(
            "Il file non è un Excel .xlsx valido (i vecchi .xls non sono supportati)."
        )
    with zipfile.ZipFile(io.BytesIO(contenuto)) as archivio:
        if sum(voce.file_size for voce in archivio.infolist()) > MAX_DECOMPRESSO:
            raise ErroreImport("Il file è troppo grande una volta decompresso.")
    try:
        with warnings.catch_warnings():
            # openpyxl avvisa che ignora alcune estensioni (es. convalida dati): non servono.
            warnings.simplefilter("ignore", UserWarning)
            return openpyxl.load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True)
    except Exception as errore:  # openpyxl solleva eccezioni di tipi diversi
        raise ErroreImport(f"Il file non si apre come Excel .xlsx: {errore}") from errore


def righe_foglio(foglio) -> list[tuple[Any, ...]]:
    """Righe reali del foglio (le dimensioni dichiarate nel file a volte sono sbagliate)."""
    foglio.reset_dimensions()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        return list(foglio.iter_rows(values_only=True, max_row=MAX_RIGHE))


def leggi_file(contenuto: bytes, nome_file: str) -> EsitoImport:
    """Legge il file senza salvare nulla: è l'anteprima dell'import."""
    cartella = apri_excel(contenuto)
    try:
        per_nome = {normalizza(nome): nome for nome in cartella.sheetnames}
        mancanti = [d.nome for d in FOGLI if normalizza(d.nome) not in per_nome]
        if mancanti:
            elenco = ", ".join(f"«{m}»" for m in mancanti)
            raise ErroreImport(f"Nel file mancano i fogli {elenco}.")

        avvisi: list[Avviso] = []
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            fogli = {
                d.chiave: _leggi_foglio(cartella[per_nome[normalizza(d.nome)]], d, avvisi)
                for d in FOGLI
            }
        letti = {normalizza(d.nome) for d in FOGLI}
        non_letti = [nome for nome in cartella.sheetnames if normalizza(nome) not in letti]
    finally:
        cartella.close()

    return EsitoImport(
        nome_file=nome_file,
        sha256=hashlib.sha256(contenuto).hexdigest(),
        fogli=fogli,
        fogli_non_letti=non_letti,
        avvisi=avvisi,
    )


def numero_da_testo(valore: object) -> tuple[Decimal | None, str | None]:
    """Legge un numero scritto a mano (anche 1.234,56). Restituisce (numero, errore)."""
    return _numero(valore)


# Etichette dei campi che si possono modificare nell'app, per lo storico e le anteprime.
ETICHETTE_CAMPI = {
    "qta_2026": "Quantità 2026",
    "qta_2027": "Quantità 2027",
    "costo_unitario_eur": "Costo unitario annuo",
    "budget_2026_eur": "Budget 2026",
    "budget_2027_eur": "Budget 2027",
    "responsabile": "Responsabile",
    "data_rinnovo": "Data rinnovo",
    "frequenza": "Frequenza",
    "preavviso_giorni": "Preavviso (giorni)",
    "valuta": "Valuta del contratto",
    "stato": "Stato",
    "speso_2026_eur": "Già speso 2026",
    "da_spendere_2026_eur": "Da spendere 2026",
}
CAMPI_STIMA = ("speso_2026_eur", "da_spendere_2026_eur")
CAMPI_IMPORTI_SOFTWARE = (
    "qta_2026",
    "qta_2027",
    "costo_unitario_eur",
    "budget_2026_eur",
    "budget_2027_eur",
)
CAMPI_IMPORTI_ATTIVITA = ("budget_2026_eur", "budget_2027_eur")


@dataclass(frozen=True)
class Specifica:
    """Come si confrontano e si aggiornano le righe di un foglio."""

    modello: type
    entita: str
    campi: tuple[str, ...]  # campi che arrivano dal file (la società si gestisce a parte)
    chiave: tuple[str, ...]  # campi che dicono "è la stessa riga"
    nome: str
    definizione: DefinizioneFoglio


SPEC_SOFTWARE = Specifica(
    VoceSoftware,
    "voce_software",
    (
        "origine",
        "reparto",
        "prodotto",
        "fornitore",
        "tipo_licenza",
        "qta_2026",
        "qta_2027",
        "costo_unitario_eur",
        "budget_2026_eur",
        "budget_2027_eur",
        "data_rinnovo",
        "responsabile",
        "stato",
        "note",
    ),  # fmt: skip
    ("origine", "societa", "reparto", "prodotto", "fornitore", "tipo_licenza"),
    "prodotto",
    SOFTWARE,
)
SPEC_ATTIVITA = Specifica(
    Attivita,
    "attivita",
    (
        "origine",
        "reparto",
        "nome",
        "fornitore",
        "tipologia",
        "capex_opex",
        "budget_2026_eur",
        "budget_2027_eur",
        "note",
    ),  # fmt: skip
    ("origine", "societa", "reparto", "nome", "fornitore", "tipologia", "capex_opex"),
    "nome",
    ATTIVITA,
)


@dataclass(frozen=True)
class Conflitto:
    """Un valore modificato nell'app che il file avrebbe cambiato: resta quello dell'app."""

    nome: str
    societa: str | None
    campo: str
    nell_app: Any
    nel_file: Any


@dataclass
class PianoFoglio:
    nuove: int = 0
    aggiornate: int = 0
    invariate: int = 0
    rimosse: int = 0
    mantenute: list[tuple[str, str | None]] = field(default_factory=list)
    conflitti: list[Conflitto] = field(default_factory=list)


@dataclass
class PianoImport:
    software: PianoFoglio
    attivita: PianoFoglio

    @property
    def conflitti(self) -> list[Conflitto]:
        return self.software.conflitti + self.attivita.conflitti


def _uguali(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return a == b


def _campi_modificati(sessione: Session, entita: str) -> dict[int, set[str]]:
    """Per ogni riga, i campi che qualcuno ha modificato nell'app."""
    risultato: dict[int, set[str]] = defaultdict(set)
    for entita_id, campo in sessione.execute(
        select(Modifica.entita_id, Modifica.campo).where(Modifica.entita == entita).distinct()
    ):
        risultato[entita_id].add(campo)
    return risultato


def _chiave(spec: Specifica, leggi) -> tuple[str, ...]:
    return tuple(normalizza(leggi(campo)) for campo in spec.chiave)


def _allinea(
    sessione: Session,
    spec: Specifica,
    righe: list[RigaLetta],
    trova_societa,
    importazione: Importazione | None,
) -> PianoFoglio:
    """Confronta le righe del file con quelle nell'app; con una importazione le aggiorna.

    - riga già presente: si aggiornano i valori del file, tranne quelli modificati nell'app;
    - riga nuova: si aggiunge;
    - riga non più nel file: si toglie, salvo che qualcuno l'abbia modificata nell'app.
    """
    piano = PianoFoglio()
    modificati = _campi_modificati(sessione, spec.entita)
    intestazioni = {c.campo: c.intestazione for c in spec.definizione.colonne}
    per_chiave: dict[tuple[str, ...], list[Any]] = defaultdict(list)
    for oggetto in sessione.scalars(select(spec.modello).order_by(spec.modello.id)):
        propri = modificati.get(oggetto.id, set())

        def valore(campo: str, o: Any = oggetto, propri: set[str] = propri) -> Any:
            # Se nome, fornitore o società sono stati cambiati nell'app, la riga si riconosce
            # ancora dal valore che aveva nel file.
            if campo in propri and o.valori_originali:
                return _testo(o.valori_originali.get(intestazioni[campo]))
            if campo == "societa":
                return o.societa.nome if o.societa else None
            return getattr(o, campo)

        per_chiave[_chiave(spec, valore)].append(oggetto)

    def nome_di(oggetto: Any) -> tuple[str, str | None]:
        return getattr(oggetto, spec.nome), oggetto.societa.nome if oggetto.societa else None

    for riga in righe:
        v = riga.valori
        trovate = per_chiave.get(_chiave(spec, v.get))
        if trovate:
            oggetto = trovate.pop(0)
            propri = modificati.get(oggetto.id, set())
            cambiata = False
            for campo in spec.campi:
                vecchio, nuovo = getattr(oggetto, campo), v[campo]
                if _uguali(vecchio, nuovo):
                    continue
                if campo in propri:
                    if nuovo is not None:
                        nome, societa = nome_di(oggetto)
                        piano.conflitti.append(Conflitto(nome, societa, campo, vecchio, nuovo))
                    continue
                cambiata = True
                if importazione is not None:
                    setattr(oggetto, campo, nuovo)
            if importazione is not None:
                oggetto.riga_excel = riga.riga
                oggetto.valori_originali = riga.originali
                oggetto.importazione_id = importazione.id
            if cambiata:
                piano.aggiornate += 1
            else:
                piano.invariate += 1
        else:
            piano.nuove += 1
            if importazione is not None:
                sessione.add(
                    spec.modello(
                        **{campo: v[campo] for campo in spec.campi},
                        societa=trova_societa(v["societa"]),
                        riga_excel=riga.riga,
                        valori_originali=riga.originali,
                        importazione_id=importazione.id,
                    )
                )
    for rimaste in per_chiave.values():
        for oggetto in rimaste:
            if oggetto.id in modificati:
                piano.mantenute.append(nome_di(oggetto))
            else:
                piano.rimosse += 1
                if importazione is not None:
                    sessione.delete(oggetto)
    return piano


def piano_import(sessione: Session, esito: EsitoImport) -> PianoImport:
    """Cosa farebbe l'import, senza salvare nulla: serve per l'anteprima."""
    return PianoImport(
        software=_allinea(sessione, SPEC_SOFTWARE, esito.software.righe, lambda _n: None, None),
        attivita=_allinea(sessione, SPEC_ATTIVITA, esito.attivita.righe, lambda _n: None, None),
    )


def salva_import(sessione: Session, esito: EsitoImport, utente: str) -> Importazione:
    """Aggiorna software e attività con il file, conservando le modifiche fatte nell'app."""
    if esito.errori:
        raise ErroreImport("Il file ha errori: correggeteli prima di importare.")

    societa: dict[str, Societa] = {s.nome: s for s in sessione.scalars(select(Societa))}

    def trova_societa(nome: str | None) -> Societa | None:
        if not nome:
            return None
        if nome not in societa:
            societa[nome] = Societa(nome=nome)
            sessione.add(societa[nome])
        return societa[nome]

    importazione = Importazione(
        utente=utente,
        nome_file=esito.nome_file[:255],
        sha256=esito.sha256,
        righe_software=len(esito.software.righe),
        righe_attivita=len(esito.attivita.righe),
        avvisi=[a.come_dict() for a in esito.avvisi],
    )
    sessione.add(importazione)
    sessione.flush()
    _allinea(sessione, SPEC_SOFTWARE, esito.software.righe, trova_societa, importazione)
    _allinea(sessione, SPEC_ATTIVITA, esito.attivita.righe, trova_societa, importazione)
    sessione.flush()
    return importazione
