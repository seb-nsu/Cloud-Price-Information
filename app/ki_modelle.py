"""Produktgruppe „KI-Modelle“: Preise je Million Token für Eingabe, Ausgabe und Zwischenspeicher.

Die Preise kommen aus den normalen Abruf-Modulen (AWS Bedrock, Scaleway Generative APIs, IONOS AI Model Hub,
bei passender Konfiguration auch Azure, Google und STACKIT) und durchlaufen wie alle anderen Preise Vorschau,
Freigabe, Archiv und Formatwächter. Dieses Modul ordnet einen Token-Preis beim Lesen zu:

* Tokenart  – eingabe, ausgabe, cache_lesen, cache_schreiben (andere Modalitäten wie Bild/Audio: „sonstige“)
* Stufe     – standard, global, batch, flex, priority, … (Langer Kontext als eigener Zusatz)
* Modell    – Modellname laut Anbieter, sonst aus dem Produktnamen abgeleitet
* Hersteller – laut Anbieter, sonst aus dem Modellnamen erkannt

Es gibt keine eigene Tabelle: die Zuordnung wird aus Produkt, Einheit und Attributen berechnet. Ändert sich
die Zuordnungslogik, ist deshalb keine Migration nötig.
"""
from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from .db import Database
from .models import PT_ON_DEMAND
from .normalize import U_TOKENS
from .sovereignty import Classifier

ARTEN = ("eingabe", "ausgabe", "cache_lesen", "cache_schreiben")
ART_LABEL = {"eingabe": "Eingabe", "ausgabe": "Ausgabe", "cache_lesen": "Cache lesen",
             "cache_schreiben": "Cache schreiben", "sonstige": "Sonstige Token"}

# Reihenfolge zählt: Cache vor Eingabe (Cache-Preise sind Eingabe-Token), Ausgabe vor Eingabe
_ART_RX = (
    ("cache_schreiben", re.compile(r"cache[\s_-]*(write|creation|schreib)|cachewrite", re.I)),
    ("cache_lesen", re.compile(r"cache[\s_-]*(read|hit|les)|cached|\bcchd\b|cacheread|zwischenspeicher", re.I)),
    ("ausgabe", re.compile(r"output|\boutp\b|completion|ausgabe", re.I)),
    ("eingabe", re.compile(r"input|\binp\b|prompt|eingabe", re.I)),
)
_OTHER_MODAL = re.compile(r"image|audio|video|bild|speech|vision", re.I)
_TIERS = (("batch", re.compile(r"batch", re.I)), ("flex", re.compile(r"flex", re.I)),
          ("priority", re.compile(r"priority", re.I)), ("ultrafast", re.compile(r"ultrafast|fast mode", re.I)),
          ("global", re.compile(r"global|\bglbl\b", re.I)))
_LONG_CTX = re.compile(r"long[\s_-]*(ctx|context)|langer kontext|>\s*200k|above[\s_-]*200k", re.I)
STUFE_LABEL = {"standard": "Standard", "global": "Global", "batch": "Batch", "flex": "Flex",
               "priority": "Priorität", "ultrafast": "Schnell"}

_VENDORS = (
    (r"claude|anthropic", "Anthropic"), (r"\bgpt|openai|\bo[134]\b|whisper|dall", "OpenAI"),
    (r"gemini|gemma|palm", "Google"), (r"llama|meta\b", "Meta"),
    (r"mistral|mixtral|ministral|codestral|pixtral|magistral|devstral|voxtral", "Mistral AI"),
    (r"qwen", "Qwen"), (r"deepseek", "DeepSeek"), (r"nova|titan", "Amazon"), (r"\bglm|z ?ai", "Z AI"),
    (r"kimi|moonshot", "Moonshot AI"), (r"grok|xai", "xAI"), (r"command|cohere", "Cohere"),
    (r"nemotron|nvidia", "Nvidia"), (r"minimax", "Minimax AI"), (r"teuken", "OpenGPT-X"),
    (r"bge|baai", "BAAI"), (r"flux", "Black Forest Labs"),
)
_STRIP = re.compile(
    r"\b(preis|price|pro|per|je|million|mio\.?|1m|1k|tokens?|input|output|inp|outp|eingabe|ausgabe|prompt|"
    r"completion|cached?|read|write|lesen|schreiben|hit|regional|regnl|glbl|global|batch|flex|priority|text|"
    r"count|on-demand|inference|standard|-?token)\b", re.I)


def _text(service: str, product: str, unit: str, attrs: dict[str, Any]) -> str:
    parts = [service, product, unit]
    for k in ("Inference Type", "Feature Type", "Token Type", "Usage Type", "service_tier", "token_type",
              "consumption_mode", "meterName", "skuName", "productName", "Originalangabe"):
        v = attrs.get(k)
        if v:
            parts.append(str(v))
    return " ".join(parts).replace("_", " ")


