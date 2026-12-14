"""Utenti e licenze per software: inserimento a mano, import da Excel, reimport del budget.

Tutti i dati sono inventati (email sul dominio riservato example.com).
"""

import io
import re

import openpyxl
from conftest import RIGHE_SOFTWARE, crea_excel, importa

from piattaforma_it.utenti import chiave_servizio, chiave_testo

MARIO = "mario.esempio@example.com"
INTESTAZIONE_UTENTI = ["Software", "Fornitore", "Utente", "Email", "Società", "Licenza", "Dal"]

# Stesso prodotto con un altro fornitore (ambiguo senza fornitore) e lo stesso CRM
# anche per Beta Srl (stesso elenco di utenti della riga di Alfa).
RIGHE_CON_DOPPIONI = [
    *RIGHE_SOFTWARE,
    ["IT", "Beta Srl", "IT", "Antivirus", "Fornitore Quattro", "user", 2, 2, 10, 20, 20,
     None, None, None, None],
    ["SW", "Beta Srl", "Vendite", "CRM", "Fornitore Uno", None, 2, 2, 100, 200, 200,
     None, None, None, None],
]  # fmt: skip


def excel_utenti(righe, intestazione=None, foglio="Utenti", altri_fogli=()) -> bytes:
    cartella = openpyxl.Workbook()
    ws = cartella.active
    ws.title = foglio
    ws.append(intestazione or INTESTAZIONE_UTENTI)
    for riga in righe:
        ws.append(riga)
    for nome in altri_fogli:
        cartella.create_sheet(nome).append(["da non leggere"])
    buffer = io.BytesIO()
    cartella.save(buffer)
    return buffer.getvalue()


def anteprima_utenti(client, contenuto, nome="utenti.xlsx"):
    return client.post("/importa/utenti", files={"file": (nome, contenuto)})


def importa_utenti(client, contenuto, nome="utenti.xlsx"):
    anteprima = anteprima_utenti(client, contenuto, nome)
    assert anteprima.status_code == 200, anteprima.text
    token = anteprima.text.split('name="token" value="')[1].split('"')[0]
    return client.post("/importa/utenti/conferma", data={"token": token}, follow_redirects=False)


def id_voce(client, prodotto, societa=None) -> int:
    """Id della riga del budget: con `societa` sceglie quella della società indicata."""
    pagina = client.get("/software", params={"q": prodotto}).text
    for riga in re.findall(r"<tr>(.*?)</tr>", pagina, re.S):
        trovato = re.search(r'href="/software/(\d+)">' + re.escape(prodotto) + "<", riga)
        if trovato and (societa is None or societa in riga):
            return int(trovato.group(1))
    raise AssertionError(f"{prodotto} non trovato")


def id_societa(client, nome) -> str:
    pagina = client.get("/software").text
    return re.search(r'<option value="(\d+)"\s*>' + re.escape(nome) + "</option>", pagina).group(1)


def conteggio_utenti(client, prodotto, societa=None) -> str:
    """Numero di utenti attivi scritto nella scheda della riga indicata (— se nessuno)."""
    voce = id_voce(client, prodotto, societa)
    scheda = client.get(f"/software/{voce}").text
    trovato = re.search(r"(\d+) utent[ei] attiv[oi]", scheda)
    return trovato.group(1) if trovato and trovato.group(1) != "0" else "—"


def test_chiavi_senza_accenti_maiuscole_e_punteggiatura():
    assert chiave_testo("  Società  S.p.A. ") == chiave_testo("societa spa") == "societaspa"
    assert chiave_testo("Visio_plan") == chiave_testo("visio plan")
    assert chiave_servizio("CRM", None) == "crm|"
    assert chiave_servizio("VPN", "Fortinet") != chiave_servizio("VPN", "NordVPN")


def test_scheda_senza_utenti(client, excel):
    importa(client, excel)
    scheda = client.get(f"/software/{id_voce(client, 'CRM')}").text
    assert "Utenti e licenze" in scheda
    assert "Nessun utente registrato" in scheda
    assert "0 utenti attivi" in scheda
    assert conteggio_utenti(client, "CRM") == "—"


