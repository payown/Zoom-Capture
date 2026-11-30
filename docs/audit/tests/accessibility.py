"""Render the eight dashboard pages with fabricated data, without importing the app."""

from pathlib import Path
from types import SimpleNamespace
import unittest

from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader


ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True)


def render(page):
    data = dict(
        url_for=lambda _, filename: "/static/" + filename,
        request=SimpleNamespace(path={"/": "/", "manual_run": "/manual-run"}.get(page, "/" + page)),
        csrf_token="synthetic",
        status=dict(scheduler_active=True, next_run_time="2026-01-15T04:00:00+00:00", last_run=None),
        archive_stats=dict(total_files=2, total_size_human="2 KB", date_folders=1),
        enabled_count=1, total_count=2, today="2026-01-15", yesterday="2026-01-14",
        accounts=[dict(id=str(i), custom_name="Fixture " + str(i), account_id="fixture",
                       client_id="fixture", enabled=i == 1, last_successful_run=None) for i in (1, 2)],
        settings=dict(base_archive_path="example", log_path="example", run_time="04:00"),
    )
    return BeautifulSoup(TEMPLATES.get_template(page + ".html").render(**data), "html.parser")


class TemplateChecks(unittest.TestCase):
    def test_source_color_pairs(self):
        def luminance(rgb):
            values = [int(rgb[i:i + 2], 16) / 255 for i in (0, 2, 4)]
            linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in values]
            return sum(a * b for a, b in zip(linear, (.2126, .7152, .0722)))

        def contrast(a, b):
            high, low = sorted((luminance(a), luminance(b)), reverse=True)
            return (high + .05) / (low + .05)

        self.assertTrue(render("accounts").select_one("button.btn-outline-info"))
        self.assertLess(contrast("0dcaf0", "ffffff"), 3)
        for fg, bg in [("0dcaf0", "ffffff"), ("808080", "1e1e1e"), ("6c757d", "ffffff")]:
            print(f"#{fg} on #{bg}: {contrast(fg, bg):.2f} to 1")

    def test_titles_language_and_inputs(self):
        pages = ["login", "setup", "dashboard", "accounts", "settings", "logs", "manual_run", "stats"]
        titles = set()
        for name in pages:
            with self.subTest(name=name):
                page = render(name)
                self.assertEqual(page.html.get("lang"), "en")
                titles.add(page.title.get_text(strip=True))
                for control in page.select("input:not([type=hidden]), select"):
                    self.assertTrue(control.get("aria-label") or page.find("label", attrs={"for": control.get("id")}))
        self.assertEqual(len(titles), len(pages))

    def test_async_feedback_regions(self):
        regions = {"login": ["errorAlert"], "setup": ["errorAlert"], "settings": ["pathTestResult"],
                   "manual_run": ["progressAccount", "progressOperation", "resultsHeader", "resultsContent"],
                   "dashboard": ["currentOperationText"]}
        for name, ids in regions.items():
            page = render(name)
            for region in ids:
                with self.subTest(region=region):
                    element = page.find(id=region)
                    self.assertIsNotNone(element)
                    self.assertFalse(any(node.get("role") in ("status", "alert", "log") or node.has_attr("aria-live")
                                         for node in [element, *element.parents]))
        self.assertEqual(render("logs").find(id="logContent")["role"], "log")

    def test_visible_label_override(self):
        for page, control in [("manual_run", "targetDate"), ("manual_run", "selectAll")]:
            dom = render(page)
            visible = dom.find("label", attrs={"for": control}).get_text(strip=True).lower()
            self.assertNotIn(visible, dom.find(id=control)["aria-label"].lower())
        chart_buttons = render("stats").select("button[onclick^=toggleChartTable]")
        self.assertEqual(len(chart_buttons), 2)
        for button in chart_buttons:
            self.assertNotIn(button.get_text(strip=True).lower(), button["aria-label"].lower())
            self.assertFalse(button.has_attr("aria-expanded") or button.has_attr("aria-pressed"))

    def test_credential_feedback_association(self):
        form = render("accounts").find(id="accountForm")
        self.assertTrue(form.has_attr("novalidate"))
        self.assertEqual(len(form.select("input[required]")), 4)
        for control in form.select("input[required]"):
            self.assertFalse(control.get("aria-describedby") or control.get("aria-errormessage"))
            self.assertIsNotNone(control.find_next_sibling(class_="invalid-feedback"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
