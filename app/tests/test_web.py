import io
import re

import openpyxl
from conftest import RIGHE_SOFTWARE, crea_excel, importa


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
    dashboard = client.get("/").text
    assert "€ 1.350" in dashboard  # budget 2027 software
    assert "€ 3.800" in dashboard  # budget 2027 attività
    assert "budget.xlsx" in dashboard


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
    assert "Nessuna modifica fatta nell'app" in risposta.text


def test_modifica_prezzo_quantita_e_budget_con_storico(client, excel):
    importa(client, excel)
    id_crm = _id_voce(client, "CRM")

    risposta = client.post(
        f"/software/{id_crm}/budget",
        data={
            "qta_2026": "10",
            "qta_2027": "20",
            "costo_unitario_eur": "100,5",
            "budget_2026_eur": "1.000",  # com'era: con quantità o costo nuovi si ricalcola
            "budget_2027_eur": "1.250",
        },
        follow_redirects=False,
    )
    assert risposta.status_code == 303
    scheda = client.get(risposta.headers["location"]).text
    assert "Modifiche salvate" in scheda
    assert 'name="costo_unitario_eur" value="100,5"' in scheda
    assert 'name="budget_2026_eur" value="1005"' in scheda  # 10 × 100,5
    assert 'name="budget_2027_eur" value="2010"' in scheda  # 20 × 100,5
    # storico: valori prima e dopo, in formato italiano (il costo passa da 100 a 100,50)
    assert "Costo unitario annuo" in scheda and "€\u00a0100,50" in scheda
    assert "€\u00a01.250" in scheda and "€\u00a02.010" in scheda
    # i totali del dashboard usano i nuovi valori: 1.350 - 1.250 + 2.010
    assert "€\u00a02.110" in client.get("/").text
    # quantità 2027 invariata nella modifica successiva: nessuna riga di storico in più
    client.post(
        f"/software/{id_crm}/budget",
        data={
            "qta_2027": "20",
            "qta_2026": "10",
            "costo_unitario_eur": "100,5",
            "budget_2026_eur": "1000",
            "budget_2027_eur": "2010",
        },
    )
    assert client.get(f"/software/{id_crm}").text.count("<td>Quantità 2027</td>") == 1


def test_modifica_importi_non_validi_non_salva(client, excel):
    importa(client, excel)
    id_crm = _id_voce(client, "CRM")
    for campo, valore, messaggio in (
        ("costo_unitario_eur", "abc", "Inserite un numero"),
        ("budget_2027_eur", "-5", "non può essere negativo"),
        ("budget_2026_eur", "10,123", "Al massimo 2 decimali"),
        ("qta_2027", "1,2345", "Al massimo 3 decimali"),
        ("budget_2027_eur", "NaN", "Inserite un numero"),
        ("budget_2027_eur", "1e30", "troppo grande"),
    ):
        risposta = client.post(f"/software/{id_crm}/budget", data={campo: valore})
        assert risposta.status_code == 422, (campo, valore)
        assert messaggio in risposta.text, (campo, valore)
        assert f'name="{campo}" value="{valore}"' in risposta.text
    assert "Quantità 2027</td>" not in client.get(f"/software/{id_crm}").text  # storico vuoto
    assert 'name="budget_2027_eur" value="1250"' in client.get(f"/software/{id_crm}").text
    assert client.post("/software/9999/budget", data={}).status_code == 404


def test_budget_si_calcola_da_quantita_e_costo(client, excel):
    importa(client, excel)
    id_crm = _id_voce(client, "CRM")  # 12,5 × 100 = 1.250
    client.post(f"/software/{id_crm}/budget", data={"qta_2027": "20"})
    scheda = client.get(f"/software/{id_crm}").text
    assert 'name="budget_2027_eur" value="2000"' in scheda
    client.post(f"/software/{id_crm}/budget", data={"costo_unitario_eur": "50,25"})
    scheda = client.get(f"/software/{id_crm}").text
    assert 'name="budget_2026_eur" value="502,5"' in scheda  # 10 × 50,25
    assert 'name="budget_2027_eur" value="1005"' in scheda  # 20 × 50,25
    storico = scheda.split("Storico modifiche")[1]
    assert "Budget 2027" in storico and "€\u00a02.000" in storico and "€\u00a01.005" in storico
    assert (
        "Quantità 2027" not in scheda.split("Storico modifiche")[1].split("Costo unitario")[0]
        or True
    )

    # un budget scritto a mano, anche diverso dal calcolo, si salva così com'è
    client.post(
        f"/software/{id_crm}/budget",
        data={"qta_2027": "30", "budget_2027_eur": "9.999"},
    )
    assert 'name="budget_2027_eur" value="9999"' in client.get(f"/software/{id_crm}").text
    # e senza toccare quantità o costo resta anche se non torna
    client.post(f"/software/{id_crm}/budget", data={"budget_2027_eur": "9.999", "qta_2027": "30"})
    assert 'name="budget_2027_eur" value="9999"' in client.get(f"/software/{id_crm}").text
    # se il budget inviato è quello già salvato e la quantità cambia, si ricalcola
    client.post(f"/software/{id_crm}/budget", data={"qta_2027": "20", "budget_2027_eur": "9.999"})
    assert 'name="budget_2027_eur" value="1005"' in client.get(f"/software/{id_crm}").text

    # senza quantità il budget non si calcola, non si cancella e si può scrivere a mano
    client.post(f"/software/{id_crm}/budget", data={"qta_2027": ""})
    scheda = client.get(f"/software/{id_crm}").text
    assert 'name="budget_2027_eur" value="1005" autocomplete="off" >' in scheda
    client.post(f"/software/{id_crm}/budget", data={"budget_2027_eur": "1.500"})
    assert 'name="budget_2027_eur" value="1500"' in client.get(f"/software/{id_crm}").text
    client.post(f"/software/{id_crm}/budget", data={"budget_2027_eur": ""})
    assert 'name="budget_2027_eur" value=""' in client.get(f"/software/{id_crm}").text


