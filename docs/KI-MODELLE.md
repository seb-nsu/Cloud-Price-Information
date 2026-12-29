# KI-Modelle: Preise je Million Token

Stand: 29.12.2026. Die Produktgruppe „KI-Modelle“ zeigt Listenpreise von Sprachmodellen je **1 Mio. Token** in EUR,
getrennt nach **Eingabe**, **Ausgabe** und **Zwischenspeicher** (Cache lesen, Cache schreiben). Sie nutzt denselben
Weg wie alle anderen Preise: Abruf, Vorschau, Freigabe, Archiv, Verlauf und Formatwächter.

- Oberfläche: Menüpunkt **KI-Modelle** (`/ki-modelle`), CSV-Export `/ki-modelle.csv`
- JSON: `/api/ki-modelle` (Übersicht) und `/api/ki-modelle?format=lang` (Export, eine Zeile je Tokenart)
- Code: `app/ki_modelle.py` (Zuordnung und Auswertung), `app/providers/aws.py` (Bedrock), `app/watch.py` (Formatwächter)

## 1. Machbarkeit: amtliche, maschinell lesbare Preisquellen

| Anbieter | Quelle | Maschinell lesbar | Tokenarten in der Quelle | Status in dieser Version |
|---|---|---|---|---|
| AWS (Bedrock) | Price List Bulk API, `AmazonBedrock` und `AmazonBedrockFoundationModels` je Region (CSV, öffentlich) | **ja**, live geprüft am 29.12.2026 (eu-central-1: 704 bzw. 424 Zeilen) | Eingabe, Ausgabe, Cache lesen/schreiben, Batch, Flex, Priority, Global, langer Kontext | **umgesetzt**, in `config.toml` eingeschaltet |
| Scaleway (Generative APIs) | Product Catalog API `v2alpha1` (öffentlich), Feld `properties.generative_apis.token_type` | ja, laut OpenAPI-Schema | `input_token`, `output_token`, `input_cached_token`, Batch über `consumption_mode` | Zuordnung umgesetzt; Scaleway-Modul übernimmt KI-Produkte schon; **nicht live geprüft** (Host im Testnetz gesperrt) |
| IONOS (AI Model Hub) | Preisliste auf docs.ionos.com (Markdown), keine Preis-API | teilweise: Tabelle „Preis pro Million Input-/Output-Token“ | Eingabe, Ausgabe | Zuordnung umgesetzt, Test mit gespeichertem Ausschnitt; **nicht live geprüft** |
| Microsoft Azure (Foundry/Azure OpenAI) | Retail Prices API (öffentlich) | ja | laut Doku Meter je Eingabe/Ausgabe/Cache, Einheit 1K | Zuordnung für Meternamen vorbereitet; Dienstname in `config.toml` **nicht** eingetragen, weil Dienstname und Meter nicht live prüfbar waren (Host gesperrt) |
| Google Cloud (Vertex AI) | Cloud Billing Catalog API (API-Key) | ja | SKU-Beschreibungen je Eingabe/Ausgabe/Cache | Zuordnung vorbereitet; Dienst „Vertex AI“ müsste in `services` ergänzt werden; **nicht live geprüft** (Key fehlt) |
| STACKIT (AI Model Serving) | PIM-API | vermutlich ja, gleiche API wie die übrigen STACKIT-Preise | unbekannt | **Annahme**: Token-SKUs erscheinen in der Gruppe „Data & AI“; nicht live geprüft |
| OVHcloud (AI Endpoints) | eigener öffentlicher Katalog `catalog.endpoints.ai.ovh.net/rest/v1/models_v2` | ja, laut Doku | „prompt“ und „completion“ | **nicht umgesetzt** (eigener Host, Format nur aus der Doku bekannt) |
| Open Telekom Cloud (AI Foundation Services) | nur Webseite bzw. Doku, nicht im Price Calculator API | nein | – | nicht umsetzbar ohne HTML-Lesen |
| Hetzner | keine KI-Modelle | – | – | entfällt |
| Hersteller direkt (OpenAI, Anthropic, Google AI Studio, Mistral) | nur Preisseiten (HTML) | **nein**, keine offizielle Preis-API | – | bewusst nicht umgesetzt (Regel: offizielle Preis-APIs vor HTML) |

Ergebnis: **machbar**. Mit AWS gibt es eine amtliche, maschinell lesbare Quelle, die die großen Hersteller
(Anthropic, OpenAI, Mistral, Meta, Google, Amazon, Qwen, DeepSeek u. a.) mit allen drei Tokenarten abdeckt.
Europäische Anbieter (Scaleway, IONOS) kommen über die vorhandenen Module dazu.

