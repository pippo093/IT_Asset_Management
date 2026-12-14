"""Applicazione web (FastAPI + pagine Jinja2/HTMX generate dal server).

Avvio in locale:  uvicorn --factory piattaforma_it.main:create_app
"""

from __future__ import annotations

import io
import re
import secrets
import time
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

import openpyxl
from fastapi import Depends, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from . import formati
from .config import Impostazioni
from .controlli import TIPI, controlla_attivita, controlla_software, tutti_i_controlli
from .db import crea_motore, prepara_database
from .importa_budget import (
    CAMPI_IMPORTI_ATTIVITA,
    CAMPI_IMPORTI_SOFTWARE,
    CAMPI_STIMA,
    ETICHETTE_CAMPI,
    ErroreImport,
    leggi_file,
    piano_import,
    salva_import,
)
from .modelli import Assegnazione, Attivita, Importazione, Modifica, Societa, VoceSoftware
from .utenti import (
    CAMPI_STORICO,
    aggiungi_utente,
    assegnazioni,
    chiave_servizio,
    chiave_testo,
    crea_modello,
    leggi_file_utenti,
    salva_import_utenti,
    servizi_senza_budget,
    servizio_di,
    togli_utente,
    utenti_attivi_totali,
    utenti_per_voce,
    valida_utente,
)
from .voci import (
    ESITI,
    ETICHETTE_DATI,
    STATI,
    TIPO_ATTIVITA,
    TIPO_SOFTWARE,
    TipoVoce,
    applica_dati,
    con_budget_calcolato,
    controlla_nome_software,
    crea_voce,
    estrai_budget,
    leggi_importi,
    leggi_testi,
    stima_budget,
    testo_importo,
    valori_dati,
)

CARTELLA = Path(__file__).parent
FREQUENZE = ["mensile", "trimestrale", "semestrale", "annuale", "pluriennale", "una tantum"]
VALUTE = ["EUR", "USD", "GBP", "CHF"]
CAMPI_GESTIONE = {
    "responsabile": "Responsabile",
    "data_rinnovo": "Data rinnovo",
    "frequenza": "Frequenza",
    "preavviso_giorni": "Preavviso (giorni)",
    "valuta": "Valuta del contratto",
    "stato": "Stato",
}
CAMPI_BUDGET = {campo: ETICHETTE_CAMPI[campo] for campo in CAMPI_IMPORTI_SOFTWARE}
MESSAGGI = {
    "salvato": "Modifiche salvate.",
    "importato": "Import completato: le modifiche fatte nell'app sono rimaste.",
    "annullato": "Import annullato: nessun dato è stato modificato.",
    "creata": "Voce creata: completate gli altri dati da questa scheda.",
    "utente_aggiunto": "Utente aggiunto.",
    "utente_tolto": "Utente tolto: resta tra gli ex utenti.",
    "utenti_importati": "Import degli utenti completato: la colonna «Utenti» mostra i totali.",
}
TOKEN_VALIDO = re.compile(r"[A-Za-z0-9_-]{16,64}")
PREFISSO_UTENTI = "utenti_"  # file in attesa dell'import utenti (non del budget)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DURATA_ANTEPRIMA = 3600  # secondi


def utente_corrente(request: Request) -> str:
    # In Azure il login integrato (Easy Auth) aggiunge questa intestazione e impedisce
    # che arrivi dal browser. In locale non c'è login: l'utente è "demo locale".
    return request.headers.get("x-ms-client-principal-name") or "demo locale"


def sessione_db(request: Request) -> Iterator[Session]:
    with request.app.state.sessioni() as sessione:
        yield sessione


Sessione = Annotated[Session, Depends(sessione_db)]


def _somma(valori: list[Decimal | None]) -> Decimal:
    return sum((v for v in valori if v is not None), Decimal(0))


def _variazione(prima: Decimal, dopo: Decimal) -> Decimal | None:
    if not prima:
        return None
    return (dopo - prima) / prima * 100


def _valori_distinti(sessione: Session, colonna) -> list[str]:
    righe = sessione.scalars(select(colonna).where(colonna.is_not(None)).distinct()).all()
    return sorted(righe, key=str.casefold)


def _solo_tabella(request: Request) -> bool:
    """Richiesta htmx dai filtri: basta la tabella (non quando htmx ricarica la cronologia)."""
    return bool(request.headers.get("hx-request")) and not request.headers.get(
        "hx-history-restore-request"
    )


def _intero(valore: str | None) -> int | None:
    try:
        return int(valore) if valore else None
    except ValueError:
        return None