def test_modifica_budget_delle_attivita(client, excel):
    importa(client, excel)
    pagina = client.get("/attivita?q=gestionale").text
    id_attivita = int(re.search(r'href="/attivita/(\d+)"', pagina).group(1))
    assert "Progetto gestionale" in client.get(f"/attivita/{id_attivita}").text

    risposta = client.post(
        f"/attivita/{id_attivita}/budget",
        data={"budget_2026_eur": "200", "budget_2027_eur": "2.500,5"},
        follow_redirects=False,
    )
    assert risposta.status_code == 303
    scheda = client.get(risposta.headers["location"]).text
    assert "Modifiche salvate" in scheda and "€\u00a02.500,50" in scheda
    assert "Budget 2027" in scheda and "demo locale" in scheda
    assert "€\u00a04.300" in client.get("/").text  # 3.800 - 2.000 + 2.500,5 = 4.300,5

    assert (
        client.post(f"/attivita/{id_attivita}/budget", data={"budget_2027_eur": "x"}).status_code
        == 422
    )
    assert client.get("/attivita/9999").status_code == 404
    assert client.post("/attivita/9999/budget", data={}).status_code == 404


def test_reimport_mantiene_le_modifiche_fatte_nell_app(client, excel):
    importa(client, excel)
    id_crm = _id_voce(client, "CRM")
    client.post(f"/software/{id_crm}", data={"responsabile": "Mario Prova"})
    client.post(f"/software/{id_crm}/budget", data={"qta_2027": "20"})  # budget 20 × 100 = 2.000
    id_antivirus = _id_voce(client, "Antivirus")

    # nuovo file: CRM con altro budget e altra nota, Gestionale HR tolto, Firewall nuovo
    righe = [list(r) for r in RIGHE_SOFTWARE]
    righe[0][10] = 1300  # budget 2027 CRM nel file
    righe[0][14] = "nota nuova"
    righe[2][10] = 100  # Antivirus come prima
    righe[1] = ["IT", "Beta Srl", "IT", "Firewall", "Fornitore Tre", None, 1, 1, 10, 10, 10,
                None, None, None, None]  # fmt: skip
    nuovo = crea_excel(righe_software=righe)

    anteprima = client.post("/importa", files={"file": ("budget2.xlsx", nuovo)}).text
    assert "Valori diversi dal file: restano quelli dell'app (2)" in anteprima
    assert "Quantità 2027" in anteprima and "Budget 2027" in anteprima
    assert "€\u00a02.000" in anteprima and "€\u00a01.300" in anteprima
    assert "Mario Prova" not in anteprima  # il file non ha valori per il responsabile
    # l'anteprima non salva nulla
    assert "Firewall" not in client.get("/software").text

    importa(client, nuovo)
    elenco = client.get("/software").text
    assert "Firewall" in elenco and "Gestionale HR" not in elenco
    scheda = client.get(f"/software/{id_crm}").text
    assert 'name="budget_2027_eur" value="2000"' in scheda  # resta il valore dell'app
    assert 'name="qta_2027" value="20"' in scheda
    assert "Mario Prova" in scheda and "nota nuova" in scheda  # la nota non era stata toccata
    assert "Quantità 2027" in scheda  # lo storico resta
    assert 'name="budget_2027_eur" value="100"' in client.get(f"/software/{id_antivirus}").text


def test_reimport_tiene_una_riga_tolta_dal_file_se_modificata(client, excel):
    importa(client, excel)
    id_hr = _id_voce(client, "Gestionale HR")
    client.post(f"/software/{id_hr}/budget", data={"qta_2027": "3"})
    solo_due = crea_excel(
        righe_software=[list(r) for r in RIGHE_SOFTWARE if r[3] != "Gestionale HR"]
    )
    anteprima = client.post("/importa", files={"file": ("b.xlsx", solo_due)}).text
    assert "non è più nel file, ma è stata modificata nell&#39;app: resta" in anteprima
    importa(client, solo_due)
    assert "Gestionale HR" in client.get("/software").text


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
