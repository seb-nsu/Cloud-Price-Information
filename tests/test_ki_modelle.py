"""Produktgruppe KI-Modelle: AWS Bedrock (echter Ausschnitt), Zuordnung, Verlauf, Formatwächter, Oberfläche, Export."""
from __future__ import annotations

import json
import unittest

from app import api, ki_modelle, sync, watch
from app.models import FetchResult, PriceRecord
from app.normalize import U_TOKENS, normalize_unit
from app.pages_extra import page_ki_models
from app.providers import aws, ionos

from .helpers import FIX, TempDB

USD = {"EUR": 1.0, "USD": 1.25}   # feste Testkurse (Einheiten je 1 EUR)


def bedrock_records() -> list[PriceRecord]:
    """Ausschnitt aus der AWS Price List (AmazonBedrock und AmazonBedrockFoundationModels, eu-central-1,
    Abruf 29.12.2026): Mistral Large 3, Nova 2.0 Lite, Claude Sonnet 5.5, Prompt-Optimierung, Modell-Speicher."""
    out = []
    for svc, name in (("AmazonBedrock", "aws_bedrock.csv"), ("AmazonBedrockFoundationModels", "aws_bedrock_fm.csv")):
        with open(FIX / name, encoding="utf-8", newline="") as fh:
            _, recs = aws.parse_offer(svc, "eu-central-1", fh, {"term_types": ["OnDemand"]})
        for r in recs:
            r.scope = f"{svc}/eu-central-1"
        out.extend(recs)
    return out


def cls(r: PriceRecord, provider: str = "aws") -> dict | None:
    return ki_modelle.classify(provider, r.service, r.product, r.unit, normalize_unit(r.unit)[0], r.attributes)


def fetch(recs) -> FetchResult:
    return FetchResult(recs, scopes_ok={r.scope for r in recs})


class BedrockParseTests(unittest.TestCase):
    def test_parse_real_excerpt(self):
        recs = bedrock_records()
        self.assertEqual(len(recs), 57)
        self.assertTrue(all(r.category == "KI" for r in recs))
        sonnet = [r for r in recs if r.attributes.get("Model") == "Claude Sonnet 5.5"]
        self.assertEqual(len(sonnet), 10)
        self.assertTrue(all(r.unit == "1M tokens" and r.currency == "USD" for r in sonnet))
        # Varianten aus dem Usage Type stehen im Produktnamen, damit gleich lautende Preise unterscheidbar sind
        names = {r.product for r in sonnet}
        self.assertIn("Claude Sonnet 5.5 · Prompt cache write input tokens · global · Cache 1 h", names)
        self.assertEqual(len(names), len(sonnet))
        self.assertTrue(all("|" in r.key for r in recs))

    def test_classify_token_types_and_tiers(self):
        got = {(r.attributes.get("Usage Type"), r.price): cls(r) for r in bedrock_records()}
        c = got[("EUC1-MP:EUC1_input_tokens_global_standard-Units", 2.0)]
        self.assertEqual((c["modell"], c["hersteller"], c["art"], c["stufe"]), ("Claude Sonnet 5.5", "Anthropic",
                                                                                 "eingabe", "global"))
        c = got[("EUC1-MP:EUC1_input_tokens_standard-Units", 2.2)]
        self.assertEqual((c["art"], c["stufe"]), ("eingabe", "standard"))
        c = got[("EUC1-MP:EUC1_cache_read_tokens_standard-Units", 0.11)]
        self.assertEqual(c["art"], "cache_lesen")
        c = got[("EUC1-MP:EUC1_cache_write_tokens_1h_standard-Units", 4.4)]
        self.assertEqual(c["art"], "cache_schreiben")
        arts = {(c["modell"], c["art"], c["stufe"]) for c in got.values() if c}
        self.assertIn(("Mistral Large 3", "ausgabe", "batch"), arts)
        self.assertIn(("Nova 2.0 Lite", "cache_lesen", "priority+global"), arts)
        vendors = {c["hersteller"] for c in got.values() if c}
        self.assertEqual(vendors, {"Anthropic", "Amazon", "Mistral AI"})   # „Mistral“ vereinheitlicht
        # kein Modellpreis: Prompt-Optimierung (Token, aber ohne Modell) und Speicher (Model/month)
        apo = [r for r in bedrock_records() if "Optimization" in r.product]
        self.assertEqual(len(apo), 1)
        self.assertIsNone(cls(apo[0]))
        self.assertIsNone(cls(next(r for r in bedrock_records() if r.unit == "Model/month")))

    def test_default_services_include_bedrock(self):
        self.assertIn("AmazonBedrock", aws.SERVICE_CATEGORY)
        self.assertIn("AmazonBedrockFoundationModels", aws.SERVICE_CATEGORY)


