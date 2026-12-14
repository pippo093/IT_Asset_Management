"""Formati italiani per numeri, importi e date."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

FUSO_ORARIO = ZoneInfo("Europe/Rome")


def _decimale(valore: object) -> Decimal:
    if isinstance(valore, Decimal):
        return valore
    if isinstance(valore, float):
        return Decimal(repr(valore))
    return Decimal(str(valore))


def _vuoto(valore: object) -> bool:
    # Comprende i valori non definiti dei template (Jinja2 Undefined vale "").
    return valore is None or not str(valore).strip()


def numero(valore: object, decimali: int | None = None) -> str:
    """1234567.5 -> "1.234.567,5". Senza `decimali` mostra solo quelli necessari (max 2)."""
    if _vuoto(valore):
        return ""
    d = _decimale(valore)
    if decimali is None:
        esponente = d.normalize().as_tuple().exponent
        decimali = 0 if not isinstance(esponente, int) or esponente >= 0 else min(2, -esponente)
    arrotondato = d.quantize(Decimal(1).scaleb(-decimali), rounding=ROUND_HALF_UP)
    testo = f"{arrotondato:,.{decimali}f}"
    return testo.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def per_modulo(valore: object) -> str:
    """Numero da mettere in una casella di testo: 1250.50 -> "1250,5", senza migliaia."""
    if _vuoto(valore):
        return ""
    return format(_decimale(valore).normalize(), "f").replace(".", ",")


def euro(valore: object) -> str:
    """Importo in euro: senza decimali se intero, altrimenti con due decimali."""
    if _vuoto(valore):
        return ""
    d = _decimale(valore)
    decimali = 0 if d == d.to_integral_value() else 2
    return f"€\u00a0{numero(d, decimali)}"  # spazio non separabile tra € e cifra


def percentuale(valore: object) -> str:
    if _vuoto(valore):
        return ""
    d = _decimale(valore)
    segno = "+" if d > 0 else ""
    return f"{segno}{numero(d, 1)}%"


def data_it(valore: date | datetime | None) -> str:
    if valore is None:
        return ""
    if isinstance(valore, datetime):
        # SQLite restituisce date senza fuso: sono salvate in UTC.
        if valore.tzinfo is None:
            valore = valore.replace(tzinfo=UTC)
        return valore.astimezone(FUSO_ORARIO).strftime("%d/%m/%Y %H:%M")
    return valore.strftime("%d/%m/%Y")


def oggi() -> date:
    """Data di oggi in Italia (il server può avere l'orologio in UTC)."""
    return datetime.now(FUSO_ORARIO).date()
