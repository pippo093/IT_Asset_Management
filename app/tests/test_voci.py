"""Voci create a mano, dati generali modificabili, Excel estratto dall'app."""

import io
import re

import openpyxl
from conftest import RIGHE_SOFTWARE, crea_excel, importa
from test_utenti import id_societa, id_voce

from piattaforma_it.importa_budget import leggi_file


def nuova_voce(client, **campi):
    dati = {"prodotto": "Strumento Nuovo", "societa": "Alfa S.p.A."} | campi
    return client.post("/software/nuova", data=dati, follow_redirects=False)


def test_pagina_nuova_voce_e_pulsanti(client, excel):
    importa(client, excel)
    for url in ("/software/nuova", "/attivita/nuova"):
        pagina = client.get(url).text
        assert "Crea voce" in pagina and 'list="elenco-societa"' in pagina
        assert "Alfa S.p.A." in pagina  # suggerimento
    elenco = client.get("/software").text
    assert 'href="/software/nuova"' in elenco and 'href="/esporta/budget"' in elenco
    assert 'href="/attivita/nuova"' in client.get("/attivita").text


def test_crea_software_a_mano(client, excel):
    importa(client, excel)
    risposta = nuova_voce(
        client,
        fornitore="Fornitore Nuovo",
        reparto="IT",
        qta_2027="3",
        costo_unitario_eur="10,5",
        budget_2027_eur="31,5",
        note="creata per prova",
    )
    assert risposta.status_code == 303
    scheda = client.get(risposta.headers["location"]).text
    assert "Voce creata" in scheda and "creata a mano nell&#39;app" in scheda
    assert 'value="Strumento Nuovo"' in scheda and 'value="Fornitore Nuovo"' in scheda
    assert 'name="qta_2027" value="3"' in scheda
    assert 'name="budget_2027_eur" value="31,5"' in scheda
    assert "creata a mano nell&#39;app" in scheda  # anche nello storico
    assert "Strumento Nuovo" in client.get("/software").text
    assert "€ 1.381,50" in client.get("/").text  # 1.350 + 31,5
    # la società non è duplicata né creata di nuovo con altre maiuscole
    nuova_voce(client, prodotto="Altro", societa="ALFA s.p.a.")
    assert client.get("/software").text.count(">Alfa S.p.A.</option>") == 1


def test_crea_con_errori_non_salva(client, excel):
    importa(client, excel)
    risposta = client.post(
        "/software/nuova",
        data={"prodotto": " ", "societa": "", "budget_2027_eur": "abc", "reparto": "x" * 101},
    )
    assert risposta.status_code == 422
    assert risposta.text.count("Campo obbligatorio.") == 2
    assert "Al massimo 100 caratteri." in risposta.text
    assert "Inserite un numero" in risposta.text
    assert 'value="abc"' in risposta.text
    assert "Strumento" not in client.get("/software").text


def test_crea_attivita_a_mano_e_la_modifica(client, excel):
    importa(client, excel)
    risposta = client.post(
        "/attivita/nuova",
        data={
            "nome": "Progetto Prova",
            "societa": "Beta Srl",
            "capex_opex": "CAPEX",
            "budget_2027_eur": "1.000",
        },
        follow_redirects=False,
    )
    assert risposta.status_code == 303
    scheda = client.get(risposta.headers["location"]).text
    assert "Voce creata" in scheda and 'value="Progetto Prova"' in scheda
    id_attivita = risposta.headers["location"].split("?")[0].rsplit("/", 1)[1]

    risposta = client.post(
        f"/attivita/{id_attivita}/dati",
        data={"nome": "Progetto Rinominato", "societa": "Alfa S.p.A.", "capex_opex": "OPEX"},
        follow_redirects=False,
    )
    assert risposta.status_code == 303 and risposta.headers["location"].endswith("#dati")
    scheda = client.get(f"/attivita/{id_attivita}").text
    assert 'value="Progetto Rinominato"' in scheda and "Modifiche salvate" not in scheda
    for etichetta in ("Attività / progetto", "Società", "CAPEX / OPEX"):
        assert etichetta in scheda.split("Storico modifiche")[1]
    assert client.post(f"/attivita/{id_attivita}/dati", data={"nome": ""}).status_code == 422
    assert client.post("/attivita/9999/dati", data={}).status_code == 404


def test_modifica_dati_generali_software_con_storico(client, excel):
    importa(client, excel)
    voce = id_voce(client, "CRM")
    risposta = client.post(
        f"/software/{voce}/dati",
        data={
            "prodotto": "CRM Plus",
            "fornitore": "Fornitore Uno",
            "societa": "Gamma Spa",
            "reparto": "Vendite",
            "origine": "SW",
            "tipo_licenza": "Pro",
            "note": "riga uno\nriga due",
        },
        follow_redirects=False,
    )
    assert risposta.status_code == 303
    scheda = client.get(f"/software/{voce}").text
    assert 'value="CRM Plus"' in scheda and 'value="Gamma Spa"' in scheda
    assert "riga uno\nriga due" in scheda
    storico = scheda.split("Storico modifiche")[1]
    assert "Prodotto / licenza" in storico and "CRM Plus" in storico
    assert "Società" in storico and "Gamma Spa" in storico and "Alfa S.p.A." in storico
    assert "Fornitore" not in storico  # invariato: nessuna riga in più
    assert "Gamma Spa" in client.get("/software?q=Plus").text
    assert client.post("/software/9999/dati", data={}).status_code == 404


