# Oberfläche in fünf Zuständen (Prüfung 29.12.2026, Nr. 7 bis 10 und 13 behoben am 30.12.2026)

Geprüft wurden 14 Seiten in den Zuständen **lädt**, **leer**, **Fehler**, **gefüllt** und **Extremfall**, jeweils
bei 1280 px und 390 px Breite (Chromium über Playwright, lokal gestartete App mit fünf vorbereiteten Datenbanken).

| Zustand | Aufbau der Testdatenbank |
|---|---|
| leer | neue Datenbank ohne Abrufe |
| lädt | Beispieldaten plus ein laufender AWS-Abruf |
| Fehler | Beispieldaten plus fehlgeschlagene Abrufe (AWS, STACKIT, Hetzner) mit Netzwerkfehler |
| gefüllt | Beispieldaten (`scripts/beispieldaten.py`) plus echter Bedrock-Ausschnitt |
| Extremfall | 450 Preise mit sehr langen Namen ohne Leerzeichen, langen Regionen und Kleinstpreisen |

Seiten: Aktuelle Preise, KI-Modelle, Vergleich (VMs, Speicher, Rabatte), Szenarien, Szenario hinzufügen, Bericht,
Archiv, Abrufprotokoll, Kurse, Zugänge, Verlauf, Abruf-Detail. Zusätzlich das abgelaufene Formular (CSRF) und die
Fehlerseite.

## Lückenliste

| # | Zustand | Lücke | Größe | Stand |
|---|---|---|---|---|
| 1 | gefüllt, Extremfall | Auf 390 px wurde die ganze Seite breiter als der Bildschirm (Tabellen auf 9 Seiten, Filterfelder auf 2 Seiten), auch auf 1280 px die Startseite | klein | **behoben**: Tabellen scrollen seitlich in einem eigenen Rahmen, Filterfelder auf Bildschirmbreite begrenzt. Nachmessung: keine Seite breiter als der Bildschirm |
| 2 | lädt | Der Hinweis „Abruf läuft: …“ zeigte nicht, wie lange der Abruf schon läuft; AWS-Abrufe dauern Minuten | klein | **behoben**: „(seit n min)“ je Anbieter, Hinweis wird Bildschirmlesern angesagt (`aria-live`) |
| 3 | Fehler | Abruffehler erschienen als technischer Text („URLError: <urlopen error …>“), abgeschnitten nach 160 Zeichen mitten im Wort | klein | **behoben**: verständlicher Hinweis mit Handlungsempfehlung für Netzwerk, Zeitüberschreitung, 401/403 und 429; Originaltext im Tooltip |
| 4 | Fehler | Abgelaufenes Formular (nach Neustart) verwarf alle Eingaben | klein | **behoben**: Eingaben werden übernommen und lassen sich mit neuem Token erneut absenden. Nur für Formulare derselben Seite (`Sec-Fetch-Site: same-origin`); Zugangsdaten werden nie zurückgeschrieben |
| 5 | Fehler | Fehlerseite (500) ohne Rückweg | klein | **behoben**: „Zurück (Eingaben bleiben erhalten)“ über den Browserverlauf und Link zur Startseite |
| 6 | leer, gefüllt, Extremfall | Neue Seite KI-Modelle | – | mit allen Zuständen gebaut: leer mit Hinweis, welche Anbieter Token-Preise liefern; Filter ohne Treffer mit „Filter zurücksetzen“ und erhaltenen Eingaben; Blättern ab 100 Zeilen; Warnung bei nicht zuordenbaren Token-Preisen |
| 7 | lädt | Fortschritt nur als „läuft seit“, nicht als „Bereich 3 von 8“ | mittel | **behoben**: „(Bereich 3 von 8, seit n min)“. Der Abrufprozess speichert den Zähler in `fetch_runs` (Migration auf Version 4). Nur bei Anbietern mit mehreren Bereichen: AWS, Azure, Google Cloud, Hetzner, Open Telekom Cloud |
| 8 | lädt | Der Hinweis auf einen laufenden Abruf erscheint nur auf der Startseite | mittel | **behoben**: Hinweisband auf allen anderen Seiten. Es lädt nie neu, sondern meldet am Ende „Abruf beendet“; Filtereingaben bleiben. Beginnt ein Abruf erst nach dem Öffnen der Seite, erscheint das Band beim nächsten Seitenaufruf |
| 9 | Fehler | „Zu Szenario hinzufügen“ mit unbekanntem Preis oder gelöschtem Szenario leitet ohne Meldung weiter | mittel | **behoben**: Meldung, was fehlt, und nichts wird angelegt. Bei gelöschtem Szenario erscheint das Formular mit den Eingaben erneut, ohne ein anderes Szenario vorzuwählen. Gelöschte Szenarien und Positionen melden sich auch beim Öffnen und Ändern |
| 10 | Fehler | Ungültige Zahlen in Szenario-Formularen (Menge, Wachstum) werden still durch den Standardwert ersetzt statt gemeldet | mittel | **behoben**: Der Server lehnt ab und zeigt das Formular mit Meldung, Eingaben und Fokus im Feld erneut. Annahme für die Grenzen (wie bisher, aber gemeldet statt still gekappt): Menge ab 0, Wachstum −100 bis 1000 %, Laufzeit 1 bis 120 ganze Monate |
| 11 | Extremfall | Sehr kleine Preise (unter etwa 0,000000005 € je Einheit) erscheinen normiert als 0, weil `price_norm` auf 8 Stellen gerundet wird | klein, aber Datenänderung | offen: Änderung der Rundung betrifft gespeicherte Werte und den Abgleich; bei echten Preisen nicht beobachtet |
| 12 | Extremfall | Sehr lange Namen ohne Leerzeichen machen Zeilen sehr hoch (Spalte „Dienst“) | klein | hingenommen: seitliches Scrollen (Nr. 1) hält die Seite bedienbar |
| 13 | Extremfall | Ein Punkt gilt in Zahlenfeldern als Komma: „2.000“ wird als 2 gespeichert, nicht als 2000 | mittel | **behoben**: Punkt oder Komma mit genau drei Ziffern dahinter („2.000“, „2,000“, „1.234.567“) wird abgelehnt, mit Hinweis „Bitte 2000 oder 2,0 schreiben“; die Eingabe bleibt stehen. „2,5“, „0,125“ und „2000“ gehen weiter. Gilt für Szenarien, Vergleichsfilter und API-Parameter. Gespeicherte Werte mit drei Nachkommastellen zeigt das Formular mit einer Null mehr („1.1250“), damit sie sich unverändert speichern lassen |

Nicht als Lücke gezählt: Der Bericht zeigt bei den Beispieldaten den Leer-Hinweis, weil sie für den
Standardzeitraum zu alt sind; der Hinweis erklärt, was zu tun ist.

## Wie nachprüfen

`python -m unittest tests.test_ux tests.test_web tests.test_ki_modelle` prüft die behobenen Punkte ohne Browser. Die Messung der
Seitenbreite lief mit einem einmaligen Playwright-Skript außerhalb des Repos.