def tokenart(text: str) -> str | None:
    for art, rx in _ART_RX:
        if rx.search(text):
            return art
    return None


def stufe(text: str) -> tuple[str, bool]:
    """-> (Stufe, Langer Kontext)."""
    found = [k for k, rx in _TIERS if rx.search(text)]
    if not found:
        tier = "standard"
    elif len(found) > 1 and "global" in found:      # z. B. „global-flex“
        tier = "+".join(x for x in found if x != "global") + "+global"
    else:
        tier = found[0]
    return tier, bool(_LONG_CTX.search(text))


_VENDOR_ALIAS = {"mistral": "Mistral AI", "mistralai": "Mistral AI", "meta llama": "Meta", "zai": "Z AI"}


def vendor_of(model: str, given: str = "") -> str:
    if given:
        return _VENDOR_ALIAS.get(given.strip().casefold(), given.strip())
    for rx, name in _VENDORS:
        if re.search(rx, model, re.I):
            return name
    return ""


def model_of(provider: str, product: str, attrs: dict[str, Any]) -> str:
    if attrs.get("Model"):
        return str(attrs["Model"]).strip()
    name = product
    if provider == "ionos":   # „AI Model Hub · Large Language Models: Qwen3.5-9B – Preis pro Million Input-Token“
        name = product.split(" – ")[0].rsplit(": ", 1)[-1]
    name = re.split(r"\s+·\s+", name)[0] if provider != "ionos" else name
    name = _STRIP.sub(" ", name.replace("_", " "))
    return re.sub(r"\s{2,}", " ", name).strip(" -–·:/()[]")


def classify(provider: str, service: str, product: str, unit: str, unit_norm: str,
             attrs: dict[str, Any]) -> dict | None:
    """Ordnet einen Preis der Produktgruppe KI-Modelle zu; None, wenn es kein Token-Preis ist."""
    if unit_norm != U_TOKENS:
        return None
    if provider == "aws" and not attrs.get("Model"):
        return None       # Bedrock-Funktionen ohne Modell (z. B. Prompt-Optimierung) sind keine Modellpreise
    text = _text(service, product, unit, attrs)
    art = tokenart(text)
    if art and _OTHER_MODAL.search(" ".join(str(attrs.get(k, "")) for k in
                                            ("Inference Type", "Usage Type", "token_type", "meterName"))
                                   + " " + product):
        art = "sonstige"
    tier, long_ctx = stufe(text)
    model = model_of(provider, product, attrs)
    return {"art": art, "stufe": tier, "langer_kontext": long_ctx, "modell": model,
            "hersteller": vendor_of(model, str(attrs.get("Provider") or attrs.get("provider_name") or ""))}


# ------------------------------------------------------------------ Auswertung
def _load(db: Database, provider: str = "") -> list[dict]:
    sql = ("SELECT provider, key, service, product, region, unit, price, currency, price_type, attributes, "
           "unit_norm, price_norm, valid_from, last_checked, source_date FROM prices_current "
           "WHERE unit_norm=? AND price_type=?")
    args: list = [U_TOKENS, PT_ON_DEMAND]
    if provider:
        sql += " AND provider=?"
        args.append(provider)
    out = []
    with db.connect() as con:
        changes = {(r[0], r[1]): r[2] for r in con.execute(
            "SELECT provider, key, COUNT(*) FROM prices_archive WHERE unit_norm=? AND reason='Preisänderung' "
            "GROUP BY provider, key", (U_TOKENS,))}
        for r in con.execute(sql, args):
            d = dict(r)
            d["attrs"] = json.loads(d.pop("attributes") or "{}")
            c = classify(d["provider"], d["service"], d["product"], d["unit"], d["unit_norm"], d["attrs"])
            if not c:
                continue
            d.update(c)
            d["n_changes"] = changes.get((d["provider"], d["key"]), 0)
            out.append(d)
    return out