### Gegenprüfung mit Langfuse

Zum Gegenprüfen diente `worker/src/constants/default-model-prices.json` aus
[langfuse/langfuse](https://github.com/langfuse/langfuse), Commit `8cb8f7ffec776071e38d7a0f47eabc22de10467a`,
MIT-Lizenz (der Ordner liegt außerhalb der `ee/`-Bereiche). Die Datei wurde nur gelesen und nicht übernommen; im
Repo steht keine Kopie, und die App greift nicht darauf zu.

Verglichen wurden die AWS-Preise (eu-central-1, Stufen Standard und Global, ohne langen Kontext) mit dem
Standard-Tarif in Langfuse:

- 120 Modell-Stufen aus AWS, davon 45 mit Langfuse-Eintrag
- **90 Werte gleich** (Eingabe, Ausgabe, Cache lesen; Toleranz 0,1 %), alle in der Stufe Global
- **45 Werte abweichend**, alle in der Stufe Standard und alle genau um **Faktor 1,10** höher. Das ist der
  Aufschlag für regionale Endpunkte bei Bedrock; Langfuse führt die Herstellerpreise ohne Aufschlag.
- 75 Modell-Stufen ohne Langfuse-Eintrag (vor allem Partner-Modelle wie Qwen, GLM, Nova)

Die Prüfung lief als einmaliges Skript außerhalb des Repos; sie ist kein Teil der Tests, weil Tests ohne Netz
laufen müssen.

## 2. Zuordnung

Ein Preis gehört zur Produktgruppe, wenn seine Einheit auf „1 Mio. Token“ normiert wird (`1K tokens`,
`1M tokens`, „pro Million Input-Token“ …) und er ein On-Demand-Preis ist. Bei AWS muss außerdem ein Modell
angegeben sein (Bedrock-Funktionen wie die Prompt-Optimierung zählen nicht).

| Merkmal | Herkunft |
|---|---|
| Tokenart | Text aus Produkt, Einheit und Attributen (`Inference Type`, `Usage Type`, `token_type`, `meterName` …): Cache schreiben → Cache lesen → Ausgabe → Eingabe. Bild-, Audio- und Video-Token laufen als „Sonstige Token“ und stehen nicht in der Tabelle |
| Stufe | `standard`, `global`, `batch`, `flex`, `priority`, `ultrafast` und Kombinationen wie `batch+global`; „langer Kontext“ als eigener Zusatz |
| Modell | Anbieterfeld (`Model` bei AWS), sonst aus dem Produktnamen abgeleitet |
| Hersteller | Anbieterfeld (`Provider`, `provider_name`), sonst aus dem Modellnamen erkannt |

Je Anbieter, Region, Modell und Stufe entsteht eine Zeile. Gibt es für eine Tokenart mehrere Preise (z. B. Cache
schreiben für 5 Minuten und 1 Stunde), zeigt die Tabelle den niedrigsten; die übrigen stehen im Tooltip.

Es gibt keine neue Tabelle und keine Migration: Die Zuordnung wird beim Lesen aus den gespeicherten Preisen
berechnet. Der **Verlauf** kommt aus dem vorhandenen Archiv: Jeder Preis verlinkt auf `/verlauf`, die Spalte
„Änderungen“ zählt die archivierten Preisänderungen, und unter der Tabelle stehen die letzten Änderungen.

## 3. Formatwächter

Das Formatprofil je Abruf enthält zusätzlich die Zahl der Token-Preise je Tokenart. Gemeldet wird, wenn

- eine Tokenart, die bisher mindestens 3 Preise hatte, um mehr als `formatwaechter_einbruch` (Standard 30 %) einbricht
  oder verschwindet,
- mehr als 20 % der Token-Preise keiner Tokenart mehr zugeordnet werden können (Bezeichnungen geändert),
- bei AWS die Felder `Model` oder `Inference Type` in mehr als der Hälfte der Token-Preise fehlen.

Wie bei den anderen Meldungen bleibt das Ergebnis dann in der Vorschau (`formatwaechter = "freigabe"`).

## 4. Export für eine FinOps-Plattform

Vorschlag für eine Schnittstelle, die eine FinOps-Plattform lesen kann. Auf der Plattform selbst wurde nichts
geändert.

**Abruf:** `GET /api/ki-modelle?format=lang` (JSON, gleicher Zugangsschutz wie die Oberfläche) oder
`GET /ki-modelle.csv` (Semikolon, Dezimalkomma, UTF-8 mit BOM, wie die übrigen CSV-Exporte). Filter:
`provider`, `stufe` (Standard im Export: `alle`).

```json
{
  "schema": "cloud-preise.ki-modelle.v1",
  "einheit": "EUR je 1 Mio. Token",
  "spalten": ["provider", "region", "model", "vendor", "tier", "long_context", "token_type",
              "price_eur_per_1m_tokens", "list_price", "list_currency", "list_unit", "price_key",
              "valid_from", "last_checked", "source_date"],
  "total": 1,
  "items": [{
    "provider": "aws", "region": "eu-central-1", "model": "Claude Sonnet 5.5", "vendor": "Anthropic",
    "tier": "global", "long_context": false, "token_type": "eingabe",
    "price_eur_per_1m_tokens": 1.84, "list_price": 2.0, "list_currency": "USD", "list_unit": "1M tokens",
    "price_key": "…|…", "valid_from": "2026-12-29T09:00:00+00:00", "last_checked": "…", "source_date": "…"
  }]
}
```

| Spalte | Bedeutung |
|---|---|
| `provider`, `region` | Anbieter-Kürzel wie in `/api/anbieter`, Region laut Anbieter |
| `model`, `vendor` | Modell und Hersteller |
| `tier` | `standard`, `global`, `batch`, `flex`, `priority`, … |
| `long_context` | Preis gilt nur für langen Kontext (z. B. über 200 000 Token) |
| `token_type` | `eingabe`, `ausgabe`, `cache_lesen`, `cache_schreiben` |
| `price_eur_per_1m_tokens` | Normierter Preis in EUR (EZB-Referenzkurs des Abrufs) |
| `list_price`, `list_currency`, `list_unit` | Originalwerte des Anbieters, maßgeblich bei Abweichungen |
| `price_key` | Stabiler Schlüssel; Verlauf über `/api/verlauf?provider=…&key=…` |
| `valid_from` | Seit wann dieser Preis gilt (Übernahme in den Bestand) |
| `last_checked`, `source_date` | Letzter erfolgreicher Abruf, Stand laut Anbieter |

**Zuordnung zu FOCUS** (FinOps Open Cost and Usage Specification), als Orientierung für den Import. Annahme: Die
Plattform verarbeitet Listenpreise getrennt von Abrechnungsdaten und ordnet sie über Anbieter, Region und SKU zu.

| Export | FOCUS-Spalte |
|---|---|
| `provider` | `ProviderName` (bzw. `ServiceProviderName`) |
| `region` | `RegionId` |
| `price_key` | `SkuPriceId` |
| `list_price` / `list_currency` | `ListUnitPrice` / `BillingCurrency` (Originalwährung) |
| `list_unit` | `PricingUnit` |
| `model`, `token_type`, `tier` | `SkuPriceDetails` (z. B. `{"model": …, "token_type": …, "tier": …}`) |

**Abgleich auf der Plattform (Vorschlag):** täglich `format=lang` laden, je `price_key` nur Änderungen übernehmen,
bei `price_eur_per_1m_tokens` den Kurs des eigenen Abrechnungsmonats verwenden oder `list_price` selbst umrechnen.
Neue Spalten werden nur angehängt; eine inkompatible Änderung bekommt einen neuen `schema`-Wert.

## Annahmen und Grenzen

- **Annahme:** AWS „Standard“ ohne Global ist der regionale Endpunkt mit 10 % Aufschlag (aus dem Vergleich
  abgeleitet, nicht aus einer AWS-Aussage).
- **Annahme:** Azure-Meter und Google-SKUs heißen so wie in den Tests (`Inp`, `Outp`, `cached`, `glbl`); geprüft ist
  das nur an Beispieltexten, nicht an echten Antworten.
- Live geprüft wurde nur die AWS-Preisliste. Scaleway, IONOS, Azure, Google, STACKIT und OVHcloud waren aus der
  Entwicklungsumgebung nicht erreichbar.
- Die Modellerkennung aus Produktnamen ist eine Heuristik. Abweichende Schreibweisen desselben Modells bei
  verschiedenen Anbietern erscheinen als getrennte Zeilen.
- Preise unter etwa 0,000000005 € je Einheit zeigt die Normierung als 0 an (Rundung auf 8 Nachkommastellen, wie
  bisher für alle Preise); echte Token-Preise liegen weit darüber.
