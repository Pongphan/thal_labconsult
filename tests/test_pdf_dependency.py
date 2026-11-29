import builtins
from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
from textwrap import dedent
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]
PRINT_LABEL = "ดาวน์โหลดรายงานสำหรับพิมพ์ (HTML)"
_import_module = builtins.__import__


def without_reportlab(name, *args, **kwargs):
    if name.split(".", 1)[0] == "reportlab":
        raise ModuleNotFoundError("No module named 'reportlab'", name="reportlab")
    return _import_module(name, *args, **kwargs)


class ReportDependencyTests(unittest.TestCase):
    def download(self):
        from thalab.pdf_report import report_download_options

        return report_download_options(
            "ผล <ตรวจ>", "ตัวอย่าง A&B", [("ข้อมูล <ผล>", ["HbE & β", "<i>ตัวอย่าง</i>"])],
            "specimen.v2.pdf", "ดาวน์โหลด PDF",
        )

    @unittest.skipUnless(find_spec("reportlab"), "ReportLab is required for the native PDF test")
    def test_pdf_is_a_pdf_when_renderer_is_installed(self):
        download = self.download()
        self.assertEqual(download["mime"], "application/pdf")
        self.assertEqual(download["file_name"], "specimen.v2.pdf")
        self.assertEqual(download["label"], "ดาวน์โหลด PDF")
        self.assertTrue(download["data"].startswith(b"%PDF-"))
        self.assertTrue(download["data"].rstrip().endswith(b"%%EOF"))
        self.assertIn(b"+Sarabun-Regular", download["data"])
        self.assertIn(b"+Sarabun-Bold", download["data"])
        self.assertIn(b"/BaseFont /Symbol", download["data"])

    def test_bundled_wheel_supplies_renderer_in_a_fresh_cloud_process(self):
        script = dedent("""
            from importlib.machinery import PathFinder
            from importlib.util import find_spec
            from pathlib import Path
            import sys
            from unittest.mock import patch

            wheel = next(Path("vendor").resolve().glob("reportlab-*.whl"))
            original_find = PathFinder.find_spec

            def search_without_installed_reportlab(name, path=None, target=None):
                if name == "reportlab":
                    path = [entry for entry in sys.path if entry == str(wheel)]
                return original_find(name, path, target)

            with patch.object(PathFinder, "find_spec", staticmethod(search_without_installed_reportlab)):
                assert find_spec("reportlab") is None
                from thalab.pdf_report import report_download_options
                result = report_download_options("รายงาน", "ThalLink", [("ผลตรวจ", ["HbE"])],
                                                 "case.pdf", "ดาวน์โหลด PDF")
                assert result["mime"] == "application/pdf"
                assert result["data"].startswith(b"%PDF-") and result["data"].rstrip().endswith(b"%%EOF")
                import reportlab
                assert wheel in Path(reportlab.__file__).parents, reportlab.__file__
        """)
        process = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True,
                                 text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(process.returncode, 0, process.stderr)

    @patch("builtins.__import__", new=without_reportlab)
    def test_printable_html_retains_and_escapes_all_report_fields(self):
        download = self.download()
        self.assertEqual(download["mime"], "text/html")
        self.assertEqual(download["file_name"], "specimen.v2.html")
        self.assertEqual(download["label"], PRINT_LABEL)
        html = download["data"].decode("utf-8")
        for content in ("ผล &lt;ตรวจ&gt;", "ตัวอย่าง A&amp;B", "ข้อมูล &lt;ผล&gt;",
                        "HbE &amp; β", "&lt;i&gt;ตัวอย่าง&lt;/i&gt;"):
            self.assertIn(content, html)

    @patch("builtins.__import__", new=without_reportlab)
    def test_screening_and_pcr_exports_work_without_renderer(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.switch_page("pages/1_Laboratory_Screening_Test.py").run()
        self.assertFalse(app.exception)
        app.button(key="screen_load_example").click().run()
        app.button(key="screen_analyze").click().run()
        self.assertFalse(app.exception)
        labels = {button.label for button in app.get("download_button")}
        self.assertTrue({PRINT_LABEL, "รายงาน Markdown", "ข้อมูล JSON"}.issubset(labels))

        app.switch_page("pages/2_PCR_Allele_Matching.py").run()
        self.assertFalse(app.exception)
        app.radio(key="standalone_assessment_choice").set_value("Individual").run()
        app.button(key="standalone_start").click().run()
        app.selectbox(key="standalone_a1_A_beta").set_value("βA")
        app.selectbox(key="standalone_a2_A_beta").set_value("βE").run()
        app.button(key="standalone_next_3").click().run()
        app.checkbox[0].check().run()
        app.button(key="standalone_next_4").click().run()
        self.assertFalse(app.exception)
        labels = {button.label for button in app.get("download_button")}
        self.assertTrue({PRINT_LABEL, "ส่งออก JSON"}.issubset(labels))
