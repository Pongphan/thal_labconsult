import json
import unittest
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from thalab.core import FRACTION_REVIEW, analyze_dataframe, analyze_screening, analyze_screening_csv, example_screening_dataframe
from thalab.ml import ML_FEATURE_COLUMNS, PHENOTYPE_PROTOTYPES, ml_feature_matrix, similarity_from_features
from thalab.reporting import report_sections, screening_report_json, screening_report_markdown
from thalab.viz import batch_mcv_hba2_scatter, batch_risk_distribution, population_sankey


class ScreeningRegressionTests(unittest.TestCase):
    def test_case_and_threshold_edits_invalidate_single_case_exports(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20).run()
        app.switch_page("pages/1_Laboratory_Screening_Test.py").run()
        app.button(key="screen_load_example").click().run()
        app.button(key="screen_analyze").click().run()
        app.text_input(key="screen_partner_id_1").set_value("OLD-PARTNER")
        app.selectbox(key="screen_partner_dcip_1").set_value("Positive").run()
        self.assertEqual(app.session_state["screen_partner"]["dcip"], "Positive")

        app.slider(key="single_thr_a2").set_value(4.0).run()
        report_labels = {"ดาวน์โหลดรายงาน PDF", "รายงาน Markdown", "ข้อมูล JSON"}
        self.assertFalse(report_labels.intersection(button.label for button in app.get("download_button")))
        self.assertNotIn("screen_result", app.session_state)
        app.button(key="screen_analyze").click().run()
        self.assertEqual(app.session_state["screen_partner"]["sample_id"], "OLD-PARTNER")

        app.text_input(key="screen_id_1").set_value("NEW-SAMPLE")
        app.number_input(key="screen_hb_g_dl_1").set_value(6.0).run()
        self.assertNotIn("screen_result", app.session_state)
        self.assertFalse(report_labels.intersection(button.label for button in app.get("download_button")))
        self.assertTrue(any("Critical review" in item.value for item in app.error))
        app.button(key="screen_analyze").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["screen_result"].sample_id, "NEW-SAMPLE")
        self.assertEqual(app.session_state["screen_result"].consult_risk, "Critical review")
        self.assertEqual(app.text_input(key="screen_partner_id_1").value, "")
        self.assertEqual(app.selectbox(key="screen_partner_dcip_1").value, "No result")
        self.assertTrue(report_labels.issubset(button.label for button in app.get("download_button")))

    def test_critical_partial_case_matches_csv_on_the_single_case_page(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20).run()
        app.switch_page("pages/1_Laboratory_Screening_Test.py").run()
        app.text_input(key="screen_id_0").set_value("PARTIAL")
        app.number_input(key="screen_hb_g_dl_0").set_value(6.0).run()
        self.assertTrue(any("Critical review" in item.value for item in app.error))
        app.button(key="screen_analyze").click().run()
        self.assertFalse(app.exception)
        single = app.session_state["screen_result"].to_flat_dict()
        batch, _ = analyze_screening_csv(b"sample_id,hb\nPARTIAL,6\n")
        for field in ("ranking_available", "review_action", "consult_risk", "severe_anemia_flag"):
            self.assertEqual(single[field], batch.iloc[0][field])
        self.assertFalse(single["ranking_available"])

    def test_conflicting_hb_fractions_defer_scoring_and_preserve_other_findings(self):
        case = dict(sample_id="QUALITY", age=32, sex="Male", hb_g_dl=14, rbc_10e12_l=4.8,
                    mcv_fl=88, mch_pg=29, hba_percent=99, hba2_percent=8, hbf_percent=0, hb_method="CE")
        for hb, risk in ((14, FRACTION_REVIEW), (6, "Critical review")):
            with self.subTest(hb=hb):
                result = analyze_screening(dict(case, hb_g_dl=hb))
                exported = json.loads(screening_report_json(result))
                self.assertEqual(exported["typing_fraction_total"], 107)
                self.assertEqual(exported["hba2_percent"], 8)
                self.assertEqual(exported["consult_risk"], risk)
                self.assertFalse(exported["ranking_available"])
                self.assertIsNone(exported["consult_score"])
                self.assertIsNone(exported["beta_trait_score"])
                self.assertNotIn("HBB mutation panel", exported["recommendations"])
                self.assertIn("107", screening_report_markdown(result))
                batch = analyze_dataframe(pd.DataFrame([dict(case, hb_g_dl=hb)]))
                self.assertEqual(similarity_from_features(batch).iloc[0]["ml_prototype_pattern"], FRACTION_REVIEW)
                chart = batch_risk_distribution(batch).data[0]
                self.assertEqual(dict(zip(chart.x, chart.y))[risk], 1)
        self.assertTrue(analyze_screening(dict(case, hba_percent=94)).normalized["ranking_available"])
        invalid_ee = analyze_screening(dict(case, hba_percent=0, hbe_percent=98, hb_method="CZE",
                                            ee_sop_eligible=True, transfusion_recent=False))
        self.assertTrue(pd.isna(invalid_ee.derived["ee_score"]))

    def test_fraction_quality_status_is_consistent_in_single_case_workflow(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20).run()
        app.switch_page("pages/1_Laboratory_Screening_Test.py").run()
        app.button(key="screen_load_example").click().run()
        app.number_input(key="screen_CZE_hba_percent_1").set_value(99)
        app.number_input(key="screen_CZE_hba2_percent_1").set_value(8)
        app.number_input(key="screen_CZE_hbf_percent_1").set_value(0)
        app.button(key="screen_analyze").click().run()
        self.assertFalse(app.exception)
        result = app.session_state["screen_result"]
        self.assertEqual(result.consult_risk, FRACTION_REVIEW)
        self.assertTrue(any("107" in message.value for message in app.warning))
        summaries = [message.value for message in app.markdown]
        self.assertIn(result.top_pattern, summaries)
        self.assertIn(result.top_pattern, screening_report_markdown(result))
        self.assertFalse(any("No dominant screening pattern" in message for message in summaries))

    def test_positive_screening_test_disposition_and_beta_chart(self):
        baseline = dict(PHENOTYPE_PROTOTYPES["Non-carrier / normal-like"], age=25, sex="Male",
                        dcip="Negative", oft="Negative")
        self.assertEqual(analyze_screening(baseline).normalized["review_action"], "Routine review")
        for field in ("oft", "dcip"):
            with self.subTest(field=field):
                result = analyze_screening({**baseline, field: "Positive"})
                self.assertEqual(result.consult_risk, "Low / inconclusive")
                action = result.normalized["review_action"]
                self.assertIn("laboratory SOP", action)
                self.assertIn(action + ".", result.recommendations)
                critical = analyze_screening({**baseline, field: "Positive", "hb_g_dl": 6})
                self.assertEqual(critical.normalized["review_action"], "Urgent critical-result review")
        frame = analyze_dataframe(example_screening_dataframe())
        beta = frame.loc[frame["sample_id"] == "CASE-BTT-001", "top_pattern"].item()
        traces = {trace.name: trace.marker.color for trace in batch_mcv_hba2_scatter(frame).data}
        self.assertEqual(traces[beta], "#A30D3B")

    def test_critical_hb_survives_typing_and_partial_cbc(self):
        row = {"age": 24, "sex": "Female", "pregnant": False, "hb_g_dl": 6, "hct_percent": 18,
               "rbc_10e12_l": 2, "mcv_fl": 90, "mch_pg": 30, "hbf_percent": 0.7, "dcip": "Positive"}
        for typing in ({}, {"hba2_percent": 2.5}, {"hba2e_percent": 35}, {"hbh_percent": 2}):
            with self.subTest(typing=typing):
                result = analyze_screening({**row, **typing})
                self.assertEqual(result.consult_risk, "Critical review")
                self.assertTrue(result.severe_anemia_flag)
                self.assertTrue(json.loads(screening_report_json(result))["severe_anemia_flag"])
        self.assertEqual(analyze_screening({"hb_g_dl": 6}).consult_risk, "Critical review")

    def test_missing_fields_and_automatic_ids(self):
        frame = pd.DataFrame([{"dcip": "Not done"}, {"dcip": "Inconclusive"}])
        results = analyze_dataframe(frame)
        self.assertEqual(results["sample_id"].tolist(), ["CASE-001", "CASE-002"])
        self.assertEqual(results["dcip"].tolist(), ["Unknown", "Inconclusive"])
        self.assertTrue(results["hbh_inclusion"].eq("Unknown").all())
        self.assertTrue(results["consult_risk"].eq("Insufficient data").all())
        self.assertTrue(results["beta_trait_score"].isna().all())
        self.assertIsNone(analyze_screening({}).severe_anemia_flag)
        self.assertEqual(analyze_screening({}).normalized.get("exam_date", ""), "")

    def test_actual_batch_upload_rejects_conflicting_columns_and_keeps_unknowns(self):
        project = Path(__file__).resolve().parents[1]
        a = AppTest.from_file(str(project / "app.py"), default_timeout=20).run()
        a.switch_page("pages/1_Laboratory_Screening_Test.py").run()
        for values in ("13,6", "6,13"):
            data = f"sample_id,hb_g_dl,hb_g_dl\n001,{values}\n".encode()
            a.file_uploader(key="screen_batch_upload").upload("duplicate.csv", data, "text/csv").run()
            self.assertFalse(a.exception)
            self.assertTrue(any("hb_g_dl" in msg.value for msg in a.error))
            self.assertEqual(len(a.get("plotly_chart")), 0)
        a.file_uploader(key="screen_batch_upload").upload("partial.csv", b"sample_id,dcip\n001,Not done\n", "text/csv").run()
        self.assertFalse(a.exception)
        frame = next(table.value for table in a.dataframe if "consult_risk" in table.value.columns)
        self.assertEqual(frame.iloc[0]["sample_id"], "001")
        self.assertEqual(frame.iloc[0]["dcip"], "Unknown")
        self.assertEqual(frame.iloc[0]["consult_risk"], "Insufficient data")
        a.file_uploader(key="screen_batch_upload").upload(
            "alias.csv", b"Hb,sample_id,other_result\n6,R1,x\n\n13,R1,y\n", "text/csv").run()
        self.assertFalse(a.exception)
        self.assertTrue(any("other_result" in message.value for message in a.warning))
        self.assertTrue(any("รหัสตัวอย่างซ้ำ" in message.value for message in a.warning))
        tables = [table.value for table in a.dataframe if "hb_g_dl" in table.value]
        self.assertEqual(len(tables), 2)
        for table in tables:
            self.assertEqual(table["source_csv_line"].tolist(), [2, 4])
            self.assertEqual(table["hb_g_dl"].tolist(), [6, 13])

    def test_age_and_sop_cutoffs(self):
        row = {"age": 7, "hb_g_dl": 11.7, "hct_percent": 37, "mcv_fl": 78, "mch_pg": 26}
        child = analyze_screening(row)
        self.assertFalse(child.anemia)
        self.assertFalse(child.microcytosis)
        self.assertEqual(child.derived["mcv_cutoff"], 77)
        adult = analyze_screening({**row, "age": 18}, {"mcv_microcytosis": 76})
        self.assertFalse(adult.microcytosis)
        self.assertEqual(adult.derived["mcv_cutoff"], 76)

    def test_ee_requires_separated_fractions_and_documented_eligibility(self):
        eligible = {"age": 30, "hb_method": "CZE", "hba_percent": 0, "hba2_percent": 6, "hbe_percent": 81,
                    "hbf_percent": 13, "ee_sop_eligible": True, "transfusion_recent": False}
        self.assertAlmostEqual(analyze_screening(eligible).derived["ee_score"], 56.8)
        for override in ({"hb_method": "HPLC"}, {"hba2_percent": None, "hba2e_percent": 87},
                         {"ee_sop_eligible": False}, {"hba_percent": 75}, {"transfusion_recent": True},
                         {"transfusion_recent": None}, {"age": 0.08}, {"age": None}):
            self.assertTrue(pd.isna(analyze_screening({**eligible, **override}).derived["ee_score"]))

    def test_consistent_export_provenance_and_partner(self):
        result = analyze_screening(example_screening_dataframe().iloc[0])
        partner = {"sample_id": "PARTNER-2", "dcip": "Positive", "oft": "Negative", "advice": "ทบทวนผลทั้งคู่"}
        pdf_lines = str(report_sections(result, partner))
        md = screening_report_markdown(result, partner)
        payload = json.loads(screening_report_json(result, partner))
        self.assertEqual(payload["data_source"], "Synthetic example")
        self.assertEqual(payload["partner_screening"], partner)
        for text in ("Synthetic example", *partner.values()):
            self.assertIn(text, md)
            self.assertIn(text, pdf_lines)

    def test_expanded_single_case_fields_and_typing_quality_export(self):
        result = analyze_screening({
            "sample_id": "MIXED-1", "age": 30, "sex": "Female", "exam_date": "2026-11-24",
            "hb_g_dl": 10, "mcv_fl": 68, "mch_pg": 21, "rbc_10e12_l": 5.5,
            "ferritin_ng_ml": 8, "serum_iron": 25, "tibc": 400, "transferrin_saturation": 6,
            "inflammation_context": True, "hba_percent": 94, "hba2_percent": 5,
            "hbf_percent": 1, "hbe_percent": 0, "hb_method": "CE",
        })
        self.assertEqual(result.normalized["exam_date"], "2026-11-24")
        self.assertEqual(result.normalized["typing_fraction_total"], 100)
        self.assertIn("Additional iron studies recorded", " ".join(result.evidence))
        self.assertIn("ferritin may be increased", " ".join(result.evidence))
        exported = screening_report_markdown(result)
        self.assertIn("Examination date: 2026-11-24", exported)
        self.assertIn("not probabilities", exported)
        incomplete = analyze_screening({"age": 30, "hba_percent": 98})
        self.assertIn("fractions are incomplete", incomplete.normalized["typing_data_warning"])

    def test_example_workflow_and_starting_a_blank_case(self):
        project = Path(__file__).resolve().parents[1]
        a = AppTest.from_file(str(project / "app.py"), default_timeout=20).run()
        a.switch_page("pages/1_Laboratory_Screening_Test.py").run()
        patient_inputs = lambda: [n for n in a.number_input if "_thr_" not in n.key]
        self.assertTrue(all(n.value is None for n in patient_inputs()))
        a.button(key="screen_load_example").click().run()
        self.assertFalse(a.exception)
        self.assertEqual(a.number_input(key="screen_hb_g_dl_1").value, 11.2)
        a.text_input(key="screen_id_1").set_value("EDITED-DEMO").run()
        a.button(key="screen_analyze").click().run()
        self.assertFalse(a.exception)
        downloads = {button.label for button in a.get("download_button")}
        self.assertTrue({"ดาวน์โหลดรายงาน PDF", "รายงาน Markdown", "ข้อมูล JSON"}.issubset(downloads))
        self.assertEqual(a.session_state["screen_result"].normalized["data_source"], "Synthetic example")
        a.button(key="screen_new_case").click().run()
        self.assertTrue(all(n.value is None for n in patient_inputs()))
        self.assertEqual(a.radio(key="screen_hb_method_2").value, None)
        self.assertEqual(a.text_input(key="screen_id_2").value, "")

    def test_infant_fractions_withhold_phenotype_scores_but_keep_measured_results(self):
        infant = {"sample_id": "INF", "age": 0.08, "sex": "Male", "hb_g_dl": 12.6, "rbc_10e12_l": 4.2,
                  "mcv_fl": 96, "mch_pg": 31, "hb_method": "HPLC", "hba_percent": 27.2,
                  "hba2e_percent": 0.55, "hbf_percent": 71.49}
        frame = analyze_dataframe(pd.DataFrame([infant]))
        row = frame.iloc[0]
        self.assertEqual(row["consult_risk"], "Age-specific review")
        histogram = batch_risk_distribution(frame).data[0]
        self.assertEqual(dict(zip(histogram.x, histogram.y))["Age-specific review"], 1)
        self.assertTrue(pd.isna(row["consult_score"]))
        self.assertFalse(row["ranking_available"])
        self.assertTrue(pd.isna(similarity_from_features(frame).iloc[0]["ml_similarity_score"]))
        missing_age = analyze_dataframe(pd.DataFrame([{**infant, "age": None}]))
        self.assertFalse(missing_age.iloc[0]["ranking_available"])
        self.assertTrue(pd.isna(similarity_from_features(missing_age).iloc[0]["ml_similarity_score"]))
        self.assertEqual(row["hbf_percent"], 71.49)
        self.assertTrue(pd.isna(row["hbf_review_flag"]))
        self.assertIn("HbF: 71.49%", screening_report_markdown(analyze_screening(infant)))
        self.assertNotIn("HbF is increased", row["evidence"])

    def test_high_measured_hbf_persists_with_and_without_typing_peak_or_complete_cbc(self):
        adult = {**PHENOTYPE_PROTOTYPES["Non-carrier / normal-like"], "age": 30, "sex": "Male", "hb_method": "CZE",
                 "hba_percent": 67.3, "hbf_percent": 30, "oft": "Negative"}
        for override in ({}, {"hba2_percent": None}, {"rbc_10e12_l": None, "hba2_percent": None}):
            with self.subTest(override=override):
                result = analyze_screening({**adult, **override})
                self.assertEqual(result.consult_risk, "High")
                self.assertTrue(result.normalized["hbf_review_flag"])
                self.assertIn("Review the measured HbF of 30%", " ".join(result.recommendations))

    def test_normal_reference_and_batch_critical_disposition(self):
        normal = {**PHENOTYPE_PROTOTYPES["Non-carrier / normal-like"], "age": 30, "sex": "Male",
                  "sample_id": "NORMAL", "oft": "Negative", "dcip": "Negative"}
        self.assertEqual(analyze_screening(normal).top_pattern, "No dominant screening pattern")
        critical_rows = [dict(normal, hb_g_dl=6, sample_id="C"), {"hb_g_dl": 6, "sample_id": "P"}]
        for i in range(2):
            frame = analyze_dataframe(pd.DataFrame([critical_rows[i]]))
            trace = population_sankey(frame).data[0]
            self.assertIn("Urgent critical-result review", trace.node.label)
            self.assertNotIn("Routine review", trace.node.label)
            self.assertEqual(frame.iloc[0]["consult_risk"], "Critical review")
        mixed = analyze_dataframe(pd.DataFrame([normal, *critical_rows]))
        trace = population_sankey(mixed).data[0]
        self.assertEqual(trace.node.label.count("No dominant screening pattern"), 2)
        edges = list(zip(trace.link.source, trace.link.target))
        critical = trace.node.label.index("Critical review")
        critical_patterns = {target for source, target in edges if source == critical}
        actions = {trace.node.label[target] for source, target in edges if source in critical_patterns}
        self.assertEqual(actions, {"Urgent critical-result review"})

    def test_csv_provenance_shared_aliases_and_collision_free_ids(self):
        data = (b"sample_id,Hb,hb_g_dl,RBC,MCV,MCH,age,HbA2/E,foo\n"
                b"CASE-002,6,6.0,2,90,30,30,0,x\n\n"
                b",13,,4.8,88,29,30,0,y\nCASE-002,6,,2,90,30,30,0,z\n")
        frame, ignored = analyze_screening_csv(data)
        self.assertEqual(ignored, ["foo"])
        self.assertEqual(frame["source_csv_line"].tolist(), [2, 4, 5])
        self.assertEqual(frame["sample_id"].tolist(), ["CASE-002", "CASE-003", "CASE-002"])
        self.assertEqual(frame["sample_id_status"].tolist(), ["Duplicate supplied ID", "Generated", "Duplicate supplied ID"])
        self.assertEqual(frame["hb_g_dl"].tolist(), [6, 13, 6])
        self.assertEqual(frame["severe_anemia_flag"].tolist(), [True, False, True])
        self.assertTrue(frame["hba2_percent"].isna().all())
        self.assertTrue(frame["exam_date"].eq("").all())
        self.assertEqual(frame.loc[0, "hba2e_percent"], 0)
        with self.assertRaisesRegex(ValueError, "แถว 2.*hb_g_dl"):
            analyze_screening_csv(b"Hb,hb_g_dl\n6,13\n")
        with self.assertRaisesRegex(ValueError, "hb_g_l"):
            analyze_screening_csv(b"sample_id,hb_g_l\nA,60\n")
        with self.assertRaisesRegex(ValueError, "pregnant"):
            analyze_screening_csv(b"Hb,pregnant\n6,typo\n")
        features = ml_feature_matrix(pd.DataFrame([{"Hb": 6}]))
        self.assertEqual(features.loc[0, "hb_g_dl"], 6)
        self.assertTrue(set(ML_FEATURE_COLUMNS).issubset(features))


if __name__ == "__main__":
    unittest.main()