def rows(db: Database, params: dict) -> dict:
    """Je Anbieter, Region, Modell und Stufe eine Zeile mit den Preisen je Tokenart (EUR je 1 Mio. Token).

    Gibt es für eine Tokenart mehrere Preise (z. B. Cache-Schreiben 5 min und 1 h), gilt der niedrigste;
    die übrigen stehen in `varianten`.
    """
    want_tier = params.get("stufe", "standard")
    words = [w.casefold() for w in (params.get("q") or "").split()]
    region = (params.get("region") or "").casefold()
    vendor = (params.get("hersteller") or "").casefold()
    souv = params.get("souv", "")
    with_long = params.get("langer_kontext") in ("1", "ja", "true")
    cls = Classifier()
    groups: dict[tuple, dict] = {}
    unassigned = 0
    for d in _load(db, params.get("provider", "")):
        if not d["art"]:
            unassigned += 1
            continue
        if d["art"] == "sonstige":
            continue
        if want_tier not in ("", "alle") and d["stufe"] != want_tier:
            continue
        if d["langer_kontext"] and not with_long:
            continue
        if words and not all(w in f"{d['modell']} {d['product']} {d['hersteller']}".casefold() for w in words):
            continue
        if region and region not in d["region"].casefold():
            continue
        if vendor and vendor != d["hersteller"].casefold():
            continue
        if not cls.matches(d["provider"], d["region"], souv):
            continue
        g = (d["provider"], d["region"], d["modell"].casefold(), d["stufe"], d["langer_kontext"])
        row = groups.setdefault(g, {"provider": d["provider"], "region": d["region"], "modell": d["modell"],
                                    "hersteller": d["hersteller"], "stufe": d["stufe"],
                                    "langer_kontext": d["langer_kontext"], "preise": {}, "varianten": {},
                                    "stand": "", "n_changes": 0,
                                    "souv": cls.classify(d["provider"], d["region"])})
        cell = {"eur": d["price_norm"], "price": d["price"], "currency": d["currency"], "unit": d["unit"],
                "key": d["key"], "product": d["product"], "valid_from": d["valid_from"]}
        cur = row["preise"].get(d["art"])
        if cur is None or (d["price_norm"] or 0) < (cur["eur"] or 0):
            if cur:
                row["varianten"].setdefault(d["art"], []).append(cur)
            row["preise"][d["art"]] = cell
        else:
            row["varianten"].setdefault(d["art"], []).append(cell)
        row["stand"] = max(row["stand"], d["valid_from"] or "")
        row["n_changes"] += d["n_changes"]
    out = list(groups.values())
    sort = params.get("sort", "eingabe")
    if sort in ARTEN:
        out.sort(key=lambda r: ((r["preise"].get(sort) or {}).get("eur") is None,
                                (r["preise"].get(sort) or {}).get("eur") or 0, r["modell"].casefold()))
    elif sort == "aenderung":
        out.sort(key=lambda r: r["stand"], reverse=True)
    else:
        out.sort(key=lambda r: (r["hersteller"].casefold(), r["modell"].casefold(), r["provider"]))
    vendors = sorted({r["hersteller"] for r in out if r["hersteller"]})
    return {"items": out, "n": len(out), "nicht_zugeordnet": unassigned, "hersteller": vendors}


def recent_changes(db: Database, limit: int = 20) -> list[dict]:
    """Letzte Preisänderungen bei Token-Preisen (Verlauf der Produktgruppe)."""
    with db.connect() as con:
        rs = [dict(r) for r in con.execute(
            "SELECT provider, key, product, region, unit, price, new_price, currency, valid_to, reason, attributes, "
            "service, unit_norm FROM prices_archive WHERE unit_norm=? ORDER BY valid_to DESC LIMIT ?",
            (U_TOKENS, limit))]
    for r in rs:
        attrs = json.loads(r.pop("attributes") or "{}")
        c = classify(r["provider"], r["service"], r["product"], r["unit"], r["unit_norm"], attrs) or {}
        r.update({"modell": c.get("modell", ""), "art": c.get("art") or ""})
    return rs


# ------------------------------------------------------------------ Export (Langformat, eine Zeile je Tokenart)
EXPORT_COLUMNS = ("provider", "region", "model", "vendor", "tier", "long_context", "token_type",
                  "price_eur_per_1m_tokens", "list_price", "list_currency", "list_unit", "price_key",
                  "valid_from", "last_checked", "source_date")


def export_rows(db: Database, params: dict) -> list[dict]:
    want_tier = params.get("stufe", "alle")
    out = []
    for d in _load(db, params.get("provider", "")):
        if not d["art"] or d["art"] == "sonstige":
            continue
        if want_tier not in ("", "alle") and d["stufe"] != want_tier:
            continue
        out.append({"provider": d["provider"], "region": d["region"], "model": d["modell"],
                    "vendor": d["hersteller"], "tier": d["stufe"], "long_context": d["langer_kontext"],
                    "token_type": d["art"], "price_eur_per_1m_tokens": d["price_norm"], "list_price": d["price"],
                    "list_currency": d["currency"], "list_unit": d["unit"], "price_key": d["key"],
                    "valid_from": d["valid_from"], "last_checked": d["last_checked"],
                    "source_date": d["source_date"]})
    out.sort(key=lambda r: (r["provider"], r["model"].casefold(), r["region"], r["tier"], r["token_type"]))
    return out


def export_csv(db: Database, params: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(EXPORT_COLUMNS)
    for r in export_rows(db, params):
        vals = []
        for c in EXPORT_COLUMNS:
            v = r[c]
            if isinstance(v, bool):
                v = "1" if v else "0"
            elif isinstance(v, float):   # Dezimalkomma wie die übrigen CSV-Exporte, ohne Exponentenschreibweise
                v = f"{v:.12f}".rstrip("0").rstrip(".").replace(".", ",")
            elif isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):   # keine Formeln in Tabellenprogrammen
                v = "'" + v
            vals.append("" if v is None else v)
        w.writerow(vals)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")
