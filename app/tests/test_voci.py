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


def id_prima_attivita(client) -> int:
    return int(re.search(r'href="/attivita/(\d+)"', client.get("/attivita").text).group(1))


def test_stato_e_stima_di_spesa_nel_software(client, excel):
    importa(client, excel)
    voce = id_voce(client, "CRM", "Alfa")
    client.post(f"/software/{voce}/budget", data={"budget_2026_eur": "1000"})
    risposta = client.post(f"/software/{voce}/dati", data={
        "prodotto": "CRM", "fornitore": "Fornitore Uno", "societa": "Alfa S.p.A.",
        "stato": "Da approvare",
    }, follow_redirects=False)  # fmt: skip
    assert risposta.status_code == 303
    # Uno stato fuori elenco non si salva.
    rifiutata = client.post(f"/software/{voce}/dati", data={
        "prodotto": "CRM", "fornitore": "Fornitore Uno", "societa": "Alfa S.p.A.",
        "stato": "Boh",
    })  # fmt: skip
    assert rifiutata.status_code == 422 and "Scegliete uno stato dall" in rifiutata.text

    client.post(
        f"/software/{voce}/budget", data={"speso_2026_eur": "400", "da_spendere_2026_eur": "700"}
    )
    scheda = client.get(f"/software/{voce}").text
    assert "Over budget +€\xa0100" in scheda
    elenco = client.get("/software", params={"q": "CRM"}).text
    assert "Da approvare" in elenco and "Over budget" in elenco

    client.post(f"/software/{voce}/budget", data={"da_spendere_2026_eur": "500"})
    assert "Under budget −" in client.get(f"/software/{voce}").text  # 400 + 500 < 1000
    client.post(f"/software/{voce}/budget", data={"da_spendere_2026_eur": "600"})
    assert "In linea" in client.get(f"/software/{voce}").text


def test_filtri_per_stato_e_stima(client, excel):
    importa(client, excel)
    voce = id_voce(client, "CRM", "Alfa")
    client.post(f"/software/{voce}/budget", data={
        "budget_2026_eur": "1000", "speso_2026_eur": "1500",
    })  # fmt: skip
    client.post(f"/software/{voce}/dati", data={
        "prodotto": "CRM", "fornitore": "Fornitore Uno", "societa": "Alfa S.p.A.",
        "stato": "Approvato",
    })  # fmt: skip
    solo_over = client.get("/software", params={"esito": "over"}).text
    assert f'href="/software/{voce}">' in solo_over
    assert 'href="/software/' + str(id_voce(client, "Antivirus")) + '">' not in solo_over
    assert (
        f'href="/software/{voce}">' not in client.get("/software", params={"esito": "under"}).text
    )
    senza = client.get("/software", params={"esito": "__vuoto"}).text
    assert f'href="/software/{voce}">' not in senza
    approvati = client.get("/software", params={"stato": "Approvato"}).text
    assert f'href="/software/{voce}">' in approvati
    assert (
        f'href="/software/{voce}">' not in client.get("/software", params={"stato": "__vuoto"}).text
    )
    assert (
        f'href="/software/{voce}">'
        in client.get("/software", params={"fornitore": "Fornitore Uno"}).text
    )
    assert (
        f'href="/software/{voce}">'
        not in client.get("/software", params={"fornitore": "Fornitore Quattro"}).text
    )


def test_stato_stima_e_filtri_nelle_attivita(client, excel):
    importa(client, excel)
    att = id_prima_attivita(client)
    scheda = client.get(f"/attivita/{att}").text
    dati = {
        "nome": re.search(r'name="nome"[^>]*value="([^"]*)"', scheda).group(1),
        "societa": re.search(r'name="societa"[^>]*value="([^"]*)"', scheda).group(1),
        "stato": "Informazioni mancanti",
    }
    assert (
        client.post(f"/attivita/{att}/dati", data=dati, follow_redirects=False).status_code == 303
    )
    client.post(f"/attivita/{att}/budget", data={
        "budget_2026_eur": "1000", "speso_2026_eur": "200", "da_spendere_2026_eur": "300",
    })  # fmt: skip
    assert "Under budget −" in client.get(f"/attivita/{att}").text
    elenco = client.get(
        "/attivita", params={"stato": "Informazioni mancanti", "esito": "under"}
    ).text
    assert f'href="/attivita/{att}">' in elenco and "Informazioni mancanti" in elenco
    assert f'href="/attivita/{att}">' not in client.get("/attivita", params={"esito": "over"}).text
    esportato = openpyxl.load_workbook(io.BytesIO(client.get("/attivita/esporta").content)).active
    assert "Stima vs budget" in [c.value for c in esportato[1]]


def test_i_valori_di_spesa_non_vanno_nel_file_budget_ma_restano_dopo_il_reimport(client, excel):
    importa(client, excel)
    voce = id_voce(client, "CRM", "Alfa")
    client.post(f"/software/{voce}/budget", data={"speso_2026_eur": "123"})
    importa(client, excel)
    assert "€\xa0123" in client.get(f"/software/{voce}").text
