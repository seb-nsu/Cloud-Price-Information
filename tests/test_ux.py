"""UX-Prüfung 12/2026: Zustände lädt, Fehler und Extremfall (kleine Lücken, siehe docs/UX-ZUSTAENDE.md)."""
from __future__ import annotations

import json
import unittest

from app import pages, web
from app.db import now_iso
from app.ui import error_page, layout

from .helpers import TempDB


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

    def test_tables_scroll_instead_of_widening_page(self):
        html = layout("x", "<table><tr><td>a</td></tr></table>").decode()
        self.assertIn('<div class="tblwrap"><table>', html)
        self.assertIn("</table></div>", html)


if __name__ == "__main__":
    unittest.main()