def test_aggiungi_e_togli_utente_con_storico(client, excel):
    importa(client, excel)
    voce = id_voce(client, "CRM")
    alfa = id_societa(client, "Alfa S.p.A.")
    dati = {
        "nome": "Mario  Esempio",
        "email": "Mario.Esempio@Example.com",
        "licenza": "Pro",
        "societa": alfa,
        "dal": "2026-02-01",
    }
    risposta = client.post(f"/software/{voce}/utenti", data=dati, follow_redirects=False)
    assert risposta.status_code == 303
    assert risposta.headers["location"].endswith("#utenti")

    scheda = client.get(f"/software/{voce}").text
    assert "Utente aggiunto." in client.get(risposta.headers["location"]).text
    assert "Mario Esempio" in scheda and "mario.esempio@example.com" in scheda
    assert "Pro: 1" in scheda and "1 utente attivo" in scheda
    assert "01/02/2026" in scheda
    assert "Utente aggiunto" in scheda  # storico
    assert conteggio_utenti(client, "CRM") == "1"

    # stessa persona e stessa licenza (email scritta in modo diverso): rifiutata
    doppia = client.post(
        f"/software/{voce}/utenti", data=dati | {"email": "mario.esempio@example.com"}
    )
    assert doppia.status_code == 422
    assert "ha già questa licenza" in doppia.text
    # stessa persona con un'altra licenza dello stesso software: accettata
    client.post(f"/software/{voce}/utenti", data=dati | {"licenza": "Standard"})
    assert conteggio_utenti(client, "CRM") == "2"

    scheda = client.get(f"/software/{voce}").text
    assegnazione = re.search(rf'action="/software/{voce}/utenti/(\d+)/togli"', scheda).group(1)
    url = f"/software/{voce}/utenti/{assegnazione}/togli"
    assert client.post(url, follow_redirects=False).status_code == 303
    assert client.post(url, follow_redirects=False).status_code == 303  # doppio clic: nulla
    scheda = client.get(f"/software/{voce}").text
    assert "Ex utenti (1)" in scheda
    assert "1 utente attivo" in scheda
    assert "Utente tolto" in scheda
    assert conteggio_utenti(client, "CRM") == "1"


def test_aggiungi_utente_con_valori_non_validi(client, excel):
    importa(client, excel)
    voce = id_voce(client, "CRM")
    risposta = client.post(
        f"/software/{voce}/utenti",
        data={"nome": "", "email": "non-una-email", "societa": "999", "dal": "31/02/2027"},
    )
    assert risposta.status_code == 422
    errori = ("Inserite nome e cognome", "Email non valida", "Scegliete una società", "Data non")
    for errore in errori:
        assert errore in risposta.text
    assert "Nessun utente registrato" in risposta.text


def test_togli_utente_di_un_altro_software(client, excel):
    importa(client, excel)
    crm, antivirus = id_voce(client, "CRM"), id_voce(client, "Antivirus")
    client.post(f"/software/{crm}/utenti", data={"nome": "Mario Esempio"})
    scheda = client.get(f"/software/{crm}").text
    assegnazione = re.search(r"/utenti/(\d+)/togli", scheda).group(1)
    risposta = client.post(f"/software/{antivirus}/utenti/{assegnazione}/togli")
    assert risposta.status_code == 404


def test_utenti_restano_dopo_il_reimport_del_budget(client, excel):
    importa(client, excel)
    client.post(f"/software/{id_voce(client, 'CRM')}/utenti", data={"nome": "Mario Esempio"})

    anteprima = client.post("/importa", files={"file": ("budget.xlsx", excel)}).text
    assert "Gli utenti assegnati ai software (1) restano" in anteprima
    assert "modifica fatta" not in anteprima  # l'utente aggiunto non è una modifica persa
    importa(client, excel)

    scheda = client.get(f"/software/{id_voce(client, 'CRM')}").text
    assert "Mario Esempio" in scheda and "Utente aggiunto" in scheda


