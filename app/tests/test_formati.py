from datetime import UTC, date, datetime
from decimal import Decimal

from piattaforma_it.formati import data_it, euro, numero, percentuale


def test_numeri_e_importi_in_italiano():
    assert numero(Decimal("1562640")) == "1.562.640"
    assert numero(Decimal("51.6")) == "51,6"
    assert numero(None) == ""
    assert euro(Decimal("529721")) == "€ 529.721"
    assert euro(Decimal("12.4")) == "€ 12,40"
    assert percentuale(Decimal("30.2238")) == "+30,2%"


def test_date():
    assert data_it(date(2027, 3, 1)) == "01/03/2027"
    # orario UTC mostrato con il fuso di Roma (inverno: +1)
    assert data_it(datetime(2026, 12, 13, 22, 32, tzinfo=UTC)) == "13/12/2026 23:32"
