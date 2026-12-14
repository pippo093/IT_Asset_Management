from datetime import date
from decimal import Decimal

import pytest
from conftest import INTESTAZIONE_SOFTWARE, RIGHE_SOFTWARE, crea_excel

from piattaforma_it.importa_budget import ErroreImport, _data, _numero, leggi_file


def test_legge_solo_i_due_fogli_e_verifica_i_totali(excel):
    esito = leggi_file(excel, "budget.xlsx")

    assert len(esito.software.righe) == 3
    assert len(esito.attivita.righe) == 4
    assert esito.fogli_non_letti == ["Liste"]
    assert esito.software.totali_coerenti is True
    assert esito.attivita.totali_coerenti is True
    assert esito.software.totali_calcolati["budget_2027_eur"] == Decimal(1350)
    assert not esito.errori


def test_valori_letti_senza_inventare(excel):
    esito = leggi_file(excel, "budget.xlsx")
    crm, hr, antivirus = (r.valori for r in esito.software.righe)

    assert crm["qta_2027"] == Decimal("12.5")
    assert antivirus["data_rinnovo"] == date(2027, 3, 31)  # giorno/mese/anno
    assert antivirus["responsabile"] == "Anna Esempio"
    # il testo nella colonna data resta vuoto, con avviso e valore originale conservato
    assert hr["data_rinnovo"] is None
    assert esito.software.righe[1].originali["Data rinnovo"] == "ancora da confermare"
    avvisi = [a.messaggio for a in esito.avvisi if a.gravita == "attenzione"]
    assert any("ancora da confermare" in m for m in avvisi)


def test_totale_diverso_dal_file_blocca_l_import():
    contenuto = crea_excel(totale_software=(1150, 9999))
    esito = leggi_file(contenuto, "budget.xlsx")

    assert esito.software.totali_coerenti is False
    assert any("Totale diverso" in a.messaggio for a in esito.errori)


def test_colonne_riconosciute_dal_titolo_anche_in_altro_ordine():
    ordine = list(reversed(INTESTAZIONE_SOFTWARE))
    righe = [list(reversed(r)) for r in RIGHE_SOFTWARE]
    esito = leggi_file(crea_excel(righe_software=righe, colonne_software=ordine), "b.xlsx")

    assert [r.valori["prodotto"] for r in esito.software.righe] == [
        "CRM",
        "Gestionale HR",
        "Antivirus",
    ]
    assert esito.software.totali_coerenti is True


def test_riga_senza_nome_non_importata():
    righe = [*RIGHE_SOFTWARE, ["SW", "Alfa S.p.A.", "IT", None, None, None, 1, 1, 10, 0, 0]]
    esito = leggi_file(crea_excel(righe_software=righe), "budget.xlsx")

    assert len(esito.software.righe) == 3
    assert any("senza nome" in a.messaggio for a in esito.errori)


def test_fogli_mancanti():
    import io

    import openpyxl

    cartella = openpyxl.Workbook()
    cartella.active.title = "Altro"
    buffer = io.BytesIO()
    cartella.save(buffer)
    with pytest.raises(ErroreImport, match="mancano i fogli"):
        leggi_file(buffer.getvalue(), "vuoto.xlsx")


def test_file_non_excel():
    with pytest.raises(ErroreImport, match="non è un Excel"):
        leggi_file(b"Nome;Cognome\nMario;Rossi\n", "dati.xlsx")


@pytest.mark.parametrize(
    ("testo", "atteso"),
    [
        ("1.234,56", Decimal("1234.56")),
        ("1234,5", Decimal("1234.5")),
        ("1,234.56", Decimal("1234.56")),
        ("€ 2.000", Decimal("2000")),
        (51.6, Decimal("51.6")),
        (7, Decimal(7)),
    ],
)
def test_numeri(testo, atteso):
    assert _numero(testo) == (atteso, None)


def test_numero_non_valido():
    valore, errore = _numero("da definire")
    assert valore is None and "non è un numero" in errore


def test_date_in_formato_italiano():
    assert _data("10/03/2025") == (date(2025, 3, 10), None)  # 10 marzo, non 3 ottobre
    assert _data("2025-03-10") == (date(2025, 3, 10), None)
    assert _data("prossimo anno")[0] is None