def test_reimport_senza_il_software_avvisa_e_lo_ritrova(client, excel):
    importa(client, excel)
    client.post(f"/software/{id_voce(client, 'CRM')}/utenti", data={"nome": "Mario Esempio"})

    senza_crm = crea_excel(righe_software=RIGHE_SOFTWARE[1:])
    anteprima = client.post("/importa", files={"file": ("budget.xlsx", senza_crm)}).text
    assert "«CRM · Fornitore Uno» non è nel nuovo file" in anteprima
    importa(client, senza_crm)
    controlli = client.get("/controlli").text
    assert "Utenti su software non più nel budget · 1" in controlli
    assert "1 utente registrato" in controlli

    importa(client, excel)
    assert "Mario Esempio" in client.get(f"/software/{id_voce(client, 'CRM')}").text
    assert "Utenti su software non più nel budget · 0" in client.get("/controlli").text


def test_stesso_software_in_piu_societa_ha_lo_stesso_elenco(client):
    importa(client, crea_excel(righe_software=RIGHE_CON_DOPPIONI))
    alfa, beta = id_voce(client, "CRM", "Alfa S.p.A."), id_voce(client, "CRM", "Beta Srl")
    client.post(f"/software/{alfa}/utenti", data={"nome": "Laura Prova"})

    scheda_beta = client.get(f"/software/{beta}").text
    assert "Laura Prova" in scheda_beta
    assert f'href="/software/{alfa}#utenti"' in scheda_beta  # «vedete anche» la riga di Alfa


def test_import_utenti_con_anteprima_e_conferma(client, excel):
    importa(client, excel)
    file_utenti = excel_utenti(
        [
            ["CRM", None, "Mario Esempio", MARIO, "Alfa S.p.A.", "Pro", "01/02/2026"],
            ["crm", None, "Laura Prova", "laura.prova@example.com", "alfa spa", "Standard", None],
            ["Antivirus", "Fornitore Tre", "Mario Esempio", MARIO, None, None, None],
        ],
        altri_fogli=("Istruzioni",),
    )  # fmt: skip
    anteprima = anteprima_utenti(client, file_utenti).text
    assert "Nessun avviso" in anteprima
    assert "Istruzioni" in anteprima  # foglio presente e non letto
    assert "Nuovi utenti (3)" in anteprima
    assert conteggio_utenti(client, "CRM") == "—"  # l'anteprima non salva nulla

    risposta = importa_utenti(client, file_utenti)
    assert risposta.status_code == 303
    assert "Import degli utenti completato" in client.get(risposta.headers["location"]).text
    assert conteggio_utenti(client, "CRM") == "2"
    assert conteggio_utenti(client, "Antivirus") == "1"

    scheda = client.get(f"/software/{id_voce(client, 'CRM')}").text
    assert "import: utenti.xlsx" in scheda
    assert "Pro: 1" in scheda and "Standard: 1" in scheda
    assert "01/02/2026" in scheda
    assert "Alfa S.p.A." in scheda  # «alfa spa» riconosciuta
    assert "2 aggiunti, 0 tolti, 0 aggiornati, 0 invariati" in scheda  # storico


def test_import_utenti_ripetuto_non_raddoppia_e_non_cancella(client, excel):
    importa(client, excel)
    con_data = [
        ["CRM", None, "Mario Esempio", "mario.esempio@example.com", None, "Pro", "01/02/2026"]
    ]
    importa_utenti(client, excel_utenti(con_data))

    # stesso utente senza data: la cella vuota non cancella la data già presente
    senza_data = [["CRM", None, "Mario Esempio", "MARIO.ESEMPIO@EXAMPLE.COM", None, "pro", None]]
    anteprima = anteprima_utenti(client, excel_utenti(senza_data)).text
    assert "Nuovi utenti" not in anteprima and "verranno tolti" not in anteprima
    importa_utenti(client, excel_utenti(senza_data))

    assert conteggio_utenti(client, "CRM") == "1"
    assert "01/02/2026" in client.get(f"/software/{id_voce(client, 'CRM')}").text


