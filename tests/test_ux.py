"""UX-Prüfung 12/2026: Zustände lädt, Fehler und Extremfall (kleine Lücken, siehe docs/UX-ZUSTAENDE.md)."""
from __future__ import annotations

import json
import sqlite3
import unittest
from unittest import mock

from app import i18n, jobs, pages, web
from app.db import now_iso
from app.models import FetchResult, ScopeCollector
from app.number_input import AmbiguousNumber, parse_number
from app.providers import PROVIDERS, aws, azure, otc
from app.ui import ambiguous_message, error_page, layout

from .helpers import TempDB, rec


def running(db, provider="aws", **cols) -> None:
    values = {"provider": provider, "started_at": now_iso(), "status": "running", "heartbeat": now_iso(), **cols}
    with db.connect() as con:
        con.execute(f"INSERT INTO fetch_runs ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", list(values.values()))


class UxStateTests(unittest.TestCase):
    def test_expired_form_keeps_input_for_same_site(self):
        form = {"csrf": "alt", "name": "Mein <Szenario>", "quantity": "3"}
        html = web.resubmit_form(["szenarien"], form, same_site=True)
        self.assertIn("Erneut absenden", html)
        self.assertIn('value="Mein &lt;Szenario&gt;"', html)          # Eingabe erhalten, maskiert
        self.assertIn(f'value="{web.CSRF_TOKEN}"', html)               # neues Token
        self.assertNotIn('value="alt"', html)

    def test_expired_form_from_unknown_origin_is_not_resubmittable(self):
        html = web.resubmit_form(["szenario", "1", "loeschen"], {"csrf": "x"}, same_site=False)
        self.assertNotIn("Erneut absenden", html)
        self.assertNotIn(web.CSRF_TOKEN, html)

    def test_credentials_are_never_echoed(self):
        html = web.resubmit_form(["zugaenge"], {"csrf": "x", "HCLOUD_TOKEN": "geheim"}, same_site=True)
        self.assertNotIn("geheim", html)

    def test_error_page_has_way_back(self):
        html = error_page("Interner Fehler")
        self.assertIn("history.back()", html)
        self.assertIn('href="./"', html)

    def test_fetch_error_hint(self):
        self.assertIn("nicht erreichbar",
                      pages.fetch_error_hint("URLError: <urlopen error [Errno -3] Temporary failure in name resolution>"))
        self.assertIn("Zugänge", pages.fetch_error_hint("HTTPError: HTTP Error 403: Forbidden"))
        self.assertEqual(pages.fetch_error_hint("ValueError: irgendwas"), "")

    def test_status_reports_start_of_running_fetch(self):
        with TempDB() as t, t.db.connect() as con:
            con.execute("INSERT INTO fetch_runs (provider, started_at, status, triggered_by, heartbeat) "
                        "VALUES ('aws', ?, 'running', 'test', ?)", (now_iso(), now_iso()))
            con.commit()
            data = json.loads(pages.status_json(t.db))
            self.assertTrue(data["providers"]["aws"]["running"])
            self.assertTrue(data["providers"]["aws"]["started_at"])
            self.assertIsNone(data["providers"]["stackit"]["started_at"])

    def test_fetch_reports_section_n_of_m(self):
        seen = []

        def fetch(cfg):
            col = ScopeCollector(total=3)
            for scope in ("a", "b", "c"):
                def one(scope=scope):
                    seen.append(json.loads(pages.status_json(t.db))["providers"]["aws"])
                    if scope == "b":
                        raise RuntimeError("Bereich nicht erreichbar")
                    return [rec(scope, 1.0)]
                col.run(scope, one)
            return col.result()

        with TempDB() as t, mock.patch("app.jobs.fx.refresh", return_value="Kurse aktuell"), \
                mock.patch.object(PROVIDERS["aws"], "fetch", fetch):
            run = jobs.run_provider(t.db, "aws")
            after = json.loads(pages.status_json(t.db))["providers"]["aws"]
        self.assertEqual(run["status"], "ok", run["message"])
        self.assertEqual([(s["scope_no"], s["scope_total"]) for s in seen], [(1, 3), (2, 3), (3, 3)])
        self.assertIsNone(after["scope_no"])                             # nur während des Abrufs

    def test_providers_announce_all_their_sections(self):
        fail = mock.Mock(side_effect=OSError("kein Netz"))
        cases = [(aws, {"services": ["AmazonEC2", "AmazonS3"], "regions": ["eu-central-1", "eu-west-1"]}, 4),
                 (azure, {"services": ["Storage", "Bandwidth"], "regions": ["a", "b"], "price_types": ["Consumption"]}, 3),
                 (otc, {"services": ["ecs", "evs"], "regions": ["eu-de"]}, 2)]
        for module, cfg, total in cases:
            with self.subTest(module.__name__), mock.patch(f"{module.__name__}.ScopeCollector", wraps=ScopeCollector) as made:
                with self.assertRaisesRegex(RuntimeError, "Alle Abrufe fehlgeschlagen"):
                    module.fetch(cfg, fail)
                made.assert_called_once_with(total=total)
                self.assertEqual(fail.call_count, total)
                fail.reset_mock()

    def test_progress_failure_does_not_stop_the_fetch(self):
        def fetch(cfg):
            with mock.patch.object(t.db, "connect", side_effect=sqlite3.OperationalError("database is locked")), self.assertLogs("app.jobs", "WARNING"):
                col = ScopeCollector(total=2)
                col.run("a", lambda: [rec("a", 1.0)])
            return col.result()

        with TempDB() as t, mock.patch.object(PROVIDERS["aws"], "fetch", fetch):
            self.assertIsInstance(jobs._fetch(t.db, "aws", 1, {}), FetchResult)

    def test_running_fetch_is_shown_on_every_page_without_reload(self):
        with TempDB() as t:
            running(t.db)
            home = pages.page_prices(t.db, {}, "x").decode()
            other = [pages.page_archive(t.db, {}), pages.page_scenarios(t.db, "x"), pages.page_log(t.db, {})]
            with i18n.use("en"):
                english = pages.page_archive(t.db, {}).decode()
        self.assertIn('id="running"', home)
        self.assertNotIn('id="runband"', home)                           # nicht doppelt
        for html in (h.decode() for h in other):
            self.assertIn('id="runband"', html)
            self.assertNotIn('id="running"', html)
            self.assertIn("running.length===0 && home){ location.reload()", html)   # Neuladen nur auf der Startseite
        self.assertIn('data-scope="section {n} of {m}"', english)

    def test_number_notation(self):
        for raw in ("2.000", "2,000", "-2.000", "1.234.567", "12,345", " 999.999 "):
            with self.assertRaises(AmbiguousNumber, msg=raw):
                parse_number(raw)
        for raw, value in (("2.5", 2.5), ("2,5", 2.5), ("0.125", 0.125), ("0,125", 0.125), ("2000", 2000), ("2,0", 2), ("2.0000", 2),
                           ("1234.567", 1234.567), (1.125, 1.125), (2, 2)):    # echte Zahlen (JSON, Datenbank) bleiben
            self.assertEqual(parse_number(raw), value, raw)
        with self.assertRaises(ValueError):
            parse_number("1.234,56")
        self.assertIn("Bitte 1125 oder 1,1250 schreiben", ambiguous_message("Menge", "1.125"))
        i18n.set_lang("en")
        try:
            self.assertEqual(ambiguous_message("Quantity", "2,000"), "“Quantity”: “2,000” is ambiguous. Please enter 2000 or 2.0.")
            self.assertIn("without thousands separators: 1234567", ambiguous_message("Quantity", "1,234,567"))
        finally:
            i18n.set_lang("de")

    def test_tables_scroll_instead_of_widening_page(self):
        html = layout("x", "<table><tr><td>a</td></tr></table>").decode()
        self.assertIn('<div class="tblwrap"><table>', html)
        self.assertIn("</table></div>", html)


if __name__ == "__main__":
    unittest.main()