class ClassifyOtherProvidersTests(unittest.TestCase):
    def test_ionos_ai_model_hub(self):
        recs = [r for r in ionos.parse((FIX / "ionos_pricelist.md").read_text(encoding="utf-8")) if "Token" in r.unit]
        self.assertEqual(len(recs), 4)
        got = {(c["modell"], c["art"]) for c in (cls(r, "ionos") for r in recs)}
        self.assertEqual(got, {("Qwen3.5-9B", "eingabe"), ("Qwen3.5-9B", "ausgabe"),
                               ("Mistral Small 24B Instruct", "eingabe"), ("Mistral Small 24B Instruct", "ausgabe")})

    def test_scaleway_token_type(self):
        c = ki_modelle.classify("scaleway", "Generative APIs", "llama-3.3-70b-instruct", "pro 1.000.000 Token",
                                U_TOKENS, {"token_type": "input_cached_token", "provider_name": "Meta"})
        self.assertEqual((c["art"], c["hersteller"], c["stufe"]), ("cache_lesen", "Meta", "standard"))

    def test_azure_and_google_style_names(self):
        # Annahme: so lauten Meter bzw. SKU-Beschreibungen laut Dokumentation (nicht live geprüft)
        c = ki_modelle.classify("azure", "Foundry Models", "gpt-5 Outp glbl Tokens", "1K", U_TOKENS,
                                {"meterName": "gpt-5 Outp glbl Tokens"})
        self.assertEqual((c["art"], c["stufe"], c["hersteller"]), ("ausgabe", "global", "OpenAI"))
        c = ki_modelle.classify("gcp", "Vertex AI", "Gemini 3 Pro Cached Input Text Tokens", "1M tokens",
                                U_TOKENS, {})
        self.assertEqual((c["art"], c["hersteller"]), ("cache_lesen", "Google"))
        self.assertIsNone(ki_modelle.classify("gcp", "Vertex AI", "GPU", "h", "Monat", {}))

    def test_other_modalities_are_separate(self):
        c = ki_modelle.classify("aws", "Bedrock", "Nova · Input Image Token Count", "1K tokens", U_TOKENS,
                                {"Model": "Nova 2.0 Omni", "Inference Type": "Input Image Token Count"})
        self.assertEqual(c["art"], "sonstige")

    def test_long_context(self):
        self.assertEqual(ki_modelle.stufe("cache_write_tokens_long_ctx_global_standard"), ("global", True))
        self.assertEqual(ki_modelle.stufe("Input tokens"), ("standard", False))


class GroupAndHistoryTests(unittest.TestCase):
    def setUp(self):
        self.t = TempDB().__enter__()

    def tearDown(self):
        self.t.__exit__()

    def _apply(self, recs, run_id):
        return sync.apply_result(self.t.db, "aws", fetch(recs), run_id, rates=USD, force=True)

    def test_rows_history_and_export(self):
        recs = bedrock_records()
        self._apply(recs, 1)
        res = ki_modelle.rows(self.t.db, {"stufe": "global", "q": "sonnet"})
        self.assertEqual(res["n"], 1)
        row = res["items"][0]
        self.assertEqual((row["modell"], row["hersteller"], row["region"]), ("Claude Sonnet 5.5", "Anthropic",
                                                                             "eu-central-1"))
        self.assertAlmostEqual(row["preise"]["eingabe"]["eur"], 2.0 / 1.25)
        self.assertAlmostEqual(row["preise"]["ausgabe"]["eur"], 10.0 / 1.25)
        self.assertAlmostEqual(row["preise"]["cache_lesen"]["eur"], 0.1 / 1.25)
        # zwei Cache-Schreibpreise (5 min, 1 h): der niedrigere gilt, der andere ist Variante
        self.assertAlmostEqual(row["preise"]["cache_schreiben"]["eur"], 2.5 / 1.25)
        self.assertEqual(len(row["varianten"]["cache_schreiben"]), 1)
        # 1K-Token-Preise werden auf 1 Mio. hochgerechnet
        mistral = ki_modelle.rows(self.t.db, {"q": "mistral"})["items"][0]
        self.assertAlmostEqual(mistral["preise"]["eingabe"]["eur"], 0.0006 * 1000 / 1.25)
        # Stufe „alle“ zeigt Standard, Global, Batch, Flex, Priorität getrennt
        tiers = {r["stufe"] for r in ki_modelle.rows(self.t.db, {"stufe": "alle", "q": "nova"})["items"]}
        self.assertTrue({"standard", "global", "batch", "flex", "priority"} <= tiers)

        # Preisänderung -> Archiv -> Verlauf
        changed = bedrock_records()
        for r in changed:
            if r.attributes.get("Usage Type") == "EUC1-MP:EUC1_input_tokens_global_standard-Units":
                r.price = 1.5
        stats = self._apply(changed, 2)
        self.assertEqual(stats["n_changed"], 1)
        row = ki_modelle.rows(self.t.db, {"stufe": "global", "q": "sonnet"})["items"][0]
        self.assertAlmostEqual(row["preise"]["eingabe"]["eur"], 1.5 / 1.25)
        self.assertEqual(row["n_changes"], 1)
        ch = ki_modelle.recent_changes(self.t.db)
        self.assertEqual((ch[0]["modell"], ch[0]["art"], ch[0]["price"], ch[0]["new_price"]),
                         ("Claude Sonnet 5.5", "eingabe", 2.0, 1.5))

        # Export im Langformat: eine Zeile je Tokenart, ohne Bild/Audio und ohne Nicht-Modellpreise
        rows = ki_modelle.export_rows(self.t.db, {})
        self.assertTrue(rows)
        self.assertEqual(set(rows[0]), set(ki_modelle.EXPORT_COLUMNS))
        self.assertTrue(all(r["token_type"] in ki_modelle.ARTEN for r in rows))
        status, data = api.handle(self.t.db, ["ki-modelle"], {"format": "lang", "stufe": "global"})
        self.assertEqual(status, 200)
        self.assertEqual(data["schema"], "cloud-preise.ki-modelle.v1")
        self.assertTrue(all(r["tier"] == "global" for r in data["items"]))
        json.dumps(data)   # JSON-fähig
        status, data = api.handle(self.t.db, ["ki-modelle"], {})
        self.assertEqual(status, 200)
        json.dumps(data)
        csv_text = ki_modelle.export_csv(self.t.db, {}).decode("utf-8-sig")
        head, first = csv_text.splitlines()[:2]
        self.assertEqual(head.split(";"), list(ki_modelle.EXPORT_COLUMNS))
        self.assertNotIn("e-", first)          # keine Exponentenschreibweise

    def test_preview_does_not_change_stock(self):
        """Abrufe landen zuerst in der Vorschau: ohne Freigabe keine Token-Preise im Bestand."""
        sync.stage(self.t.db, "aws", 1, fetch(bedrock_records()))
        self.assertEqual(ki_modelle.rows(self.t.db, {"stufe": "alle"})["n"], 0)
        sync.apply_staged(self.t.db, "aws", 1, USD)
        self.assertGreater(ki_modelle.rows(self.t.db, {"stufe": "alle"})["n"], 0)