def test_import_utenti_toglie_chi_manca_solo_nei_software_del_file(client, excel):
    importa(client, excel)
    importa_utenti(
        client,
        excel_utenti(
            [
                ["CRM", None, "Mario Esempio", None, None, "Pro", None],
                ["CRM", None, "Laura Prova", None, None, "Pro", None],
                ["Antivirus", None, "Mario Esempio", None, None, None, None],
            ]
        ),
    )
    solo_mario = excel_utenti([["CRM", None, "Mario Esempio", None, None, "Pro", None]])
    anteprima = anteprima_utenti(client, solo_mario).text
    assert "1 utente verrà tolto" in anteprima
    assert "CRM: Laura Prova · Pro" in anteprima
    importa_utenti(client, solo_mario)

    scheda = client.get(f"/software/{id_voce(client, 'CRM')}").text
    assert "1 utente attivo" in scheda and "Ex utenti (1)" in scheda
    assert conteggio_utenti(client, "Antivirus") == "1"  # non era nel file: invariato


def test_import_utenti_righe_con_errori(client):
    importa(client, crea_excel(righe_software=RIGHE_CON_DOPPIONI))
    anteprima = anteprima_utenti(
        client,
        excel_utenti(
            [
                ["Software Inesistente", None, "Mario Esempio", None, None, None, None],
                ["CRM", None, None, None, None, None, None],
                ["CRM", None, "Laura Prova", "laura@", None, None, None],
                ["Antivirus", None, "Mario Esempio", None, None, None, None],
                ["Antivirus", "Fornitore Cinque", "Mario Esempio", None, None, None, None],
                ["CRM", None, "Anna Esempio", None, "Gamma Srl", None, "domani"],
                ["CRM", None, "Anna Esempio", None, None, None, None],
            ]
        ),
    ).text
    assert "Riga 2: Il software «Software Inesistente» non è nel budget" in anteprima
    assert "Riga 3: Manca il nome dell" in anteprima
    assert "Riga 4: Email non valida" in anteprima
    assert "più fornitori (Fornitore Quattro, Fornitore Tre)" in anteprima
    assert "con fornitore «Fornitore Quattro», «Fornitore Tre», non «Fornitore Cinque»" in anteprima
    assert "Società «Gamma Srl» non trovata" in anteprima  # avviso, non errore
    assert "«Dal»: non è una data («domani»)" in anteprima
    assert "Stesso utente e stessa licenza della riga 7" in anteprima
    assert "Conferma import" not in anteprima


def test_import_utenti_fornitore_risolve_l_ambiguita(client):
    importa(client, crea_excel(righe_software=RIGHE_CON_DOPPIONI))
    riga = ["Antivirus", "fornitore quattro", "Mario Esempio", None, None, None, None]
    importa_utenti(client, excel_utenti([riga]))
    assert conteggio_utenti(client, "Antivirus", "Fornitore Quattro") == "1"
    assert conteggio_utenti(client, "Antivirus", "Fornitore Tre") == "—"


def test_import_utenti_file_non_validi(client, excel):
    importa(client, excel)
    senza_foglio = excel_utenti([], foglio="Altro", altri_fogli=("Ancora",))
    risposta = anteprima_utenti(client, senza_foglio)
    assert risposta.status_code == 400 and "manca il foglio «Utenti»" in risposta.text

    senza_colonne = excel_utenti([["CRM"]], intestazione=["Prodotto", "Quantità"])
    risposta = anteprima_utenti(client, senza_colonne)
    assert risposta.status_code == 400 and "riga di intestazione" in risposta.text

    risposta = anteprima_utenti(client, b"non un excel", "utenti.xlsx")
    assert risposta.status_code == 400 and "non è un Excel .xlsx valido" in risposta.text


def test_token_dei_due_import_non_si_scambiano(client, excel):
    budget = client.post("/importa", files={"file": ("budget.xlsx", excel)}).text
    token_budget = budget.split('name="token" value="')[1].split('"')[0]
    assert client.post("/importa/utenti/conferma", data={"token": token_budget}).status_code == 400

    importa(client, excel)
    utenti = anteprima_utenti(client, excel_utenti([["CRM", None, "Mario Esempio"]])).text
    token_utenti = utenti.split('name="token" value="')[1].split('"')[0]
    assert client.post("/importa/conferma", data={"token": token_utenti}).status_code == 400


