import io
import re

import openpyxl
from conftest import crea_excel, importa


def test_pagine_vuote(client):
    assert "Nessun dato" in client.get("/").text
    for url in ("/software", "/attivita", "/controlli", "/importa"):
        assert client.get(url).status_code == 200
    assert client.get("/salute").json() == {"stato": "ok"}


def test_intestazioni_di_sicurezza(client):
    risposta = client.get("/")
    assert "default-src 'self'" in risposta.headers["content-security-policy"]
    assert risposta.headers["x-content-type-options"] == "nosniff"


def test_import_con_anteprima_e_conferma(client, excel):
    anteprima = client.post("/importa", files={"file": ("budget.xlsx", excel)})
    assert "Totali uguali a quelli del file" in anteprima.text
    assert "Liste" in anteprima.text  # foglio presente e non letto
    # l'anteprima non salva nulla
    assert "Nessun dato" in client.get("/").text

    risposta = importa(client, excel)
    assert risposta.status_code == 303
    cruscotto = client.get("/").text
    assert "€ 1.350" in cruscotto  # budget 2027 software
    assert "€ 3.800" in cruscotto  # budget 2027 attività
    assert "budget.xlsx" in cruscotto


def test_import_rifiuta_file_con_errori(client):
    contenuto = crea_excel(totale_software=(1, 2))
    anteprima = client.post("/importa", files={"file": ("budget.xlsx", contenuto)})
    assert "Totali diversi" in anteprima.text
    assert "Conferma import" not in anteprima.text


def test_import_rifiuta_estensione_sbagliata(client):
    risposta = client.post("/importa", files={"file": ("budget.csv", b"a,b\n1,2\n")})
    assert risposta.status_code == 400
    assert "Excel .xlsx" in risposta.text


def test_token_non_valido(client):
    risposta = client.post("/importa/conferma", data={"token": "../../etc/passwd"})
    assert risposta.status_code == 400


def test_elenco_filtri_e_tabella_htmx(client, excel):
    importa(client, excel)
    pagina = client.get("/software?q=antivirus")
    assert "Antivirus" in pagina.text and "CRM" not in pagina.text

    parziale = client.get("/software?q=crm", headers={"HX-Request": "true"})
    assert "<html" not in parziale.text and "CRM" in parziale.text

    solo_avvisi = client.get("/software?avvisi=1").text
    assert "Gestionale HR" in solo_avvisi and "Antivirus" not in solo_avvisi


def test_modifica_dati_di_gestione_con_storico(client, excel):
    importa(client, excel)
    id_crm = _id_voce(client, "CRM")

    risposta = client.post(
        f"/software/{id_crm}",
        data={
            "responsabile": "Mario Prova",
            "data_rinnovo": "2027-06-30",
            "frequenza": "annuale",
            "preavviso_giorni": "60",
            "valuta": "EUR",
            "stato": "attivo",
        },
        follow_redirects=False,
    )
    assert risposta.status_code == 303
    scheda = client.get(risposta.headers["location"]).text
    assert "Modifiche salvate" in scheda
    assert "Mario Prova" in scheda
    assert "30/06/2027" in scheda  # nello storico, in formato italiano
    assert "demo locale" in scheda


def test_modifica_con_valori_non_validi(client, excel):
    importa(client, excel)
    id_crm = _id_voce(client, "CRM")
    risposta = client.post(
        f"/software/{id_crm}",
        data={"preavviso_giorni": "-5", "frequenza": "ogni tanto", "data_rinnovo": "31/02/2027"},
    )
    assert risposta.status_code == 422
    assert "tra 0 e 730" in risposta.text
    assert "Nessuna modifica dall'ultimo import" in risposta.text


def test_reimport_sostituisce_e_avvisa_delle_modifiche(client, excel):
    importa(client, excel)
    id_crm = _id_voce(client, "CRM")
    client.post(f"/software/{id_crm}", data={"responsabile": "Mario Prova"})

    anteprima = client.post("/importa", files={"file": ("budget.xlsx", excel)})
    assert "1 modifica fatta nell&#39;app" in anteprima.text
    assert "andrà persa" in anteprima.text
    importa(client, excel)
    assert "Mario Prova" not in client.get("/software").text


def test_controlli(client, excel):
    importa(client, excel)
    pagina = client.get("/controlli").text
    assert "Budget 2027 € 0, ma 2 × € 50 = € 100." in pagina.replace(" ", " ")
    assert "Quantità 2027 = 12,5" in pagina
    # stessa attività e stessa società in due origini (IT e Digital); Beta Srl è a parte
    assert pagina.count("Presente anche con origine") == 2


def test_esportazione_excel(client, excel):
    importa(client, excel)
    risposta = client.get("/software/esporta?societa=")
    cartella = openpyxl.load_workbook(io.BytesIO(risposta.content))
    foglio = cartella.active
    assert foglio["A1"].value == "Società"
    assert foglio.max_row == 4  # intestazione + 3 voci

    attivita = client.get("/attivita/esporta")
    assert openpyxl.load_workbook(io.BytesIO(attivita.content)).active.max_row == 5


def _id_voce(client, prodotto: str) -> int:
    pagina = client.get(f"/software?q={prodotto}").text
    return int(re.search(r'href="/software/(\d+)"', pagina).group(1))