def create_app(impostazioni: Impostazioni | None = None) -> FastAPI:
    impostazioni = impostazioni or Impostazioni.da_ambiente()
    impostazioni.cartella_dati.mkdir(parents=True, exist_ok=True)
    cartella_anteprime = impostazioni.cartella_dati / "import-in-attesa"
    cartella_anteprime.mkdir(exist_ok=True)

    app = FastAPI(title="Piattaforma IT", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.impostazioni = impostazioni
    app.state.sessioni = prepara_database(crea_motore(impostazioni.url_database))
    app.mount("/static", StaticFiles(directory=CARTELLA / "static"), name="static")

    templates = Jinja2Templates(directory=CARTELLA / "templates")
    templates.env.filters.update(
        euro=formati.euro,
        numero=formati.numero,
        percentuale=formati.percentuale,
        data=formati.data_it,
        per_modulo=formati.per_modulo,
    )
    templates.env.globals.update(
        TIPI=TIPI, MESSAGGI=MESSAGGI, stima_budget=stima_budget, ESITI=ESITI, STATI=STATI
    )

    @app.middleware("http")
    async def intestazioni_sicurezza(request: Request, call_next):
        risposta = await call_next(request)
        risposta.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "frame-ancestors 'none'; form-action 'self'; base-uri 'self'",
        )
        risposta.headers.setdefault("X-Content-Type-Options", "nosniff")
        risposta.headers.setdefault("Referrer-Policy", "same-origin")
        return risposta

    def pagina(request: Request, nome: str, contesto: dict[str, Any], stato: int = 200):
        contesto.setdefault("pagina_attiva", nome.split("_")[0].removesuffix(".html"))
        contesto.setdefault("messaggio", MESSAGGI.get(request.query_params.get("msg", "")))
        contesto.setdefault("utente", utente_corrente(request))
        return templates.TemplateResponse(request, nome, contesto, status_code=stato)

    # ------------------------------------------------------------------ dashboard

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, sessione: Sessione):
        voci = sessione.scalars(select(VoceSoftware)).all()
        attivita = sessione.scalars(select(Attivita)).all()
        ultima = sessione.scalars(
            select(Importazione).order_by(Importazione.creata_il.desc()).limit(1)
        ).first()

        sw_2026 = _somma([v.budget_2026_eur for v in voci])
        sw_2027 = _somma([v.budget_2027_eur for v in voci])
        at_2026 = _somma([a.budget_2026_eur for a in attivita])
        at_2027 = _somma([a.budget_2027_eur for a in attivita])

        per_societa: dict[str, dict[str, Decimal]] = defaultdict(
            lambda: dict.fromkeys(("sw_2026", "sw_2027", "at_2026", "at_2027"), Decimal(0))
        )
        for v in voci:
            nome = v.societa.nome if v.societa else "Senza società"
            per_societa[nome]["sw_2026"] += v.budget_2026_eur or 0
            per_societa[nome]["sw_2027"] += v.budget_2027_eur or 0
        for a in attivita:
            nome = a.societa.nome if a.societa else "Senza società"
            per_societa[nome]["at_2026"] += a.budget_2026_eur or 0
            per_societa[nome]["at_2027"] += a.budget_2027_eur or 0
        righe_societa = sorted(
            (
                {"nome": nome, **valori, "tot_2027": valori["sw_2027"] + valori["at_2027"]}
                for nome, valori in per_societa.items()
            ),
            key=lambda r: r["tot_2027"],
            reverse=True,
        )

        oggi = date.today()
        rinnovi = sorted(
            (
                v
                for v in voci
                if v.data_rinnovo and oggi <= v.data_rinnovo <= oggi + timedelta(days=90)
            ),
            key=lambda v: v.data_rinnovo,
        )
        segnalazioni = tutti_i_controlli(sessione)
        conteggi = {tipo: 0 for tipo in TIPI}
        for s in segnalazioni:
            conteggi[s.tipo] += 1

        principali = sorted(voci, key=lambda v: v.budget_2027_eur or 0, reverse=True)[:10]
        return pagina(
            request,
            "dashboard.html",
            {
                "vuoto": not voci and not attivita,
                "ultima": ultima,
                "n_software": len(voci),
                "n_attivita": len(attivita),
                "sw_2026": sw_2026,
                "sw_2027": sw_2027,
                "sw_var": _variazione(sw_2026, sw_2027),
                "at_2026": at_2026,
                "at_2027": at_2027,
                "at_var": _variazione(at_2026, at_2027),
                "righe_societa": righe_societa,
                "totale_societa": {
                    "sw_2026": sw_2026,
                    "sw_2027": sw_2027,
                    "at_2026": at_2026,
                    "at_2027": at_2027,
                    "tot_2027": sw_2027 + at_2027,
                },
                "senza_rinnovo": sum(1 for v in voci if v.data_rinnovo is None),
                "senza_responsabile": sum(1 for v in voci if not v.responsabile),
                "rinnovi": rinnovi,
                "conteggi": conteggi,
                "principali": principali,
            },
        )

    # ------------------------------------------------------------ software e licenze

    def _filtra_software(sessione: Session, filtri: dict[str, str]) -> list[VoceSoftware]:
        query = select(VoceSoftware).outerjoin(Societa)
        if societa_id := _intero(filtri.get("societa")):
            query = query.where(VoceSoftware.societa_id == societa_id)
        if filtri.get("reparto"):
            query = query.where(VoceSoftware.reparto == filtri["reparto"])
        if filtri.get("origine"):
            query = query.where(VoceSoftware.origine == filtri["origine"])
        if filtri.get("fornitore"):
            query = query.where(VoceSoftware.fornitore == filtri["fornitore"])
        if filtri.get("stato"):
            query = query.where(_condizione_stato(VoceSoftware, filtri["stato"]))
        if testo := filtri.get("q", "").strip():
            modello = f"%{testo}%"
            query = query.where(
                or_(
                    VoceSoftware.prodotto.ilike(modello),
                    VoceSoftware.fornitore.ilike(modello),
                    VoceSoftware.note.ilike(modello),
                    VoceSoftware.responsabile.ilike(modello),
                )
            )
        ordinamenti = {
            "prodotto": VoceSoftware.prodotto,
            "fornitore": VoceSoftware.fornitore,
            "societa": Societa.nome,
            "reparto": VoceSoftware.reparto,
            "budget_2026": VoceSoftware.budget_2026_eur,
            "budget_2027": VoceSoftware.budget_2027_eur,
            "rinnovo": VoceSoftware.data_rinnovo,
        }
        colonna = ordinamenti.get(filtri.get("ordina", ""), VoceSoftware.budget_2027_eur)
        crescente = filtri.get("verso") == "su" or (
            "ordina" not in filtri and colonna is not VoceSoftware.budget_2027_eur
        )
        voci = sessione.scalars(
            query.order_by(colonna.asc() if crescente else colonna.desc(), VoceSoftware.id)
        ).all()
        if filtri.get("avvisi"):
            voci = [v for v in voci if controlla_software(v)]
        return _per_esito(voci, filtri.get("esito"))

    def _condizione_stato(modello: Any, valore: str):
        """«__vuoto» = stato non impostato."""
        return modello.stato.is_(None) if valore == "__vuoto" else modello.stato == valore

    def _colonne_stima(oggetto: Any) -> tuple[Decimal | None, str | None]:
        stima = stima_budget(oggetto)
        if stima is None:
            return None, None
        return stima.totale, ESITI.get(stima.esito or "")

    def _per_esito(voci: Any, esito: str | None) -> list:
        """Filtra per stima di spesa: under, in linea, over o «senza stima»."""
        if not esito:
            return list(voci)
        if esito == "__vuoto":
            return [v for v in voci if (s := stima_budget(v)) is None or s.esito is None]
        return [v for v in voci if (s := stima_budget(v)) is not None and s.esito == esito]

    def _filtri(request: Request) -> dict[str, str]:
        return {k: v for k, v in request.query_params.items() if v}

    @app.get("/software", response_class=HTMLResponse)
    def software_elenco(request: Request, sessione: Sessione):
        filtri = _filtri(request)
        voci = _filtra_software(sessione, filtri)
        contesto = {
            "voci": voci,
            "filtri": filtri,
            "segnalazioni": {v.id: controlla_software(v) for v in voci},
            "totale_2026": _somma([v.budget_2026_eur for v in voci]),
            "totale_2027": _somma([v.budget_2027_eur for v in voci]),
            "societa": sessione.scalars(select(Societa).order_by(Societa.nome)).all(),
            "reparti": _valori_distinti(sessione, VoceSoftware.reparto),
            "origini": _valori_distinti(sessione, VoceSoftware.origine),
            "fornitori": _valori_distinti(sessione, VoceSoftware.fornitore),
            "querystring": request.url.query,
        }
        if _solo_tabella(request):
            return pagina(request, "software_tabella.html", contesto)
        return pagina(request, "software_elenco.html", contesto)

    @app.get("/software/esporta")
    def software_esporta(request: Request, sessione: Sessione):
        voci = _filtra_software(sessione, _filtri(request))
        intestazioni = [
            "Società", "Reparto", "Prodotto / Licenza", "Fornitore", "Tipo licenza",
            "Q.tà 2026", "Q.tà 2027", "Costo unitario €/anno", "Budget 2026 €",
            "Budget 2027 €", "Data rinnovo", "Responsabile", "Frequenza",
            "Preavviso (giorni)", "Valuta", "Stato", "Già speso 2026 €", "Da spendere 2026 €",
            "Stima 2026 €", "Stima vs budget", "Origine", "Note", "Utenti registrati",
        ]  # fmt: skip
        utenti = utenti_per_voce(sessione, voci)
        righe = [
            [
                v.societa.nome if v.societa else None,
                v.reparto,
                v.prodotto,
                v.fornitore,
                v.tipo_licenza,
                v.qta_2026,
                v.qta_2027,
                v.costo_unitario_eur,
                v.budget_2026_eur,
                v.budget_2027_eur,
                v.data_rinnovo,
                v.responsabile,
                v.frequenza,
                v.preavviso_giorni,
                v.valuta,
                v.stato,
                v.speso_2026_eur,
                v.da_spendere_2026_eur,
                *_colonne_stima(v),
                v.origine,
                v.note,
                utenti[v.id],
            ]  # fmt: skip
            for v in voci
        ]
        return _excel("Software e licenze", intestazioni, righe, "software-e-licenze.xlsx")

    # --------------------------------------------- nuove voci e dati generali (comuni)

    def _elenchi(sessione: Session, tipo: TipoVoce) -> dict[str, list[str]]:
        """Suggerimenti per le caselle: società, origini e, per le attività, CAPEX/OPEX."""
        elenchi = {
            "societa": [s.nome for s in sessione.scalars(select(Societa).order_by(Societa.nome))],
            "origine": _valori_distinti(sessione, tipo.modello.origine),
            "stati": list(STATI),
        }
        if tipo is TIPO_ATTIVITA:
            elenchi["capex_opex"] = sorted(
                {"CAPEX", "OPEX", *_valori_distinti(sessione, Attivita.capex_opex)}
            )
        return elenchi

    async def _modulo(request: Request) -> dict[str, str]:
        modulo = await request.form()
        return {k: v for k, v in modulo.items() if isinstance(v, str)}

    def _pagina_nuova(
        request: Request,
        sessione: Session,
        tipo: TipoVoce,
        valori: dict[str, str] | None = None,
        errori: dict[str, str] | None = None,
    ):
        contesto = {
            "tipo": tipo,
            "valori": valori or {},
            "errori": errori or {},
            "elenchi": _elenchi(sessione, tipo),
            "etichette": ETICHETTE_CAMPI,
            "pagina_attiva": tipo.chiave,
        }
        return pagina(request, "voce_nuova.html", contesto, stato=422 if errori else 200)

    async def _nuova_salva(request: Request, sessione: Session, tipo: TipoVoce):
        modulo = await _modulo(request)
        valori, errori = leggi_testi(tipo, modulo)
        importi_inviati = {c: modulo[c] for c in tipo.importi if c in modulo}
        importi, errori_importi = leggi_importi(tipo.importi, importi_inviati)
        errori = errori | errori_importi
        if tipo is TIPO_SOFTWARE:
            importi = con_budget_calcolato(None, importi)
        if errori:
            return _pagina_nuova(request, sessione, tipo, modulo, errori)
        voce = crea_voce(sessione, tipo, valori, importi, utente_corrente(request))
        sessione.commit()
        return RedirectResponse(f"{tipo.base_url}/{voce.id}?msg=creata", status_code=303)

    async def _dati_salva(request: Request, sessione: Session, tipo: TipoVoce, oggetto: Any):
        modulo = await _modulo(request)
        valori, errori = leggi_testi(tipo, modulo, oggetto)
        if (
            not errori
            and tipo is TIPO_SOFTWARE
            and (errore := controlla_nome_software(sessione, oggetto, valori))
        ):
            errori["prodotto"] = errore
        if errori:
            if tipo is TIPO_SOFTWARE:
                contesto = _contesto_dettaglio(sessione, oggetto, dati=modulo, errori_dati=errori)
                return pagina(request, "software_dettaglio.html", contesto, stato=422)
            contesto = _contesto_attivita(sessione, oggetto, dati=modulo, errori_dati=errori)
            return pagina(request, "attivita_dettaglio.html", contesto, stato=422)
        applica_dati(sessione, tipo, oggetto, valori, utente_corrente(request))
        sessione.commit()
        return RedirectResponse(f"{tipo.base_url}/{oggetto.id}?msg=salvato#dati", status_code=303)

    @app.get("/esporta/budget")
    def esporta_budget(sessione: Sessione):
        """File Excel nel formato del budget (fogli «Software e Licenze» e «Attività»)."""
        nome = f"budget-it-{formati.oggi().isoformat()}.xlsx"
        return Response(
            estrai_budget(sessione),
            media_type=XLSX,
            headers={"Content-Disposition": f'attachment; filename="{nome}"'},
        )

    @app.get("/software/nuova", response_class=HTMLResponse)
    def software_nuova(request: Request, sessione: Sessione):
        return _pagina_nuova(request, sessione, TIPO_SOFTWARE)

    @app.post("/software/nuova", response_class=HTMLResponse)
    async def software_nuova_salva(request: Request, sessione: Sessione):
        return await _nuova_salva(request, sessione, TIPO_SOFTWARE)

    @app.post("/software/{voce_id}/dati", response_class=HTMLResponse)
    async def software_salva_dati(request: Request, voce_id: int, sessione: Sessione):
        voce = sessione.get(VoceSoftware, voce_id)
        if voce is None:
            raise HTTPException(404, "Voce non trovata")
        return await _dati_salva(request, sessione, TIPO_SOFTWARE, voce)

    @app.get("/attivita/nuova", response_class=HTMLResponse)
    def attivita_nuova(request: Request, sessione: Sessione):
        return _pagina_nuova(request, sessione, TIPO_ATTIVITA)

    @app.post("/attivita/nuova", response_class=HTMLResponse)
    async def attivita_nuova_salva(request: Request, sessione: Sessione):
        return await _nuova_salva(request, sessione, TIPO_ATTIVITA)

    @app.post("/attivita/{attivita_id}/dati", response_class=HTMLResponse)
    async def attivita_salva_dati(request: Request, attivita_id: int, sessione: Sessione):
        attivita = sessione.get(Attivita, attivita_id)
        if attivita is None:
            raise HTTPException(404, "Attività non trovata")
        return await _dati_salva(request, sessione, TIPO_ATTIVITA, attivita)

    @app.get("/software/{voce_id}", response_class=HTMLResponse)
    def software_dettaglio(request: Request, voce_id: int, sessione: Sessione):
        voce = sessione.get(VoceSoftware, voce_id)
        if voce is None:
            raise HTTPException(404, "Voce non trovata")
        return pagina(request, "software_dettaglio.html", _contesto_dettaglio(sessione, voce))

    def _contesto_dettaglio(
        sessione: Session,
        voce: VoceSoftware,
        valori=None,
        errori=None,
        valori_utente=None,
        errori_utente=None,
        valori_budget=None,
        errori_budget=None,
        dati=None,
        errori_dati=None,
    ) -> dict[str, Any]:
        servizio = servizio_di(sessione, voce)
        condizione = and_(Modifica.entita == "voce_software", Modifica.entita_id == voce.id)
        if servizio is not None:
            condizione = or_(
                condizione, and_(Modifica.entita == "servizio", Modifica.entita_id == servizio.id)
            )
        storico = sessione.scalars(
            select(Modifica).where(condizione).order_by(Modifica.quando.desc(), Modifica.id.desc())
        ).all()
        attivi = assegnazioni(sessione, servizio)
        per_licenza: dict[str, int] = defaultdict(int)
        for a in attivi:
            per_licenza[a.licenza or ""] += 1
        chiave = chiave_servizio(voce.prodotto, voce.fornitore)
        altre_voci = [
            v
            for v in sessione.scalars(select(VoceSoftware).order_by(VoceSoftware.id))
            if v.id != voce.id and chiave_servizio(v.prodotto, v.fornitore) == chiave
        ]
        return {
            "voce": voce,
            "segnalazioni": controlla_software(voce),
            "storico": storico,
            "campi": CAMPI_GESTIONE | CAMPI_STORICO | CAMPI_BUDGET | ETICHETTE_DATI,
            "dati": dati if dati is not None else valori_dati(TIPO_SOFTWARE, voce),
            "errori_dati": errori_dati or {},
            "campi_dati": TIPO_SOFTWARE.campi,
            "elenchi": _elenchi(sessione, TIPO_SOFTWARE),
            "valori_budget": valori_budget,
            "errori_budget": errori_budget or {},
            "frequenze": FREQUENZE,
            "valute": VALUTE,
            "valori": valori,
            "errori": errori or {},
            "utenti_attivi": attivi,
            "ex_utenti": assegnazioni(sessione, servizio, attive=False),
            "per_licenza": sorted(
                per_licenza.items(), key=lambda x: (-x[1], x[0] == "", chiave_testo(x[0]))
            ),
            "licenze_usate": sorted({a.licenza for a in attivi if a.licenza}, key=str.casefold),
            "altre_voci": altre_voci,
            "elenco_societa": sessione.scalars(select(Societa).order_by(Societa.nome)).all(),
            "valori_utente": valori_utente or {},
            "errori_utente": errori_utente or {},
        }

    @app.post("/software/{voce_id}", response_class=HTMLResponse)
    def software_salva(
        request: Request,
        voce_id: int,
        sessione: Sessione,
        responsabile: Annotated[str, Form()] = "",
        data_rinnovo: Annotated[str, Form()] = "",
        frequenza: Annotated[str, Form()] = "",
        preavviso_giorni: Annotated[str, Form()] = "",
        valuta: Annotated[str, Form()] = "",
    ):
        voce = sessione.get(VoceSoftware, voce_id)
        if voce is None:
            raise HTTPException(404, "Voce non trovata")

        inseriti = {
            "responsabile": responsabile.strip(),
            "data_rinnovo": data_rinnovo.strip(),
            "frequenza": frequenza.strip(),
            "preavviso_giorni": preavviso_giorni.strip(),
            "valuta": valuta.strip().upper(),
        }
        nuovi: dict[str, Any] = {}
        errori: dict[str, str] = {}
        nuovi["responsabile"] = inseriti["responsabile"][:200] or None
        try:
            nuovi["data_rinnovo"] = (
                date.fromisoformat(inseriti["data_rinnovo"]) if inseriti["data_rinnovo"] else None
            )
        except ValueError:
            errori["data_rinnovo"] = "Data non valida."
        if inseriti["frequenza"] and inseriti["frequenza"] not in FREQUENZE:
            errori["frequenza"] = "Scegliete una frequenza dall'elenco."
        nuovi["frequenza"] = inseriti["frequenza"] or None
        if inseriti["valuta"] and inseriti["valuta"] not in VALUTE:
            errori["valuta"] = "Scegliete una valuta dall'elenco."
        nuovi["valuta"] = inseriti["valuta"] or None
        if inseriti["preavviso_giorni"]:
            giorni = _intero(inseriti["preavviso_giorni"])
            if giorni is None or not 0 <= giorni <= 730:
                errori["preavviso_giorni"] = "Inserite un numero di giorni tra 0 e 730."
            nuovi["preavviso_giorni"] = giorni
        else:
            nuovi["preavviso_giorni"] = None

        if errori:
            contesto = _contesto_dettaglio(sessione, voce, inseriti, errori)
            return pagina(request, "software_dettaglio.html", contesto, stato=422)

        utente = utente_corrente(request)
        for campo, nuovo in nuovi.items():
            vecchio = getattr(voce, campo)
            if vecchio == nuovo:
                continue
            sessione.add(
                Modifica(
                    utente=utente,
                    entita="voce_software",
                    entita_id=voce.id,
                    campo=campo,
                    prima=_testo_storico(vecchio),
                    dopo=_testo_storico(nuovo),
                )
            )
            setattr(voce, campo, nuovo)
        sessione.commit()
        return RedirectResponse(f"/software/{voce.id}?msg=salvato", status_code=303)

    def _salva_importi(
        request: Request,
        sessione: Session,
        oggetto: VoceSoftware | Attivita,
        entita: str,
        campi: tuple[str, ...],
        inseriti: dict[str, str],
    ) -> dict[str, str]:
        """Controlla e salva prezzo, quantità e budget. Restituisce gli errori (nulla salvato)."""
        nuovi, errori = leggi_importi(campi, inseriti)
        if errori:
            return errori
        if entita == "voce_software":
            nuovi = con_budget_calcolato(oggetto, nuovi)
        utente = utente_corrente(request)
        for campo, nuovo in nuovi.items():
            vecchio = getattr(oggetto, campo)
            if (vecchio is None and nuovo is None) or (
                vecchio is not None and nuovo is not None and vecchio == nuovo
            ):
                continue
            sessione.add(
                Modifica(
                    utente=utente,
                    entita=entita,
                    entita_id=oggetto.id,
                    campo=campo,
                    prima=testo_importo(campo, vecchio),
                    dopo=testo_importo(campo, nuovo),
                )
            )
            setattr(oggetto, campo, nuovo)
        sessione.commit()
        return {}

    async def _importi_inviati(request: Request, campi: tuple[str, ...]) -> dict[str, str]:
        """I campi inviati dal modulo. Uno non inviato resta com'è, uno vuoto toglie il valore."""
        modulo = await request.form()
        return {c: str(modulo[c]) for c in campi if c in modulo}

    @app.post("/software/{voce_id}/budget", response_class=HTMLResponse)
    async def software_salva_budget(request: Request, voce_id: int, sessione: Sessione):
        voce = sessione.get(VoceSoftware, voce_id)
        if voce is None:
            raise HTTPException(404, "Voce non trovata")
        campi = CAMPI_IMPORTI_SOFTWARE + CAMPI_STIMA
        inseriti = await _importi_inviati(request, campi)
        errori = _salva_importi(request, sessione, voce, "voce_software", campi, inseriti)
        if errori:
            contesto = _contesto_dettaglio(
                sessione, voce, valori_budget=inseriti, errori_budget=errori
            )
            return pagina(request, "software_dettaglio.html", contesto, stato=422)
        return RedirectResponse(f"/software/{voce.id}?msg=salvato#budget", status_code=303)

    @app.post("/software/{voce_id}/utenti", response_class=HTMLResponse)
    def utente_aggiungi(
        request: Request,
        voce_id: int,
        sessione: Sessione,
        nome: Annotated[str, Form()] = "",
        email: Annotated[str, Form()] = "",
        societa: Annotated[str, Form()] = "",
        licenza: Annotated[str, Form()] = "",
        ruolo: Annotated[str, Form()] = "",
        dal: Annotated[str, Form()] = "",
        ultimo_accesso: Annotated[str, Form()] = "",
        note: Annotated[str, Form()] = "",
    ):
        voce = sessione.get(VoceSoftware, voce_id)
        if voce is None:
            raise HTTPException(404, "Voce non trovata")
        inseriti = {
            "nome": nome,
            "email": email,
            "societa": societa,
            "licenza": licenza,
            "ruolo": ruolo,
            "dal": dal,
            "ultimo_accesso": ultimo_accesso,
            "note": note,
        }
        dati, errori = valida_utente(sessione, servizio_di(sessione, voce), inseriti)
        if dati is None:
            contesto = _contesto_dettaglio(
                sessione, voce, valori_utente=inseriti, errori_utente=errori
            )
            return pagina(request, "software_dettaglio.html", contesto, stato=422)
        servizio = servizio_di(sessione, voce, crea=True)
        aggiungi_utente(sessione, servizio, dati, utente_corrente(request))
        sessione.commit()
        return RedirectResponse(f"/software/{voce.id}?msg=utente_aggiunto#utenti", status_code=303)

    @app.post("/software/{voce_id}/utenti/{assegnazione_id}/togli")
    def utente_togli(request: Request, voce_id: int, assegnazione_id: int, sessione: Sessione):
        voce = sessione.get(VoceSoftware, voce_id)
        servizio = servizio_di(sessione, voce) if voce else None
        assegnazione = sessione.get(Assegnazione, assegnazione_id)
        if servizio is None or assegnazione is None or assegnazione.servizio_id != servizio.id:
            raise HTTPException(404, "Utente non trovato")
        if assegnazione.al is None:  # se era già tolto (doppio clic) non cambia nulla
            togli_utente(sessione, assegnazione, utente_corrente(request))
            sessione.commit()
        return RedirectResponse(f"/software/{voce_id}?msg=utente_tolto#utenti", status_code=303)

    # ------------------------------------------------------------------- attività

    def _filtra_attivita(sessione: Session, filtri: dict[str, str]) -> list[Attivita]:
        query = select(Attivita).outerjoin(Societa)
        if societa_id := _intero(filtri.get("societa")):
            query = query.where(Attivita.societa_id == societa_id)
        if filtri.get("origine"):
            query = query.where(Attivita.origine == filtri["origine"])
        if filtri.get("capex_opex"):
            query = query.where(Attivita.capex_opex == filtri["capex_opex"])
        if filtri.get("fornitore"):
            query = query.where(Attivita.fornitore == filtri["fornitore"])
        if filtri.get("stato"):
            query = query.where(_condizione_stato(Attivita, filtri["stato"]))
        if testo := filtri.get("q", "").strip():
            modello = f"%{testo}%"
            query = query.where(
                or_(
                    Attivita.nome.ilike(modello),
                    Attivita.fornitore.ilike(modello),
                    Attivita.note.ilike(modello),
                    Attivita.reparto.ilike(modello),
                )
            )
        ordinamenti = {
            "nome": Attivita.nome,
            "societa": Societa.nome,
            "origine": Attivita.origine,
            "budget_2026": Attivita.budget_2026_eur,
            "budget_2027": Attivita.budget_2027_eur,
        }
        colonna = ordinamenti.get(filtri.get("ordina", ""), Attivita.budget_2027_eur)
        crescente = filtri.get("verso") == "su" or (
            "ordina" not in filtri and colonna is not Attivita.budget_2027_eur
        )
        elenco = sessione.scalars(
            query.order_by(colonna.asc() if crescente else colonna.desc(), Attivita.id)
        ).all()
        return _per_esito(elenco, filtri.get("esito"))

    @app.get("/attivita", response_class=HTMLResponse)
    def attivita_elenco(request: Request, sessione: Sessione):
        filtri = _filtri(request)
        elenco = _filtra_attivita(sessione, filtri)
        tutte = sessione.scalars(select(Attivita)).all()
        per_id: dict[int, list] = defaultdict(list)
        for s in controlla_attivita(tutte):
            per_id[s.entita_id].append(s)
        contesto = {
            "elenco": elenco,
            "filtri": filtri,
            "segnalazioni": per_id,
            "totale_2026": _somma([a.budget_2026_eur for a in elenco]),
            "totale_2027": _somma([a.budget_2027_eur for a in elenco]),
            "societa": sessione.scalars(select(Societa).order_by(Societa.nome)).all(),
            "origini": _valori_distinti(sessione, Attivita.origine),
            "capex_opex": _valori_distinti(sessione, Attivita.capex_opex),
            "fornitori": _valori_distinti(sessione, Attivita.fornitore),
            "querystring": request.url.query,
        }
        if _solo_tabella(request):
            return pagina(request, "attivita_tabella.html", contesto)
        return pagina(request, "attivita_elenco.html", contesto)

    def _contesto_attivita(
        sessione: Session, attivita: Attivita, valori=None, errori=None, dati=None, errori_dati=None
    ) -> dict[str, Any]:
        storico = sessione.scalars(
            select(Modifica)
            .where(Modifica.entita == "attivita", Modifica.entita_id == attivita.id)
            .order_by(Modifica.quando.desc(), Modifica.id.desc())
        ).all()
        stesse = controlla_attivita(sessione.scalars(select(Attivita)).all())
        return {
            "attivita": attivita,
            "segnalazioni": [s for s in stesse if s.entita_id == attivita.id],
            "storico": storico,
            "campi": ETICHETTE_CAMPI | ETICHETTE_DATI,
            "valori": valori,
            "errori": errori or {},
            "dati": dati if dati is not None else valori_dati(TIPO_ATTIVITA, attivita),
            "errori_dati": errori_dati or {},
            "campi_dati": TIPO_ATTIVITA.campi,
            "elenchi": _elenchi(sessione, TIPO_ATTIVITA),
        }

    @app.get("/attivita/esporta")
    def attivita_esporta(request: Request, sessione: Sessione):
        elenco = _filtra_attivita(sessione, _filtri(request))
        intestazioni = [
            "Origine", "Società", "Reparto", "Attività / Progetto", "Fornitore", "Tipologia",
            "CAPEX / OPEX", "Budget 2026 / Act 2026 €", "Budget 2027 €", "Stato",
            "Già speso 2026 €", "Da spendere 2026 €", "Stima 2026 €", "Stima vs budget", "Note",
        ]  # fmt: skip
        righe = [
            [
                a.origine,
                a.societa.nome if a.societa else None,
                a.reparto,
                a.nome,
                a.fornitore,
                a.tipologia,
                a.capex_opex,
                a.budget_2026_eur,
                a.budget_2027_eur,
                a.stato,
                a.speso_2026_eur,
                a.da_spendere_2026_eur,
                *_colonne_stima(a),
                a.note,
            ]  # fmt: skip
            for a in elenco
        ]
        return _excel("Attività e progetti", intestazioni, righe, "attivita-e-progetti.xlsx")

    @app.get("/attivita/{attivita_id}", response_class=HTMLResponse)
    def attivita_dettaglio(request: Request, attivita_id: int, sessione: Sessione):
        attivita = sessione.get(Attivita, attivita_id)
        if attivita is None:
            raise HTTPException(404, "Attività non trovata")
        return pagina(request, "attivita_dettaglio.html", _contesto_attivita(sessione, attivita))

    @app.post("/attivita/{attivita_id}/budget", response_class=HTMLResponse)
    async def attivita_salva_budget(request: Request, attivita_id: int, sessione: Sessione):
        attivita = sessione.get(Attivita, attivita_id)
        if attivita is None:
            raise HTTPException(404, "Attività non trovata")
        campi = CAMPI_IMPORTI_ATTIVITA + CAMPI_STIMA
        inseriti = await _importi_inviati(request, campi)
        errori = _salva_importi(request, sessione, attivita, "attivita", campi, inseriti)
        if errori:
            contesto = _contesto_attivita(sessione, attivita, inseriti, errori)
            return pagina(request, "attivita_dettaglio.html", contesto, stato=422)
        return RedirectResponse(f"/attivita/{attivita.id}?msg=salvato", status_code=303)

    # ------------------------------------------------------------------- controlli

    @app.get("/controlli", response_class=HTMLResponse)
    def controlli(request: Request, sessione: Sessione):
        gruppi: dict[str, list] = {tipo: [] for tipo in TIPI}
        for s in tutti_i_controlli(sessione):
            gruppi[s.tipo].append(s)
        ultima = sessione.scalars(
            select(Importazione).order_by(Importazione.creata_il.desc()).limit(1)
        ).first()
        return pagina(request, "controlli.html", {"gruppi": gruppi, "ultima": ultima})

    # ---------------------------------------------------------------------- import

    def _pulisci_anteprime() -> None:
        limite = time.time() - DURATA_ANTEPRIMA
        for file in cartella_anteprime.iterdir():
            if file.stat().st_mtime < limite:
                file.unlink(missing_ok=True)

    def _file_anteprima(token: str, utenti: bool = False) -> tuple[Path, Path]:
        """File caricato in attesa di conferma e file con il suo nome originale."""
        if not TOKEN_VALIDO.fullmatch(token) or token.startswith(PREFISSO_UTENTI) != utenti:
            raise HTTPException(400, "Richiesta non valida")
        return cartella_anteprime / f"{token}.xlsx", cartella_anteprime / f"{token}.nome"

    async def _file_caricato(file: UploadFile) -> tuple[str, bytes]:
        """Nome e contenuto del file caricato, dopo i controlli di tipo e dimensione."""
        nome = Path(file.filename or "file.xlsx").name
        if not nome.lower().endswith(".xlsx"):
            raise ErroreImport("Caricate un file Excel .xlsx.")
        massimo = impostazioni.dimensione_massima_import
        contenuto = await file.read(massimo + 1)
        if len(contenuto) > massimo:
            raise ErroreImport(f"Il file supera {massimo // (1024 * 1024)} MB.")
        return nome, contenuto

    def _metti_in_attesa(nome: str, contenuto: bytes, utenti: bool = False) -> str:
        token = (PREFISSO_UTENTI if utenti else "") + secrets.token_urlsafe(24)
        percorso, percorso_nome = _file_anteprima(token, utenti)
        percorso.write_bytes(contenuto)
        percorso_nome.write_text(nome, encoding="utf-8")
        return token

    def _pagina_importa(
        request: Request,
        sessione: Session,
        errore: str | None = None,
        errore_utenti: str | None = None,
    ):
        importazioni = sessione.scalars(
            select(Importazione).order_by(Importazione.creata_il.desc()).limit(10)
        ).all()
        stato = 400 if errore or errore_utenti else 200
        contesto = {
            "importazioni": importazioni,
            "errore": errore,
            "errore_utenti": errore_utenti,
            "ci_sono_software": sessione.scalar(select(func.count()).select_from(VoceSoftware)),
        }
        return pagina(request, "importa.html", contesto, stato=stato)

    @app.get("/importa", response_class=HTMLResponse)
    def importa(request: Request, sessione: Sessione):
        return _pagina_importa(request, sessione)

    @app.post("/importa", response_class=HTMLResponse)
    async def importa_anteprima(request: Request, sessione: Sessione, file: UploadFile):
        _pulisci_anteprime()
        try:
            nome, contenuto = await _file_caricato(file)
            esito = leggi_file(contenuto, nome)
        except ErroreImport as errore:
            return _pagina_importa(request, sessione, str(errore))

        chiavi_nel_file = {
            chiave_servizio(r.valori["prodotto"], r.valori["fornitore"])
            for r in esito.software.righe
        }
        return pagina(
            request,
            "importa_anteprima.html",
            {
                "esito": esito,
                "token": _metti_in_attesa(nome, contenuto),
                "piano": piano_import(sessione, esito),
                "etichette": ETICHETTE_CAMPI,
                "utenti_registrati": utenti_attivi_totali(sessione),
                "servizi_scollegati": servizi_senza_budget(sessione, chiavi_nel_file),
            },
        )

    @app.post("/importa/conferma")
    def importa_conferma(request: Request, sessione: Sessione, token: Annotated[str, Form()]):
        percorso, percorso_nome = _file_anteprima(token)
        if not percorso.exists():
            return _pagina_importa(
                request, sessione, "Anteprima scaduta o già usata: caricate di nuovo il file."
            )
        try:
            nome = percorso_nome.read_text(encoding="utf-8") if percorso_nome.exists() else ""
            esito = leggi_file(percorso.read_bytes(), nome or "file caricato")
            salva_import(sessione, esito, utente_corrente(request))
            sessione.commit()
        except ErroreImport as errore:
            sessione.rollback()
            return _pagina_importa(request, sessione, str(errore))
        finally:
            percorso.unlink(missing_ok=True)
            percorso_nome.unlink(missing_ok=True)
        return RedirectResponse("/?msg=importato", status_code=303)

    @app.post("/importa/annulla")
    def importa_annulla(token: Annotated[str, Form()]):
        for percorso in _file_anteprima(token):
            percorso.unlink(missing_ok=True)
        return RedirectResponse("/importa?msg=annullato", status_code=303)

    # ------------------------------------------------------------- import utenti

    @app.get("/importa/utenti/modello")
    def importa_utenti_modello(sessione: Sessione):
        return Response(
            crea_modello(sessione),
            media_type=XLSX,
            headers={"Content-Disposition": 'attachment; filename="modello-utenti-software.xlsx"'},
        )

    @app.post("/importa/utenti", response_class=HTMLResponse)
    async def importa_utenti_anteprima(request: Request, sessione: Sessione, file: UploadFile):
        _pulisci_anteprime()
        try:
            nome, contenuto = await _file_caricato(file)
            esito = leggi_file_utenti(sessione, contenuto, nome)
        except ErroreImport as errore:
            return _pagina_importa(request, sessione, errore_utenti=str(errore))
        token = _metti_in_attesa(nome, contenuto, utenti=True)
        return pagina(request, "importa_utenti_anteprima.html", {"esito": esito, "token": token})

    @app.post("/importa/utenti/conferma")
    def importa_utenti_conferma(
        request: Request, sessione: Sessione, token: Annotated[str, Form()]
    ):
        percorso, percorso_nome = _file_anteprima(token, utenti=True)
        if not percorso.exists():
            return _pagina_importa(
                request,
                sessione,
                errore_utenti="Anteprima scaduta o già usata: caricate di nuovo il file.",
            )
        try:
            nome = percorso_nome.read_text(encoding="utf-8") if percorso_nome.exists() else ""
            esito = leggi_file_utenti(sessione, percorso.read_bytes(), nome or "file caricato")
            salva_import_utenti(sessione, esito, utente_corrente(request))
            sessione.commit()
        except ErroreImport as errore:
            sessione.rollback()
            return _pagina_importa(request, sessione, errore_utenti=str(errore))
        finally:
            percorso.unlink(missing_ok=True)
            percorso_nome.unlink(missing_ok=True)
        return RedirectResponse("/software?msg=utenti_importati", status_code=303)

    @app.post("/importa/utenti/annulla")
    def importa_utenti_annulla(token: Annotated[str, Form()]):
        for percorso in _file_anteprima(token, utenti=True):
            percorso.unlink(missing_ok=True)
        return RedirectResponse("/importa?msg=annullato", status_code=303)

    @app.get("/salute")
    def salute() -> dict[str, str]:
        return {"stato": "ok"}

    return app


