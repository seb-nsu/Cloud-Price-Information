"""Zahlen aus Textfeldern und Adressparametern lesen, und so anzeigen, dass sie sich unverändert wieder einlesen lassen.

Punkt und Komma gelten beide als Dezimalzeichen. „2.000“ kann aber 2 oder 2000 heißen und wird deshalb nie geraten.
"""
from __future__ import annotations

import re
from decimal import Decimal

# Ein bis drei Ziffern ohne führende Null, danach nur Dreiergruppen: „2.000“, „2,000“, „1.234.567“, nicht „0.125“
_GROUPED = re.compile(r"[+-]?[1-9]\d{0,2}([.,])\d{3}(?:\1\d{3})*")


class AmbiguousNumber(Exception):
    """Als Tausendertrennung lesbar. Kein ValueError, damit kein Aufrufer sie still durch einen Standardwert ersetzt."""


def is_ambiguous(raw) -> bool:
    return isinstance(raw, str) and _GROUPED.fullmatch(raw.strip()) is not None


def parse_number(raw) -> float:
    """Wie float(), aber mit Komma. Echte Zahlen (Datenbank, JSON) bleiben, wie sie sind."""
    if is_ambiguous(raw):
        raise AmbiguousNumber(raw.strip())
    return float(raw.replace(",", ".") if isinstance(raw, str) else raw)


def input_text(value: float) -> str:
    """Vorbelegung eines Zahlenfelds: ohne Rundung und nie mehrdeutig (1,125 erscheint als „1.1250“)."""
    s = format(Decimal(repr(float(value))), "f")
    s = s.rstrip("0").rstrip(".") if "." in s else s
    return s + "0" if is_ambiguous(s) else s


def readings(raw: str) -> list[str]:
    """Eindeutige Schreibweisen für eine mehrdeutige Eingabe: „2.000“ -> 2000 und 2.0, „1.234.567“ -> 1234567."""
    parts = re.split("[.,]", raw.strip())
    out = ["".join(parts)]
    if len(parts) == 2:
        s = input_text(float(".".join(parts)))
        out.append(s if "." in s else s + ".0")
    return out