def test_rinominare_il_software_porta_con_se_gli_utenti(client, excel):
    importa(client, excel)
    voce = id_voce(client, "CRM")
    client.post(
        f"/software/{voce}/utenti",
        data={
            "nome": "Mario Esempio",
            "licenza": "Pro",
            "societa": id_societa(client, "Alfa S.p.A."),
        },
    )
    client.post(
        f"/software/{voce}/dati",
        data={"prodotto": "CRM Plus", "fornitore": "Fornitore Uno", "societa": "Alfa S.p.A."},
    )
    scheda = client.get(f"/software/{voce}").text
    assert "Mario Esempio" in scheda and "1 utente attivo" in scheda
    assert "Utenti su software non più nel budget · 0" in client.get("/controlli").text


def test_rinomina_che_unisce_due_elenchi_di_utenti_e_bloccata(client, excel):
    importa(client, excel)
    crm, hr = id_voce(client, "CRM"), id_voce(client, "Gestionale HR")
    alfa = id_societa(client, "Alfa S.p.A.")
    client.post(f"/software/{crm}/utenti", data={"nome": "Mario Esempio", "societa": alfa})
    client.post(f"/software/{hr}/utenti", data={"nome": "Anna Esempio", "societa": alfa})
    risposta = client.post(
        f"/software/{hr}/dati",
        data={"prodotto": "CRM", "fornitore": "Fornitore Uno", "societa": "Alfa S.p.A."},
    )
    assert risposta.status_code == 422 and "non posso unire i due elenchi" in risposta.text
    assert "Gestionale HR" in client.get(f"/software/{hr}").text


def test_estrai_excel_si_reimporta_senza_differenze(client, excel):
    importa(client, excel)
    nuova_voce(client, qta_2027="2", costo_unitario_eur="10", budget_2027_eur="20")
    client.post(
        "/attivita/nuova",
        data={"nome": "Progetto Prova", "societa": "Beta Srl", "budget_2027_eur": "500"},
    )
    risposta = client.get("/esporta/budget")
    assert risposta.status_code == 200
    assert risposta.headers["content-disposition"].startswith('attachment; filename="budget-it-')

    cartella = openpyxl.load_workbook(io.BytesIO(risposta.content))
    assert cartella.sheetnames == ["Software e Licenze", "Attività"]
    esito = leggi_file(risposta.content, "estratto.xlsx")
    assert not esito.errori
    assert esito.software.totali_coerenti and esito.attivita.totali_coerenti
    assert len(esito.software.righe) == 4 and len(esito.attivita.righe) == 5
    nomi = {r.valori["prodotto"] for r in esito.software.righe}
    assert "Strumento Nuovo" in nomi and "CRM" in nomi

    anteprima = client.post("/importa", files={"file": ("estratto.xlsx", risposta.content)}).text
    assert "Totali uguali a quelli del file" in anteprima
    assert "Valori diversi dal file" not in anteprima
    celle = re.findall(r'<td class="num">(\d+)</td>', anteprima)
    # nuove, aggiornate, già uguali, tolte, tenute: software e attività
    assert celle == ["0", "0", "4", "0", "0", "0", "0", "5", "0", "0"]


def test_reimport_non_cancella_le_voci_create_a_mano_e_riconosce_quelle_rinominate(client, excel):
    importa(client, excel)
    nuova_voce(client)
    voce = id_voce(client, "Antivirus")
    client.post(
        f"/software/{voce}/dati",
        data={"prodotto": "Antivirus Pro", "fornitore": "Fornitore Tre", "societa": "Beta Srl",
              "reparto": "IT", "origine": "IT", "tipo_licenza": "user"},
    )  # fmt: skip
    righe = [list(r) for r in RIGHE_SOFTWARE]
    righe[2][14] = "nota dal file"  # la riga Antivirus del file cambia solo la nota
    nuovo = crea_excel(righe_software=righe)

    anteprima = client.post("/importa", files={"file": ("b.xlsx", nuovo)}).text
    celle = re.findall(r'<td class="num">(\d+)</td>', anteprima)
    # software: 0 nuove, 1 aggiornata (la nota), 2 uguali, 0 tolte, 1 tenuta (quella a mano)
    assert celle[:5] == ["0", "1", "2", "0", "1"]
    assert "Valori diversi dal file" in anteprima  # il nome nuovo vince sul nome del file

    importa(client, nuovo)
    elenco = client.get("/software").text
    assert "Strumento Nuovo" in elenco and "Antivirus Pro" in elenco
    assert "Antivirus<" not in elenco.replace("Antivirus Pro", "")  # nessun doppione
    assert "nota dal file" in client.get(f"/software/{voce}").text