def test_modello_utenti_ed_esportazione(client, excel):
    importa(client, excel)
    client.post(f"/software/{id_voce(client, 'CRM')}/utenti", data={"nome": "Mario Esempio"})

    modello = client.get("/importa/utenti/modello")
    cartella = openpyxl.load_workbook(io.BytesIO(modello.content))
    assert cartella.sheetnames == ["Utenti", "Istruzioni", "Software del budget"]
    assert [c.value for c in cartella["Utenti"][1]][:3] == ["Software", "Fornitore", "Utente"]
    assert cartella["Utenti"].max_row == 1  # vuoto, senza esempi da cancellare
    elenco = [[c.value for c in riga] for riga in cartella["Software del budget"].iter_rows()]
    assert ["CRM", "Fornitore Uno", "Alfa S.p.A.", 1] in elenco

    esportazione = client.get("/software/esporta")
    foglio = openpyxl.load_workbook(io.BytesIO(esportazione.content)).active
    intestazioni = [c.value for c in foglio[1]]
    colonna = intestazioni.index("Utenti registrati")
    valori = {r[2].value: r[colonna].value for r in foglio.iter_rows(min_row=2)}
    assert valori["CRM"] == 1 and valori["Antivirus"] == 0


INTESTAZIONE_CON_RUOLO = [
    "Software", "Fornitore", "Utente", "Email", "Società", "Licenza",
    "User role", "Dal", "Last Access", "Note",
]  # fmt: skip


def test_import_con_user_role_e_last_access(client, excel):
    from datetime import datetime

    importa(client, excel)
    righe = [
        ["CRM", "Fornitore Uno", "Mario Esempio", MARIO, "Alfa S.p.A.", "Standard", "Admin",
         "2024-02-12 11:56:23 UTC", datetime(2025, 3, 4, 9, 30), "nota"],
        ["CRM", "Fornitore Uno", "Anna Prova", "anna.prova@example.com", "Alfa S.p.A.", None,
         "Member", None, "2025-03-05 08:00:00", None],
    ]  # fmt: skip
    risposta = importa_utenti(client, excel_utenti(righe, INTESTAZIONE_CON_RUOLO))
    assert risposta.status_code == 303
    scheda = client.get(f"/software/{id_voce(client, 'CRM', 'Alfa')}").text
    assert "Admin" in scheda and "Member" in scheda
    assert "12/02/2024" in scheda
    assert "04/03/2025" in scheda and "05/03/2025" in scheda


def test_modello_utenti_ha_ruolo_e_ultimo_accesso_nell_ordine_atteso(client, excel):
    importa(client, excel)
    modello = client.get("/importa/utenti/modello")
    foglio = openpyxl.load_workbook(io.BytesIO(modello.content))["Utenti"]
    assert [c.value for c in foglio[1] if c.value] == INTESTAZIONE_CON_RUOLO


def test_aggiunta_a_mano_con_ruolo_e_ultimo_accesso(client, excel):
    importa(client, excel)
    voce = id_voce(client, "CRM", "Alfa")
    client.post(
        f"/software/{voce}/utenti",
        data={"nome": "Mario Esempio", "ruolo": "Admin", "ultimo_accesso": "2025-06-30"},
    )
    scheda = client.get(f"/software/{voce}").text
    assert "Admin" in scheda and "30/06/2025" in scheda


def test_database_senza_le_nuove_colonne_viene_aggiornato(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from piattaforma_it.db import _aggiungi_colonne_mancanti
    from piattaforma_it.modelli import Base

    motore = create_engine(f"sqlite:///{tmp_path / 'vecchio.db'}")
    Base.metadata.create_all(motore)
    with motore.begin() as conn:
        conn.execute(text("ALTER TABLE assegnazione DROP COLUMN ruolo"))
        conn.execute(text("ALTER TABLE assegnazione DROP COLUMN ultimo_accesso"))
    _aggiungi_colonne_mancanti(motore)
    colonne = {c["name"] for c in inspect(motore).get_columns("assegnazione")}
    assert {"ruolo", "ultimo_accesso"} <= colonne
