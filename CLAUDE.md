# Cloud-Preise (Cloud Price Information)

Ruft die öffentlichen Listenpreise von STACKIT, IONOS, Open Telekom Cloud, Azure, AWS, Google Cloud,
Hetzner, Scaleway und OVHcloud ab, zeigt den neuesten Stand und archiviert ältere Preise.
Python, SQLite, eigene Web-Oberfläche.

## Befehle

- Starten: `start.bat` / `start.sh` oder `python -m app`
- Prüfen: `python -m unittest discover -s tests -t .` (läuft ohne Netz)
- Beispieldaten: `python scripts/beispieldaten.py <ordner>`

## Aufbau

- `app/providers/<anbieter>.py`: ein Abruf-Modul je Anbieter, meist über die offizielle Preis-API
- `app/normalize.py`, `app/compare.py`, `app/fx.py`: Normalisierung, Vergleich, EZB-Kurse
- `app/db.py`: SQLite mit Migrationen; `app/web.py`, `app/pages*.py`: Oberfläche; `app/api.py`: JSON-API
- `docs/ANBIETER.md`, `docs/API.md`, `docs/BETRIEB.md`, `docs/KONZEPT.md`

## Regeln

- Abrufe landen zuerst in der Vorschau; der Bestand ändert sich erst nach der Freigabe.
- Neuer Anbieter: Modul unter `app/providers/`, Test mit gespeicherter Antwort (kein Netz in Tests), Eintrag in `docs/ANBIETER.md`.
- Offizielle Preis-APIs vor dem Lesen von HTML-Seiten bevorzugen.
- Schemaänderung nur mit Migration in `app/db.py`.