class KiFormatWatchTests(unittest.TestCase):
    def test_profile_counts_token_types(self):
        prof = watch.profile("aws", fetch(bedrock_records()))
        self.assertGreaterEqual(prof["ki"]["n"], 40)
        self.assertEqual(set(prof["ki"]["arten"]), {"eingabe", "ausgabe", "cache_lesen", "cache_schreiben"})
        self.assertEqual(watch.compare("aws", prof, prof), [])

    def test_vanished_token_type_and_renamed_labels(self):
        old = watch.profile("aws", fetch(bedrock_records()))
        recs = bedrock_records()
        for r in recs:   # Anbieter benennt „Output“ um -> Ausgabe-Preise nicht mehr erkennbar
            if r.attributes.get("Inference Type", "").lower().startswith("output"):
                r.attributes["Inference Type"] = "Gen units"
                r.product = r.product.replace("Output tokens", "Gen units").replace("output tokens", "Gen units")
                r.attributes["Usage Type"] = r.attributes.get("Usage Type", "").replace("output", "gen")
        alerts = watch.compare("aws", old, watch.profile("aws", fetch(recs)))
        self.assertTrue(any("Tokenart „ausgabe“" in a for a in alerts), alerts)
        self.assertTrue(any("keiner Tokenart" in a for a in alerts), alerts)

    def test_required_model_field(self):
        recs = bedrock_records()
        for r in recs:
            r.attributes.pop("Model", None)
        alerts = watch.compare("aws", None, watch.profile("aws", fetch(recs)))
        self.assertTrue(any("Pflichtfeld „Model“" in a for a in alerts), alerts)


class KiPageTests(unittest.TestCase):
    """Die Seite in den Zuständen leer, gefiltert leer, gefüllt und Extremfall."""

    def setUp(self):
        self.t = TempDB().__enter__()

    def tearDown(self):
        self.t.__exit__()

    def test_states(self):
        empty = page_ki_models(self.t.db, {}).decode()
        self.assertIn("Noch keine Token-Preise vorhanden", empty)
        sync.apply_result(self.t.db, "aws", fetch(bedrock_records()), 1, rates=USD, force=True)
        filled = page_ki_models(self.t.db, {}).decode()
        self.assertIn("Claude Sonnet 5.5", filled)
        self.assertIn("verlauf?provider=aws", filled)
        none = page_ki_models(self.t.db, {"q": "gibt-es-nicht"}).decode()
        self.assertIn("Keine Modelle passen zu diesen Filtern", none)
        self.assertIn('value="gibt-es-nicht"', none)        # Eingabe bleibt erhalten

    def test_extreme(self):
        long = "Modell-" + "x" * 300 + " <script>"
        recs = [PriceRecord(key=f"k{i}", category="KI", service="Generative APIs", product=f"{long} {i} input",
                            region="fr-par", unit="1M tokens", price=0.0 if i == 0 else 1e-9 * i, currency="EUR",
                            scope="s", attributes={"token_type": "input_token"}) for i in range(150)]
        sync.apply_result(self.t.db, "scaleway", fetch(recs), 1, rates=USD, force=True)
        page = page_ki_models(self.t.db, {"sort": "modell"}).decode()
        self.assertNotIn(" <script> ", page)                 # maskiert
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("Seite 1 von 2", page)                 # 150 Zeilen -> Blättern
        self.assertNotIn("1e-", page)


if __name__ == "__main__":
    unittest.main()