def _testo_storico(valore: Any) -> str | None:
    if valore is None:
        return None
    if isinstance(valore, date):
        return formati.data_it(valore)
    return str(valore)


def _excel(titolo: str, intestazioni: list[str], righe: list[list[Any]], nome: str) -> Response:
    cartella = openpyxl.Workbook()
    foglio = cartella.active
    foglio.title = titolo[:31]
    foglio.append(intestazioni)
    for riga in righe:
        foglio.append([float(v) if isinstance(v, Decimal) else v for v in riga])
    for cella in foglio[1]:
        cella.font = openpyxl.styles.Font(bold=True)
    foglio.freeze_panes = "A2"
    foglio.auto_filter.ref = foglio.dimensions
    for colonna in foglio.columns:
        larghezza = max(len(str(c.value or "")) for c in colonna)
        foglio.column_dimensions[colonna[0].column_letter].width = min(max(larghezza + 2, 10), 50)
    for riga in foglio.iter_rows(min_row=2):
        for cella in riga:
            if isinstance(cella.value, float):
                cella.number_format = "#,##0.##"
            elif isinstance(cella.value, date):
                cella.number_format = "DD/MM/YYYY"
    buffer = io.BytesIO()
    cartella.save(buffer)
    return Response(
        buffer.getvalue(),
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )
