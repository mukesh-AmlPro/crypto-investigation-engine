"""The production smoke check looks for fixed markers in public pages. These tests fail in CI as soon as a page
served from the repository no longer contains its marker, instead of the scheduled production check failing later."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import production_smoke  # noqa: E402
import progress_sources  # noqa: E402

SERVED_FROM_REPO = {"/": "frontend/home.html", "/legal": "frontend/legal.html"}


class ProductionSmokeMarkers(unittest.TestCase):
    def test_markers_exist_in_repository_pages(self):
        for path, file in SERVED_FROM_REPO.items():
            html = (ROOT / file).read_text(encoding="utf-8")
            self.assertIn(production_smoke.PAGES[path], html, f"{path} ({file}) lost its smoke-check marker")

    def test_progress_dashboard_uses_the_same_home_marker(self):
        self.assertEqual(progress_sources.HOME_MARKER.decode(), production_smoke.HOME_MARKER)
        self.assertIn(production_smoke.HOME_MARKER, (ROOT / "frontend/home.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
