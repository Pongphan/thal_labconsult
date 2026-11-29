from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest

from thalab.pcr_workflow import CAP_CONFIRMED, PROBABILITY_FIELD, compatible_genotypes, inheritance, parse_csv, review_rows


ROOT = Path(__file__).resolve().parents[1]
PCR_PAGE = "pages/2_PCR_Allele_Matching.py"


class PcrImportTests(unittest.TestCase):
    profiles = {"A": {"sample_id": "001", "methods": {"beta": "ARMS-PCR"}}}

    def test_duplicate_result_rejected_in_both_orders(self):
        for calls in ("Detected,Not detected", "Not detected,Detected"):
            with self.subTest(calls=calls), self.assertRaisesRegex(ValueError, "หัวคอลัมน์ซ้ำ.*result"):
                parse_csv(f"sample_id,target_code,result, Result \n001,HBE,{calls}\n".encode(), self.profiles)

    def test_record_width_is_checked_including_first_record(self):
        for row in ("001,HBE,Detected,", "001,HBE"):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "แถว 2"):
                parse_csv(f"sample_id,target_code,result\n{row}\n".encode(), self.profiles)

    def test_legitimate_quoted_values_bom_and_ids_survive_import(self):
        content = 'sample_id,target_code,result,lane\r\n001,HBE,Detected,"Tube 1, lane 2"\r\n'
        row, = parse_csv(content.encode("utf-8-sig"), self.profiles)
        self.assertEqual((row["sample_id"], row["lane"]), ("001", "Tube 1, lane 2"))

    def test_supplied_example_is_supported(self):
        profiles = {person: {"sample_id": f"PARENT-{person}", "methods": dict.fromkeys(("alpha", "beta"), "Combined panel")}
                    for person in ("A", "B")}
        rows = parse_csv((ROOT / "data/example_pcr_panel.csv").read_bytes(), profiles)
        self.assertEqual(len(rows), 8)

    def test_band_review_uses_only_method_specific_laboratory_range(self):
        base = dict(sample_id="001", gene="beta", method="RFLP", target_code="HBE", observed_bp=450, result="Detected")
        unchecked, = review_rows([base])
        self.assertEqual(unchecked["band_comparison"], "No laboratory comparison")
        self.assertFalse(unchecked["needs_review"])
        reference = dict(method="RFLP", sop_id="RFLP-07 rev 2", min_bp=373, max_bp=423)
        for observed_bp, call, expected_review in [(423, "Detected", False), (423.04, "Detected", True),
                                                   (423, "Not detected", True), (423.04, "Not detected", False)]:
            with self.subTest(observed_bp=observed_bp, call=call):
                row, = review_rows([dict(base, band_reference=reference, observed_bp=observed_bp, result=call)])
                self.assertEqual(row["needs_review"], expected_review)
        adjudicated, = review_rows([dict(base, band_reference=reference, adjudication_reason="Report LAB-7 confirmed")])
        self.assertTrue(adjudicated["band_discrepancy"])
        self.assertFalse(adjudicated["needs_review"])
        self.assertEqual(adjudicated["observed_bp"], 450)
        inconclusive, = review_rows([dict(base, result="Inconclusive", band_reference=reference, adjudication_reason="Report LAB-7")])
        self.assertTrue(inconclusive["needs_review"])
        with self.assertRaises(ValueError):
            review_rows([dict(base, band_reference=dict(reference, method="ARMS-PCR"))])

    def test_cap_requires_documented_lab_interpretation(self):
        base = dict(target_code="CAP40_43", result="Detected")
        for interpretation in ({}, {"decision": CAP_CONFIRMED, "basis": " "},
                               {"decision": "Unresolved / excluded from inheritance", "basis": "Reviewed as VUS"}):
            row, = review_rows([dict(base, lab_interpretation=interpretation)])
            self.assertTrue(row["needs_review"])
            self.assertEqual(compatible_genotypes("beta", [row]), [])
        row, = review_rows([dict(base, lab_interpretation={"decision": CAP_CONFIRMED, "basis": "Lab report 27, reviewed"})])
        self.assertFalse(row["needs_review"])
        self.assertIn("βA/β+ β-thal trait", compatible_genotypes("beta", [row]))
        self.assertEqual(row["curation"]["clinvar_record"], "VCV000495971.8")

    def test_compound_beta_confirmation_and_genotype_probabilities(self):
        rows = [dict(target_code=code, result="Detected") for code in ("CD17", "IVS1_5")]
        self.assertEqual(compatible_genotypes("beta", rows), ["β0/β+ compound heterozygous"])
        outcomes = inheritance("beta", "βA/β0 β-thal trait", "βA/βE HbE trait")
        self.assertTrue(all(set(outcome) == {"offspring_genotype", PROBABILITY_FIELD} for outcome in outcomes))
        self.assertEqual(sum(outcome[PROBABILITY_FIELD] for outcome in outcomes), 100)
        self.assertIn({"offspring_genotype": "β0/βE", PROBABILITY_FIELD: 25}, outcomes)

    def test_negative_only_requires_an_independent_report_and_excludes_detected_target(self):
        rows = [dict(target_code="HBE", result="Not detected")]
        self.assertEqual(compatible_genotypes("beta", rows), [])
        options = compatible_genotypes("beta", rows, independent_report=True)
        self.assertIn("βA/βA normal", options)
        self.assertFalse(any("βE" in label for label in options))
        for call in ("Not tested", "Invalid", "Pending confirmation", "Indeterminate"):
            self.assertEqual(compatible_genotypes("beta", [dict(rows[0], result=call)], independent_report=True), [])

    def test_mixed_runs_cannot_share_controls(self):
        with self.assertRaisesRegex(ValueError, "run_id"):
            parse_csv(b"sample_id,target_code,result,run_id\n001,HBE,Detected,R1\n001,CD17,Not detected,R2\n",
                      self.profiles)


