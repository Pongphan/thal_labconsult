from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest


class StandaloneNavigationTests(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20).run()
        self.app.switch_page("pages/2_PCR_Allele_Matching.py").run()
        self.app.radio(key="standalone_assessment_choice").set_value("Individual").run()
        self.app.button(key="standalone_start").click().run()

    def test_alleles_survive_back_and_edits_require_new_review(self):
        app = self.app
        app.selectbox(key="standalone_a1_A_alpha").set_value("--SEA")
        app.selectbox(key="standalone_a1_A_beta").set_value("βA")
        app.selectbox(key="standalone_a2_A_beta").set_value("βE").run()
        app.button(key="standalone_next_3").click().run()
        app.checkbox[0].check().run()
        app.button(key="standalone_back_4").click().run()
        self.assertEqual(app.selectbox(key="standalone_a1_A_alpha").value, "--SEA")
        self.assertIsNone(app.selectbox(key="standalone_a2_A_alpha").value)
        self.assertEqual(app.selectbox(key="standalone_a2_A_beta").value, "βE")

        app.selectbox(key="standalone_a2_A_beta").set_value("β0").run()
        app.button(key="standalone_next_3").click().run()
        self.assertFalse(app.checkbox[0].value)
        self.assertTrue(app.button(key="standalone_next_4").disabled)
        app.checkbox[0].check().run()
        app.button(key="standalone_next_4").click().run()
        report = app.session_state["pcr_assessment_data"]["standalone_report"]
        self.assertEqual(report["genotypes"]["A"]["beta"]["raw"], "βA/β0")
        self.assertEqual(report["genotypes"]["A"]["alpha"]["status"], "Unresolved")
        self.assertFalse(app.exception)

    def test_direct_entry_retains_method_and_text(self):
        app = self.app
        app.radio(key="standalone_method_A_beta").set_value("Genotype").run()
        app.text_input(key="standalone_direct_A_beta").set_value("βA/βE").run()
        app.button(key="standalone_next_3").click().run()
        app.button(key="standalone_back_4").click().run()
        self.assertEqual(app.radio(key="standalone_method_A_beta").value, "Genotype")
        self.assertEqual(app.text_input(key="standalone_direct_A_beta").value, "βA/βE")
        self.assertFalse(app.exception)
