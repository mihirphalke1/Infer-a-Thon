import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from landmark.library import Library


class ImportedCaseTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.library = Library(directory.name)
        self.payload = {"title":"Account page", "report":"The page title is skipped.",
                        "filename":"account.html", "html":"<main><h2>Account</h2></main>"}

    def test_deduplicated_import_preserves_bytes(self):
        item = self.library.add(self.payload)
        self.assertEqual(item, self.library.add(self.payload))
        self.assertEqual([item], self.library.list())
        self.assertEqual(self.payload["html"], item["html"])

    def test_bundled_reproductions_are_portable(self):
        root = Path(__file__).resolve().parents[1] / "cases"
        for case in json.loads((root / "catalog.json").read_text()):
            source = (root / (case["id"] + ".html")).read_text()
            self.assertEqual(source, self.library.add({**self.payload, "html": source})["html"])

    def test_rejects_external_content_active_markup_and_bad_inputs(self):
        for overrides in [{"html":"<script>example()</script>"},{"html":'<a href="https://example.org">Link</a>'},
                          {"html":"<p onclick=x>Test</p>"},{"html":"<style>@import 'x';</style>"},
                          {"html":'<svg><path fill="url(https://example.org)"/></svg>'},
                          {"filename":"../account.html"},{"html":"a"*50000},{"report":""},{"report":"界"*1400}]:
            with self.subTest(overrides=str(overrides)[:40]), self.assertRaises(ValueError):
                self.library.add({**self.payload, **overrides})
        self.assertEqual([], self.library.list())