class PcrNavigationTests(unittest.TestCase):
    def widget(self, widgets, prefix):
        return next(widget for widget in widgets if widget.key and widget.key.startswith(prefix))

    def lab(self, people, method="RFLP"):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.switch_page(PCR_PAGE).run()
        self.assertFalse(any(widget.label == "Stand-alone Mode" for widget in app.toggle))
        app.button(key="pcr_switch_workflow").click().run()
        mode = "Couple" if len(people) == 2 else "Individual"
        app.radio(key="lab_assessment_choice").set_value(mode).run()
        app.button(key="lab_next_1").click().run()
        for person in people:
            app.text_input(key=f"lab_sample_{person}").set_value(f"CASE-{person}")
            app.checkbox(key=f"lab_test_{person}_beta").check().run()
            app.selectbox(key=f"lab_method_{person}_beta").set_value(method).run()
        app.button(key="lab_next_2").click().run()
        self.assertFalse(app.exception)
        return app

    def controls(self, app, person, result="Passed"):
        self.widget(app.selectbox, f"lab_positive_control_{person}_beta_").set_value(result)
        self.widget(app.selectbox, f"lab_negative_control_{person}_beta_").set_value("Passed").run()
        app.button(key=f"lab_save_controls_{person}_beta").click().run()

    def import_csv(self, app, person, text):
        self.widget(app.radio, f"lab_entry_{person}_beta_").set_value("csv_import").run()
        self.widget(app.file_uploader, f"lab_csv_{person}_beta_").set_value(("panel.csv", text.encode(), "text/csv")).run()
        app.button(key=f"lab_import_{person}_beta").click().run()
        self.assertFalse(app.exception)

    def advance(self, app, first, last):
        for step in range(first, last):
            self.assertFalse(app.button(key=f"lab_next_{step}").disabled, (step, list(app.error)))
            app.button(key=f"lab_next_{step}").click().run()
            self.assertFalse(app.exception, step)

    def test_couple_report_requires_explicit_evidence_compatible_genotypes(self):
        app = self.lab(["A", "B"])
        for person, call in (("A", "Detected"), ("B", "Not detected")):
            self.widget(app.selectbox, f"lab_result_{person}_beta_HBE_").set_value(call).run()
            app.button(key=f"lab_save_results_{person}_beta").click().run()
            self.controls(app, person)
        self.advance(app, 3, 6)
        for person, label in (("A", "βA/βE HbE trait"), ("B", "βA/βA normal")):
            self.widget(app.selectbox, f"lab_gt_status_{person}_beta_").set_value("Resolved").run()
            choice = self.widget(app.selectbox, f"lab_gt_label_{person}_beta_")
            self.assertIsNone(choice.value)
            if person == "A":
                self.assertNotIn("βA/βA normal", choice.options)
            else:
                self.assertNotIn("βA/βE HbE trait", choice.options)
            self.assertTrue(self.widget(app.checkbox, f"lab_gt_confirm_{person}_beta_").disabled)
            choice.set_value(label)
            self.widget(app.text_input, f"lab_gt_evidence_{person}_beta_").set_value(f"Confirmed source report {person}").run()
            self.widget(app.checkbox, f"lab_gt_confirm_{person}_beta_").check().run()
        self.advance(app, 6, 9)
        report = app.session_state["pcr_laboratory_data"]["lab_report_payload"]
        self.assertEqual(report["pcr_results"]["A"]["beta"][0]["result"], "Detected")
        self.assertEqual({row["genotype"]: row["probability"] for row in report["inheritance"]["beta"]["outcomes"]},
                         {"βA/βE": 50.0, "βA/βA": 50.0})
        self.assertTrue(report["genotypes"]["A"]["beta"]["confirmation_digest"])
        self.assertEqual({widget.key for widget in app.get("download_button")}, {"lab_json_export", "lab_pdf_export"})

    def test_replacing_csv_run_resets_controls_and_failed_run_can_only_be_unresolved(self):
        app = self.lab(["A"])
        header = "sample_id,target_code,result,run_id\n"
        self.import_csv(app, "A", header + "CASE-A,HBE,Not detected,R1\n")
        self.controls(app, "A")
        self.assertFalse(app.button(key="lab_next_3").disabled)
        self.import_csv(app, "A", header + "CASE-A,HBE,Detected,R2\n")
        self.assertTrue(app.button(key="lab_next_3").disabled)
        self.assertNotIn("beta", app.session_state["pcr_laboratory_data"]["lab_controls"]["A"])
        self.assertEqual(self.widget(app.selectbox, "lab_positive_control_A_beta_").value, "Pending")
        self.controls(app, "A", "Failed")
        self.advance(app, 3, 6)
        self.assertNotIn("Resolved", self.widget(app.selectbox, "lab_gt_status_A_beta_").options)

    def test_variant_and_band_review_survive_to_report(self):
        app = self.lab(["A"], "ARMS-PCR")
        self.widget(app.radio, "lab_entry_A_beta_").set_value("csv_import").run()
        self.widget(app.text_input, "lab_sop_A_beta_").set_value("LOCAL-02").run()
        self.widget(app.number_input, "lab_sop_min_A_beta_").set_value(375.0)
        self.widget(app.number_input, "lab_sop_max_A_beta_").set_value(425.0).run()
        self.import_csv(app, "A", "sample_id,target_code,result,run_id,observed_bp\nCASE-A,CAP40_43,Detected,R3,450\n")
        self.controls(app, "A")
        self.advance(app, 3, 6)
        self.assertNotIn("Resolved", self.widget(app.selectbox, "lab_gt_status_A_beta_").options)
        app.button(key="lab_back_6").click().run()
        app.button(key="lab_back_5").click().run()
        self.widget(app.selectbox, "lab_cap_decision_").set_value(CAP_CONFIRMED)
        self.widget(app.text_input, "lab_cap_basis_").set_value("Independent variant report 003").run()
        self.advance(app, 4, 6)
        self.assertNotIn("Resolved", self.widget(app.selectbox, "lab_gt_status_A_beta_").options)
        app.button(key="lab_back_6").click().run()
        app.button(key="lab_back_5").click().run()
        self.widget(app.text_input, "lab_band_reason_").set_value("Repeat confirmed; report 002").run()
        self.advance(app, 4, 6)
        self.widget(app.selectbox, "lab_gt_status_A_beta_").set_value("Resolved").run()
        choice = self.widget(app.selectbox, "lab_gt_label_A_beta_")
        self.assertTrue(all("β+" in label for label in choice.options))
        choice.set_value("βA/β+ β-thal trait")
        self.widget(app.text_input, "lab_gt_evidence_A_beta_").set_value("Final genotype report 004").run()
        self.widget(app.checkbox, "lab_gt_confirm_A_beta_").check().run()
        self.advance(app, 6, 9)
        case = app.session_state["pcr_laboratory_data"]["lab_report_payload"]
        row, = case["pcr_results"]["A"]["beta"]
        self.assertEqual(row["lab_interpretation"]["decision"], CAP_CONFIRMED)
        self.assertEqual(row["observed_bp"], 450.0)
        self.assertEqual(row["adjudication_reason"], "Repeat confirmed; report 002")
        self.assertEqual(case["controls"]["A"]["beta"]["run_id"], "R3")

    def test_repeat_upload_without_run_id_needs_new_qc_but_back_navigation_does_not(self):
        app = self.lab(["A"])
        data = "sample_id,target_code,result\nCASE-A,HBE,Detected\n"
        self.import_csv(app, "A", data)
        self.controls(app, "A")
        self.advance(app, 3, 4)
        app.button(key="lab_back_4").click().run()
        app.run()
        self.assertFalse(app.button(key="lab_next_3").disabled)
        self.assertEqual(self.widget(app.selectbox, "lab_positive_control_A_beta_").value, "Passed")
        self.import_csv(app, "A", data)
        self.assertTrue(app.button(key="lab_next_3").disabled)
        self.assertEqual(self.widget(app.selectbox, "lab_positive_control_A_beta_").value, "Pending")


if __name__ == "__main__":
    unittest.main()
