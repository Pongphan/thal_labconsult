from __future__ import annotations

import json
from hashlib import sha256
from html import escape

import pandas as pd
import streamlit as st
from thalab.core import (
    BSH_REFERENCE, DEFAULT_THRESHOLDS, INFANT_REFERENCE, MIN_TYPING_AGE_YEARS, SCREENING_ALIASES, SCREENING_COLUMNS,
    analyze_dataframe, analyze_screening, analyze_screening_csv, critical_hb_flag, example_screening_dataframe,
)
from thalab.ml import ML_FEATURE_COLUMNS, similarity_from_features
from thalab.pdf_report import report_download_options
from thalab.reporting import report_sections, screening_report_json, screening_report_markdown
from thalab.styles import disclaimer, hero, metric_card, pills, production_footer, section, symbol, top_navigation
from thalab.viz import batch_mcv_hba2_scatter, batch_risk_distribution, population_sankey, score_heatmap


st.set_page_config(
    page_title="Laboratory Screening | ThalLink", page_icon=":material/bloodtype:",
    layout="wide", initial_sidebar_state="auto",
)
top_navigation("Laboratory screening")
hero("Laboratory Screening", "Thalassemia Screening & Interpretation")

st.html("""
<style>
.screen-steps {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));list-style:none!important;
  padding:0!important;margin:.4rem 0 .7rem!important;color:#473c41}
.screen-steps li {position:relative;display:flex;align-items:center;flex-direction:column;
  gap:.3rem;margin:0!important;padding:0!important;text-align:center;font-size:.86rem;font-weight:650}
.screen-steps li:not(:last-child)::after {content:"";position:absolute;z-index:0;top:.91rem;
  left:calc(50% + 1.15rem);right:calc(-50% + 1.15rem);height:2px;background:#e0bec5}
.screen-steps span {display:grid;place-items:center;width:1.92rem;height:1.92rem;border-radius:50%;
  background:#f8eaed;color:#72192e;border:1px solid #e0bdc4;font-weight:750}
.screen-steps [aria-current=step] {color:#901329}
.screen-steps [aria-current=step] span {background:#9a1230;color:white;border-color:#9a1230}
.screen-steps .is-done span {background:#23845b;color:white;border-color:#23845b}
.screen-coverage {list-style:none!important;padding:0!important;margin:0!important;display:grid;gap:.55rem}
.screen-coverage li {margin:0!important;padding:.65rem .78rem!important;background:#fff;
  border:1px solid #e8cfd5;border-radius:9px;color:#38292d;line-height:1.35;font-size:.94rem}
.screen-coverage li strong {display:block;color:#74182a;font-size:1rem}
.st-key-screen-cbc [data-testid=stNumberInput] {display:grid;grid-template-columns:minmax(5rem,.9fr) minmax(5.25rem,1.25fr);
  align-items:center;column-gap:.5rem}
.st-key-screen-cbc [data-testid=stWidgetLabel] {padding-bottom:0}
.st-key-screen-cbc [data-testid=stNumberInput] input {min-width:2.8rem}
.st-key-screen-cbc [data-testid=stNumberInput] button {width:1.6rem}
.st-key-screen-cbc[data-testid=stVerticalBlock] {gap:.55rem}
.st-key-screen-cbc, .st-key-screen-iron, .st-key-screen-tests, .st-key-screen-coverage {
  background:linear-gradient(160deg,#fbecef,#fff9fa);
}
.st-key-screen-submit-row[data-testid=stVerticalBlock] {align-items:center}
@media (min-width:641px) and (max-width:1120px) {
  .st-key-screen-cbc [data-testid=stNumberInput] {display:block}
}
@media (max-width:410px) {.screen-steps li {font-size:.77rem}}
</style>
""")

STAGES = ("Input", "Analysis", "Result")
CBC_FIELDS = (
    ("hb_g_dl", "Hb (g/dL)", 0.0, 25.0),
    ("hct_percent", "Hct (%)", 0.0, 80.0),
    ("rbc_10e12_l", "RBC (10¹²/L)", 0.0, 10.0),
    ("mcv_fl", "MCV (fL)", 30.0, 130.0),
    ("mch_pg", "MCH (pg)", 5.0, 45.0),
    ("mchc_g_dl", "MCHC (g/dL)", 20.0, 45.0),
    ("rdw_percent", "RDW (%)", 5.0, 35.0),
)
COVERAGE = (
    ("α-thalassemia", "ธาลัสซีเมียชนิดแอลฟา", "alpha_trait_score"),
    ("β-thalassemia", "ธาลัสซีเมียชนิดบีตา", "beta_trait_score"),
    ("Hemoglobin E", "โรคและพาหะฮีโมโกลบินอี", "hbe_score"),
    ("Iron deficiency", "ภาวะขาดธาตุเหล็ก", "iron_deficiency_score"),
)

st.session_state.setdefault("screen_stage", 1)
st.session_state.setdefault("screen_draft", {})
st.session_state.setdefault("screen_hb_fractions", {})
st.session_state.setdefault("screen_thresholds", dict(DEFAULT_THRESHOLDS))
if st.session_state.screen_stage > len(STAGES):
    st.session_state.screen_stage = len(STAGES)
if "screen_source" not in st.session_state:
    # Pre-update drafts could contain both typed measurements and prefilled demo values.
    legacy = bool(st.session_state.screen_draft)
    st.session_state.screen_source = "legacy" if legacy else "manual"
    if legacy:
        st.session_state.screen_stage = 1
        saved = st.session_state.screen_draft
        if saved.get("hb_method") == "CZE" and "hba2e_percent" in saved:
            saved["hba2_percent"] = saved.pop("hba2e_percent")


def set_stage(stage: int) -> None:
    st.session_state.screen_stage = stage


def show_steps(stage: int) -> None:
    steps = []
    for index, name in enumerate(STAGES, 1):
        current = ' aria-current="step"' if index == stage else ""
        done = ' class="is-done"' if index < stage else ""
        steps.append(f"<li{current}{done}><span>{index:02d}</span>{name}</li>")
    st.html('<ol class="screen-steps" aria-label="ขั้นตอนการคัดกรอง">' + "".join(steps) + "</ol>")


def thresholds_panel(key_prefix: str = "screen", state_key: str = "screen_thresholds") -> dict:
    """Render SOP thresholds with independent widget and value namespaces per workflow."""
    thresholds = st.session_state.setdefault(state_key, dict(DEFAULT_THRESHOLDS))
    with st.expander("เกณฑ์การแปลผลตาม SOP", icon=":material/tune:"):
        hba2, mcv, mch = st.columns(3)
        thresholds["hba2_beta_trait"] = hba2.slider(
            "HbA2 · β-thal trait (%)", 3.0, 4.5, thresholds["hba2_beta_trait"], 0.1, key=f"{key_prefix}_thr_a2",
        )
        thresholds["mcv_microcytosis"] = mcv.slider(
            "MCV · อายุ 12 ปีขึ้นไป (fL)", 70.0, 85.0, thresholds["mcv_microcytosis"], 0.5, key=f"{key_prefix}_thr_mcv",
        )
        thresholds["mch_hypochromia"] = mch.slider(
            "MCH · อายุ 12 ปีขึ้นไป (pg)", 24.0, 29.0, thresholds["mch_hypochromia"], 0.5, key=f"{key_prefix}_thr_mch",
        )
        ferritin, ferritin_border = st.columns(2)
        thresholds["ferritin_deficient"] = ferritin.number_input(
            "Ferritin lower threshold · local SOP (ng/mL)", 1.0, 100.0,
            float(thresholds["ferritin_deficient"]), 1.0, key=f"{key_prefix}_thr_ferritin_low",
        )
        thresholds["ferritin_borderline"] = ferritin_border.number_input(
            "Ferritin borderline threshold · local SOP (ng/mL)", 1.0, 200.0,
            float(thresholds["ferritin_borderline"]), 1.0, key=f"{key_prefix}_thr_ferritin_border",
        )
        st.caption("Ferritin thresholds are prototype defaults for review and must be set to the laboratory’s method, age, pregnancy and clinical SOP. Inflammation may raise ferritin.")
    return thresholds


CALLS = ("No result", "Not performed", "Unknown", "Negative", "Positive", "Inconclusive")
CALL_LABELS = {"No result": "No result entered", "Not performed": "Not performed", "Unknown": "Unknown / unclear",
               "Negative": "Negative", "Positive": "Positive", "Inconclusive": "Inconclusive"}
PROVENANCE = {"manual": "Entered data", "demo": "Synthetic example", "legacy": "Legacy draft with possible example values"}

def call_choice(value) -> str:
    """Keep user-facing absence states distinct and accept older saved labels."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return "No result"
    if not isinstance(value, str) and pd.isna(value):
        return "No result"
    normalized = value.strip().casefold() if isinstance(value, str) else str(value).strip().casefold()
    if normalized in {"not done", "not tested", "not performed"}:
        return "Not performed"
    choices = {choice.casefold(): choice for choice in CALLS}
    return choices.get(normalized, "Unknown")


def start_case(example: bool) -> None:
    epoch = st.session_state.get("screen_epoch", 0) + 1
    row = example_screening_dataframe().iloc[0].dropna().to_dict() if example else {}
    if example:
        row = {key: float(value) if type(value) in (int, float) else value for key, value in row.items()}
        row["hb_method"] = "CZE"
        row.pop("hba2e_percent", None)
    st.session_state.update(screen_epoch=epoch, screen_draft=row, screen_stage=1, screen_partner={},
                            screen_hb_fractions={}, screen_source="demo" if example else "manual")
    st.session_state.pop("screen_result", None)
    st.session_state.pop("screen_analyzed_inputs", None)
    st.session_state.pop("screen_analysis_time", None)


def patient_key(suffix: str) -> str:
    return f"screen_{suffix}_{st.session_state.get('screen_epoch', 0)}"


def patient_inputs():
    row = st.session_state.screen_draft
    with st.container(border=True, key="screen-patient"):
        st.markdown("### Patient / Sample Information")
        row["sample_id"] = st.text_input("Sample ID *", row.get("sample_id", ""), key=patient_key("id"), placeholder="Enter sample identifier").strip()
        age = row.get("age")
        patient_cols = st.columns(3, gap="medium")
        row["age"] = patient_cols[0].number_input("Age (years)", 0.0, 120.0, float(age) if age is not None else None,
                                          step=0.01, key=patient_key("age"), placeholder="Enter age")
        sexes = ["Female", "Male", "Other/Not specified"]
        row["sex"] = patient_cols[1].selectbox("Sex", sexes, index=sexes.index(row["sex"]) if row.get("sex") in sexes else None,
                                       placeholder="Select sex", key=patient_key("sex"))
        pregnancy_options = [None, False, True]
        row["pregnant"] = patient_cols[2].selectbox("Pregnancy status", pregnancy_options,
            index=pregnancy_options.index(row.get("pregnant")),
            format_func={None: "Not applicable / unknown", False: "Not pregnant", True: "Pregnant"}.get,
            key=patient_key("pregnant_top"))
        row["exam_date"] = st.date_input("Examination date", value=row.get("exam_date"),
            key=patient_key("exam_date"), format="DD/MM/YYYY")
    with st.container(border=True, key="screen-cbc"):
        st.markdown("### CBC & Red Cell Indices")
        cbc_cols = st.columns(4, gap="medium")
        for index, (field, label, low, high) in enumerate(CBC_FIELDS):
            row[field] = cbc_cols[index % 4].number_input(label, low, high, row.get(field), 0.1, format="%.1f",
                                         key=patient_key(field), placeholder="Enter result")
    with st.container(border=True, key="screen-iron"):
        st.markdown("### Screening Tests & Iron Profile")
        st.markdown("**Initial screening tests**")
        test_cols = st.columns(2, gap="medium")
        for index, (field, label) in enumerate((("oft", "Osmotic fragility (OF)"), ("dcip", "DCIP"))):
            row[field] = test_cols[index].selectbox(label, CALLS, index=CALLS.index(call_choice(row.get(field))),
                                      format_func=CALL_LABELS.get, key=patient_key(field),
                                      help="Screening finding only; not a confirmed diagnosis.")
        iron_cols = st.columns(4, gap="medium")
        row["ferritin_ng_ml"] = iron_cols[0].number_input("Ferritin (ng/mL)", 0.0, 2000.0, row.get("ferritin_ng_ml"),
                                                1.0, key=patient_key("ferritin"), placeholder="Optional")
        row["serum_iron"] = iron_cols[1].number_input("Serum iron (µg/dL)", 0.0, 1000.0, row.get("serum_iron"), key=patient_key("serum_iron"), placeholder="Optional")
        row["tibc"] = iron_cols[2].number_input("TIBC (µg/dL)", 0.0, 2000.0, row.get("tibc"), key=patient_key("tibc"), placeholder="Optional")
        row["transferrin_saturation"] = iron_cols[3].number_input("Transferrin saturation (%)", 0.0, 100.0, row.get("transferrin_saturation"), key=patient_key("transferrin_saturation"), placeholder="Optional")
        row["inflammation_context"] = st.checkbox("Possible inflammation / infection (affects ferritin interpretation)", value=bool(row.get("inflammation_context", False)), key=patient_key("inflammation"))
    with st.expander("ประวัติและผลตรวจเพิ่มเติม", icon=":material/person:"):
        left, right = st.columns(2, gap="medium")
        for col, field, label in (
            (left, "transfusion_recent", "มีประวัติรับเลือดเมื่อไม่นานมานี้"),
            (right, "family_history", "มีประวัติครอบครัวหรือคู่ครองเป็นพาหะ"),
            (right, "smear_target_cells", "พบ Target cells ในสเมียร์"),
        ):
            choices = [None, False, True]
            row[field] = col.selectbox(label, choices, index=choices.index(row.get(field)),
                                       format_func={None: "ไม่ทราบ", False: "ไม่ใช่", True: "ใช่"}.get,
                                       key=patient_key(field))
        row["retic_percent"] = left.number_input("Reticulocyte (%)", 0.0, 30.0, row.get("retic_percent"), 0.1,
                                                  key=patient_key("retic"), placeholder="กรอกผล")
        row["hbh_inclusion"] = right.selectbox("HbH inclusion", CALLS, index=CALLS.index(call_choice(row.get("hbh_inclusion"))),
                                               format_func=CALL_LABELS.get, key=patient_key("hbh_inclusion"))

    with st.container(border=True, key="screen-typing"):
        st.markdown("### Hemoglobin Typing")
        st.caption("Automated Hemoglobin Analysis · no automated image interpretation is performed")
        methods = ["HPLC", "CE", "Other"]
        previous_method = row.get("hb_method")
        selected_method = "CE" if previous_method == "CZE" else previous_method
        method = st.radio("วิธีตรวจฮีโมโกลบิน", methods,
                          index=methods.index(selected_method) if selected_method in methods else None,
                          horizontal=True, key=patient_key("hb_method"))
        analysis_method = method
        if method == "CE":
            analysis_method = st.selectbox("CE subtype", ["CE", "CZE"],
                index=["CE", "CZE"].index(previous_method) if previous_method in ("CE", "CZE") else 0,
                format_func={"CE": "Capillary electrophoresis", "CZE": "CZE"}.get,
                key=patient_key("ce_subtype"))
        common = [("hba_percent", "HbA"), ("hbf_percent", "HbF"), ("bart_percent", "Bart"),
                  ("hbh_percent", "HbH"), ("hbcs_percent", "HbCS")]
        all_fields = [f for f, _ in common] + ["hba2_percent", "hbe_percent", "hba2e_percent", "ee_sop_eligible"]
        drafts = st.session_state.screen_hb_fractions
        if previous_method in ("HPLC", "CE", "CZE", "Other"):
            drafts[previous_method] = {f: row[f] for f in all_fields if f in row}
        for field in all_fields:
            row.pop(field, None)
        row["hb_method"] = analysis_method
        if analysis_method:
            values = drafts.setdefault(analysis_method, {})
            specific = [("hba2e_percent", "HbA2/E")] if analysis_method == "HPLC" else [("hba2_percent", "HbA2"), ("hbe_percent", "HbE")]
            cols = st.columns(4, gap="medium")
            for i, (field, label) in enumerate(common[:1] + specific + common[1:]):
                row[field] = cols[i % 4].number_input(f"{label} (%)", 0.0, 100.0, values.get(field), 0.1,
                                                       key=patient_key(f"{analysis_method}_{field}"), placeholder="กรอกผล")
            if analysis_method == "CZE":
                row["ee_sop_eligible"] = st.checkbox(
                    "ทบทวนตาม SOP แล้วว่าเข้ากลุ่มแยก homozygous HbE กับ HbE/β⁰-thalassemia",
                    value=values.get("ee_sop_eligible", False), key=patient_key("CZE_ee_eligible"),
                    help="ใช้ EE score เมื่อวัด HbA2, HbE และ HbF แยกกัน ยืนยัน HbA = 0 และไม่มีประวัติรับเลือดเมื่อไม่นานมานี้",
                )
        row["other_variant_text"] = st.text_input("Other Hb variant name / description (optional; do not auto-identify)", row.get("other_variant_text", ""), key=patient_key("other_variant"))
        row["other_hb_percent"] = st.number_input("Other Hb variant fraction (%)", 0.0, 100.0, row.get("other_hb_percent"), 0.1, key=patient_key("other_hb_percent"), placeholder="Optional")
        metadata = st.columns(3, gap="medium")
        row["manufacturer"] = metadata[0].text_input("Manufacturer (optional)", row.get("manufacturer", ""), key=patient_key("manufacturer"))
        row["analyzer"] = metadata[1].text_input("Analyzer model (optional)", row.get("analyzer", ""), key=patient_key("analyzer"))
        row["method_sop"] = metadata[2].text_input("Laboratory method / SOP (optional)", row.get("method_sop", ""), key=patient_key("method_sop"))
        if analysis_method == "HPLC":
            row["retention_time"] = st.text_input("Retention time / peak area / peak identification (optional)", row.get("retention_time", ""), key=patient_key("hplc_metadata"))
        else:
            row["migration_zone"] = st.text_input("Migration zone / fraction identification (optional)", row.get("migration_zone", ""), key=patient_key("ce_metadata"))
        st.file_uploader("Chromatogram / electropherogram (optional)", type=["png", "jpg", "jpeg", "pdf"], key=patient_key("typing_file"), help="Temporary session upload only. No automated image interpretation.")
    actions = st.container(key="screen-submit-row")
    return row, actions


def render_interpretation_card(category: str, title: str, score: float, icon: str) -> str:
    """Build an escaped score card; clamp only the display value, never the calculation."""
    try:
        numeric_score = float(score)
    except (TypeError, ValueError):
        numeric_score = float("nan")
    if not pd.notna(numeric_score) or not abs(numeric_score) < float("inf"):
        shown_score, progress, track = "—", 0, (
            '<div class="tl-analysis-track" aria-label="Score unavailable"><span></span></div>'
        )
    else:
        progress = min(100.0, max(0.0, numeric_score))
        shown_score = f"{progress:g}"
        track = (
            f'<div class="tl-analysis-track" role="progressbar" aria-label="{escape(title)} prototype screening score" '
            f'aria-valuemin="0" aria-valuemax="100" aria-valuenow="{progress:g}">'
            f'<span style="width:{progress:g}%"></span></div>'
        )
    return (
        '<article class="tl-analysis-card">'
        f'<div class="tl-analysis-card-head"><span class="tl-analysis-icon">{symbol(icon)}</span>'
        f'<span class="tl-analysis-category">{escape(category)}</span></div>'
        f'<h4 class="tl-analysis-name">{escape(title)}</h4>'
        f'<div class="tl-analysis-score"><strong>{shown_score}</strong><span>/ 100</span></div>'
        f'{track}<div class="tl-analysis-footer">Prototype screening score</div></article>'
    )


def analysis(result) -> None:
    st.markdown("### Screening interpretation")
    st.caption("รูปแบบที่ควรทบทวน")
    st.markdown("คะแนนคัดกรองจากผลตรวจที่ป้อนเข้าระบบ ใช้ประกอบการทบทวนทางห้องปฏิบัติการ")
    score_names = {
        "alpha_trait_score": "Possible alpha-thalassemia",
        "beta_trait_score": "Possible beta-thalassemia",
        "hbe_score": "Possible HbE pattern",
        "iron_deficiency_score": "Possible iron deficiency / mixed pattern",
    }
    score_icons = {
        "alpha_trait_score": "hematology",
        "beta_trait_score": "genetics",
        "hbe_score": "biotech",
        "iron_deficiency_score": "bloodtype",
    }
    score_categories = {
        "alpha_trait_score": "ALPHA-THALASSEMIA",
        "beta_trait_score": "BETA-THALASSEMIA",
        "hbe_score": "HbE PATTERN",
        "iron_deficiency_score": "IRON DEFICIENCY",
    }
    row = result.normalized
    cards = []
    for _, _, field in COVERAGE:
        score = getattr(result, field)
        label = score_names[field]
        cards.append(render_interpretation_card(score_categories[field], label, score, score_icons[field]))
    st.html("""<style>
    .tl-analysis-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem;align-items:stretch;margin:.4rem 0 .9rem}
    .tl-analysis-card{box-sizing:border-box;min-width:0;min-height:12rem;height:100%;display:flex;flex-direction:column;padding:1.15rem 1.25rem;background:var(--tl-card,#fff);border:1px solid var(--tl-line,#eae4e7);border-radius:16px;box-shadow:0 2px 8px rgba(65,27,42,.06);transition:transform .16s ease,box-shadow .16s ease}
    .tl-analysis-card:hover{transform:translateY(-1px);box-shadow:0 4px 12px rgba(65,27,42,.09)}
    .tl-analysis-card-head{display:flex;align-items:center;gap:.65rem;min-height:2rem}
    .tl-analysis-icon{display:grid;place-items:center;flex:0 0 2rem;width:2rem;height:2rem;border-radius:9px;background:var(--tl-pale,#f7e9ee);color:var(--tl-red,#a30d3b);font-size:1.05rem}
    .tl-analysis-category{color:var(--tl-muted,#77717a);font-size:.72rem;font-weight:700;letter-spacing:.055em;line-height:1.25}
    .tl-analysis-name{min-height:2.7rem;margin:.75rem 0 .2rem;color:var(--tl-ink,#25212a);font-weight:650;font-size:1rem;line-height:1.35;overflow-wrap:anywhere}
    .tl-analysis-score{display:flex;align-items:baseline;gap:.4rem;margin:.4rem 0 .65rem;color:var(--tl-red,#a30d3b)}
    .tl-analysis-score strong{font-size:2.15rem;line-height:1.05;font-weight:700;font-variant-numeric:tabular-nums}
    .tl-analysis-score span{color:var(--tl-muted,#77717a);font-size:.9rem}
    .tl-analysis-track{height:.45rem;overflow:hidden;border-radius:999px;background:var(--tl-track,#f3e9ed)}
    .tl-analysis-track span{display:block;height:100%;border-radius:inherit;background:var(--tl-red,#a30d3b);transition:width .22s ease}
    .tl-analysis-footer{margin-top:auto;padding-top:.75rem;color:var(--tl-muted,#77717a);font-size:.78rem;line-height:1.25}
    .tl-analysis-note{display:flex;align-items:flex-start;gap:.6rem;margin:.3rem 0 1rem;padding:.8rem .95rem;border:1px solid var(--tl-line,#eae4e7);border-radius:11px;background:var(--tl-bg,#faf8f9);color:var(--tl-muted,#77717a);font-size:.9rem;line-height:1.5}
    .tl-analysis-note-title{display:block;margin-bottom:.18rem;color:var(--tl-wine,#720b2b);font-weight:650}
    .tl-analysis-note .tl-symbol{color:var(--tl-red,#a30d3b);margin-top:.15rem}
    @media(max-width:640px){.tl-analysis-grid{grid-template-columns:minmax(0,1fr);gap:.75rem}.tl-analysis-card{min-height:11rem}}
    </style>""" + '<div class="tl-analysis-grid">' + "".join(cards) + '</div>'
        + '<div class="tl-analysis-note">' + symbol("info")
        + '<span><b class="tl-analysis-note-title">Interpretation Note</b>'
        + 'คะแนนแต่ละกลุ่มสะท้อนรูปแบบของผลตรวจภายในระบบ prototype ไม่ใช่ clinical probability หรือการวินิจฉัย โดยหลายรูปแบบอาจพบร่วมกันได้ ควรทบทวนร่วมกับผลตรวจทางห้องปฏิบัติการและ SOP ของห้องปฏิบัติการ</span></div>')

    st.markdown("### Supporting evidence · หลักฐานจากผลที่กรอก")
    for item in result.evidence:
        st.markdown(f"- {item}")
    if not row.get("hba_percent") == row.get("hba_percent") and not row.get("hba2_percent") == row.get("hba2_percent") and not row.get("hba2e_percent") == row.get("hba2e_percent"):
        st.info("Hemoglobin typing is missing or incomplete. Normal or nonspecific typing does not exclude alpha-thalassemia.")
    st.markdown("### Interpretation summary")
    st.write(result.top_pattern)


def screening_summary(result) -> None:
    row, cutoffs = result.normalized, result.derived

    def raw(field, default=None):
        return row.get(field, default)

    def value(field):
        measured = raw(field)
        if measured is None or pd.isna(measured) or (isinstance(measured, str) and not measured.strip()):
            return "—"
        try:
            return f"{float(measured):g}"
        except (TypeError, ValueError):
            return str(measured)

    examination_date = raw("exam_date")
    date_label = "—" if examination_date is None or pd.isna(examination_date) or not str(examination_date).strip() else str(examination_date)
    section("ผลการคัดกรอง", f"ตัวอย่าง {result.sample_id} · {raw('hb_method', 'Unknown')} · อายุ {value('age')} ปี · {raw('sex', 'Not specified')} · Pregnancy: {raw('pregnant', 'Unknown')} · Examination date: {date_label}")

    def flag(status, positive, negative):
        if status is None:
            return "ข้อมูลไม่พอแปลผล"
        return positive if status else negative

    first, second, third = st.columns(3)
    with first:
        metric_card("Hb / Hct", f"{value('hb_g_dl')} g/dL / {value('hct_percent')}%",
                    flag(result.anemia, "ซีด (Anemia)", "อยู่เหนือหรือเท่ากับเกณฑ์ค่าต่ำในรายการที่วัด"),
                    "danger" if result.anemia else "info")
    with second:
        metric_card("MCV", f"{value('mcv_fl')} fL", flag(result.microcytosis, "Microcytic", "อยู่เหนือหรือเท่ากับเกณฑ์ค่าต่ำ"),
                    "high" if result.microcytosis else "info")
    with third:
        metric_card("MCH", f"{value('mch_pg')} pg", flag(result.hypochromia, "Hypochromic", "อยู่เหนือหรือเท่ากับเกณฑ์ค่าต่ำ"),
                    "high" if result.hypochromia else "info")
    applied = [(label, cutoffs.get(key)) for label, key in (("Hb (g/dL)", "hb_anemia_cutoff"), ("Hct (%)", "hct_anemia_cutoff"),
               ("MCV (fL)", "mcv_cutoff"), ("MCH (pg)", "mch_cutoff")) if pd.notna(cutoffs.get(key))]
    if applied:
        st.caption("เกณฑ์ค่าต่ำที่ใช้กับตัวอย่างนี้ · " + " · ".join(f"{label} < {number:g}" for label, number in applied))
    hct_col, rbc_col, rdw_col, mchc_col = st.columns(4)
    hct_low = pd.notna(cutoffs.get("hct_anemia_cutoff")) and pd.notna(raw("hct_percent")) and raw("hct_percent") < cutoffs["hct_anemia_cutoff"]
    rbc_high = pd.notna(raw("rbc_10e12_l")) and raw("rbc_10e12_l") >= DEFAULT_THRESHOLDS["rbc_high"]
    rdw_high = pd.notna(raw("rdw_percent")) and raw("rdw_percent") > cutoffs["rdw_cutoff"]
    hct_col.metric("Hct", f"{value('hct_percent')}%", "Below age/sex threshold" if hct_low else "Within threshold / unavailable", delta_color="inverse" if hct_low else "normal")
    rbc_col.metric("RBC", f"{value('rbc_10e12_l')} ×10¹²/L", "Relatively high" if rbc_high else "Not high / unavailable", delta_color="off")
    rdw_col.metric("RDW", f"{value('rdw_percent')}%", "Above configured threshold" if rdw_high else "Within threshold / unavailable", delta_color="inverse" if rdw_high else "normal")
    mchc_col.metric("MCHC", f"{value('mchc_g_dl')} g/dL", "Review local reference interval")
    left, right = st.columns(2)
    with left:
        metric_card("OF / DCIP", f"{CALL_LABELS.get(raw('oft_reported', raw('oft')), CALL_LABELS['Unknown'])} / {CALL_LABELS.get(raw('dcip_reported', raw('dcip')), CALL_LABELS['Unknown'])}", "ผลตามที่บันทึก")
    with right:
        ferritin = raw("ferritin_ng_ml")
        level = "ยังไม่มีผล" if pd.isna(ferritin) else (
            "ต่ำกว่าเกณฑ์" if ferritin < cutoffs["ferritin_low_cutoff"] else
            "คาบเส้น" if ferritin < cutoffs["ferritin_borderline_cutoff"] else "อยู่เหนือหรือเท่ากับเกณฑ์คาบเส้น")
        metric_card("Ferritin", f"{value('ferritin_ng_ml')} ng/mL", level)
    st.markdown("### Hemoglobin Typing")
    fractions = [f"{label} {value(field)}%" for field, label in (
        ("hba_percent", "HbA"), ("hba2_percent", "HbA2"), ("hba2e_percent", "HbA2/E"),
        ("hbf_percent", "HbF"), ("hbe_percent", "HbE"), ("bart_percent", "Bart"),
        ("hbh_percent", "HbH"), ("hbcs_percent", "HbCS"), ("other_hb_percent", "Other variant"),
    ) if pd.notna(raw(field))]
    if fractions:
        st.write("ผลที่วัดได้ · " + " · ".join(fractions))
    risk_col, ee_col = st.columns(2)
    with risk_col:
        metric_card("Risk class", result.consult_risk, result.top_pattern,
                    {"Critical review": "danger", "High": "high", "Moderate": "moderate"}.get(result.consult_risk, "info"))
    with ee_col:
        if pd.isna(cutoffs.get("ee_score")):
            metric_card("EE score", "—", "ใช้เฉพาะผล CE/CZE ที่ยืนยันเงื่อนไขของ SOP และมีข้อมูลครบ")
        else:
            metric_card("EE score", f"{cutoffs['ee_score']:.2f}", "ทบทวนร่วมกับรายงาน CE และเกณฑ์ตาม SOP")
    metric_card("Review action", raw("review_action"), "",
                {"Critical review": "danger", "High": "high", "Moderate": "moderate"}.get(result.consult_risk, "info"))
    if raw("typing_data_warning"):
        st.warning(raw("typing_data_warning"))
    if raw("inflammation_context"):
        st.info("Ferritin can rise with inflammation; do not classify iron status from ferritin alone.")
    if any(pd.notna(raw(field)) for field in ("serum_iron", "tibc", "transferrin_saturation")):
        st.caption(f"Additional iron results · serum iron {value('serum_iron')} µg/dL · TIBC {value('tibc')} µg/dL · transferrin saturation {value('transferrin_saturation')}%")


def partner_screen(result) -> dict | None:
    row = result.normalized
    partner = st.session_state.screen_partner
    with st.expander("ผลคัดกรองของคู่ · Partner screening", icon=":material/group:"):
        case, controls = st.columns(2)
        with case:
            st.markdown("#### ตัวอย่างที่วิเคราะห์")
            st.write(f"OF · {row.get('oft_reported', row['oft'])}")
            st.write(f"DCIP · {row.get('dcip_reported', row['dcip'])}")
        with controls:
            st.markdown("#### คู่ของผู้รับการตรวจ")
            sample = st.text_input("รหัสตัวอย่างของคู่", value=partner.get("sample_id", ""), key=patient_key("partner_id")).strip()
            for field in ("oft", "dcip"):
                name = "OF" if field == "oft" else "DCIP"
                partner[field] = st.selectbox(f"Partner {name}", CALLS, index=CALLS.index(call_choice(partner.get(field))),
                                              format_func=CALL_LABELS.get, key=patient_key("partner_" + field))
            partner["sample_id"] = sample
        recorded = sample or any(partner[field] != "No result" for field in ("oft", "dcip"))
        if recorded:
            calls = (row["oft"], row["dcip"], partner["oft"], partner["dcip"])
            if "Positive" in calls or row["family_history"] or row["pregnant"]:
                advice = "พบข้อบ่งชี้จากผลคัดกรองหรือประวัติ ควรประเมิน CBC, iron studies, Hb analysis และผลตรวจยืนยันของทั้งคู่ร่วมกับผู้เชี่ยวชาญ"
                st.warning(advice)
            elif any(call not in {"Positive", "Negative"} for call in calls):
                advice = "ผล OF หรือ DCIP ของคู่ยังไม่ครบ ควรทบทวนข้อมูลเพิ่มเติมก่อนสรุปผลร่วมกัน"
                st.info(advice)
            else:
                advice = "ผล OF และ DCIP ที่บันทึกเป็นลบทั้งคู่ ควรประเมินความเสี่ยงร่วมกับประวัติและผลตรวจอื่น"
                st.info(advice)
        st.page_link("pages/2_PCR_Allele_Matching.py", label="เปิด PCR Allele Matching", icon=":material/chevron_right:")
    return dict(sample_id=sample, oft=partner["oft"], dcip=partner["dcip"], advice=advice) if recorded else None


def review_report(result) -> None:
    section("ทบทวนและดาวน์โหลดรายงาน", f"ตัวอย่าง {result.sample_id} · {result.consult_risk}")
    with st.container(border=True):
        st.markdown("### สรุปรูปแบบที่พบ")
        st.write(result.top_pattern)
        st.markdown("#### ข้อแนะนำ")
        for item in result.recommendations:
            st.markdown(f"- {item}")
        if result.caveats:
            st.markdown("#### ข้อจำกัดในการแปลผล")
            for item in result.caveats:
                st.markdown(f"- {item}")
    partner = partner_screen(result)
    sections = report_sections(result, partner)
    report = screening_report_markdown(result, partner)
    generated = pd.Timestamp.now().strftime("%d/%m/%Y %H:%M")
    report_html = "".join(
        f'<section class="screen-report-section"><h3>{escape(title)}</h3><ul>'
        + "".join(f"<li>{escape(str(item))}</li>" for item in items)
        + "</ul></section>"
        for title, items in sections
    )
    st.html(f"""
    <style>
      .screen-report {{max-width:1000px;margin:8px auto 18px;background:#fff;border:1px solid #ead9dd;
        border-radius:12px;overflow:hidden;color:#29242a;font-family:inherit;box-shadow:0 4px 20px #35101a0a}}
      .screen-report-head {{padding:24px 30px;background:linear-gradient(120deg,#851538,#b32445);color:#fff}}
      .screen-report-head .brand {{font-size:13px;font-weight:700;opacity:.9}}
      .screen-report-head h2 {{margin:9px 0 3px;color:#fff;font-size:24px}}
      .screen-report-head p {{margin:0;color:#ffe9ed;font-size:14px}}
      .screen-report-body {{padding:8px 30px 24px}}
      .screen-report-section {{margin-top:20px}}
      .screen-report-section h3 {{margin:0 0 8px;color:#831329;font-size:17px}}
      .screen-report-section ul {{margin:0;padding-left:22px}}
      .screen-report-section li {{margin:4px 0;line-height:1.55}}
      @media(max-width:640px) {{.screen-report-head,.screen-report-body{{padding-left:17px;padding-right:17px}}}}
    </style>
    <article class="screen-report" aria-label="Laboratory screening report preview">
      <header class="screen-report-head"><div class="brand">ThalLink Laboratory</div>
        <h2>Thalassemia Laboratory Consult Report</h2>
        <p>Sample {escape(str(result.sample_id))} · Generated {generated} · Draft for professional review</p>
      </header><div class="screen-report-body">{report_html}</div>
    </article>
    """)
    pdf_col, md_col, json_col = st.columns(3)
    pdf_col.download_button(
        **report_download_options("Laboratory Screening", "Thalassemia laboratory consult report", sections,
                                  f"{result.sample_id}_thal_consult.pdf", "ดาวน์โหลดรายงาน PDF"),
        icon=":material/download:", type="primary",
    )
    md_col.download_button(
        "รายงาน Markdown", report.encode("utf-8"), f"{result.sample_id}_thal_consult.md",
        "text/markdown", icon=":material/download:",
    )
    json_col.download_button(
        "ข้อมูล JSON", screening_report_json(result, partner),
        f"{result.sample_id}_thal_consult.json",
        "application/json", icon=":material/download:",
    )


def batch_dashboard() -> None:
    section("Batch CSV", "อัปโหลดผลตรวจหลายตัวอย่าง หรือสำรวจชุดข้อมูลตัวอย่างสมมติด้านล่าง")
    template = example_screening_dataframe()
    with st.expander("รูปแบบไฟล์และตัวอย่าง CSV", icon=":material/table_view:"):
        pills(SCREENING_COLUMNS, "red")
        st.caption("รองรับชื่อย่อ " + ", ".join(SCREENING_ALIASES)
                   + " ตามหน่วยในไฟล์ตัวอย่าง (Hb เป็น g/dL) · source_csv_line คือเลขบรรทัดสิ้นสุดของรายการในไฟล์ต้นทาง")
        st.download_button(
            "ดาวน์โหลด CSV ตัวอย่าง", template.to_csv(index=False).encode("utf-8-sig"),
            "example_thalassemia_screening.csv", "text/csv", icon=":material/download:",
        )
    uploaded = st.file_uploader("เลือกไฟล์ผลคัดกรอง (.csv)", type=["csv"], key="screen_batch_upload")
    thresholds = thresholds_panel(key_prefix="batch", state_key="screen_batch_thresholds")
    if uploaded is None:
        st.caption("กำลังแสดงชุดข้อมูลสมมติ")
        results = analyze_dataframe(template, thresholds)
    else:
        try:
            results, ignored = analyze_screening_csv(uploaded.getvalue(), thresholds)
        except ValueError as error:
            st.error(str(error))
            return
        if ignored:
            st.warning("คอลัมน์ที่ระบบไม่ได้นำมาวิเคราะห์ · " + ", ".join(ignored))
        duplicate_ids = results["sample_id_status"].eq("Duplicate supplied ID")
        if duplicate_ids.any():
            st.warning("พบรหัสตัวอย่างซ้ำในไฟล์ กรุณาทบทวนโดยใช้เลขบรรทัดต้นทางก่อนนำผลไปใช้งาน")
            st.dataframe(results.loc[duplicate_ids, ["source_csv_line", "sample_id"]], hide_index=True)
    similarity = similarity_from_features(results).drop(columns="sample_id")
    incomplete = results["missing_for_ranking"].ne("")
    results = pd.concat([results, similarity], axis=1)
    identifiers = [col for col in ("sample_id", "source_csv_line", "sample_id_status", "data_source") if col in results]
    features = results[identifiers + ML_FEATURE_COLUMNS]
    if incomplete.any():
        st.warning("มีแถวที่ข้อมูลไม่พอจัดอันดับโรค โปรดตรวจรายการต่อไปนี้")
        unavailable = results.loc[incomplete, identifiers + ["missing_for_ranking"]]
        st.dataframe(unavailable, hide_index=True)
    st.markdown("### สรุปผลชุดข้อมูล")
    one, two, three = st.columns(3)
    with one:
        metric_card("จำนวนตัวอย่าง", str(len(results)), "ตัวอย่างที่วิเคราะห์", "info")
    with two:
        high = int(results["consult_risk"].isin(["High", "Critical review"]).sum())
        metric_card("High / Critical", str(high), "ตัวอย่างที่ควรทบทวน", "high")
    with three:
        metric_card("ML features", str(len(ML_FEATURE_COLUMNS)), "ตัวแปรเชิงตัวเลข", "moderate")
    st.write("**รูปแบบที่พบบ่อย**", str(results["top_pattern"].mode().iloc[0]))
    st.dataframe(results.rename(columns={"top_pattern": "Phenotype pattern"}), hide_index=True)
    st.download_button(
        "ดาวน์โหลดผลวิเคราะห์ CSV", results.to_csv(index=False).encode("utf-8-sig"),
        "thalassemia_screening_interpreted.csv", "text/csv", icon=":material/download:",
    )
    with st.expander("ML feature matrix"):
        st.dataframe(features, hide_index=True)
        st.download_button(
            "ดาวน์โหลด ML features CSV", features.to_csv(index=False).encode("utf-8-sig"),
            "thalassemia_ml_feature_matrix.csv", "text/csv", icon=":material/download:",
        )
    first, second = st.columns(2)
    first.plotly_chart(batch_risk_distribution(results))
    second.plotly_chart(score_heatmap(results))
    st.html("""<header class="tl-batch-mcv-header">
      <h3 style="margin:0;font-size:20px;font-weight:600;line-height:1.3;color:#25212a">MCV\u2013HbA2 Phenotype Map</h3>
      <p style="margin:.2rem 0 .8rem;font-size:13px;line-height:1.4;color:#77717a">Batch screening \u00b7 Laboratory phenotype distribution</p>
    </header>""")
    st.html("""<style>
      .tl-batch-mcv-legend{display:grid;grid-template-columns:repeat(4,minmax(0,max-content));column-gap:1.25rem;row-gap:.65rem;margin:0 0 .5rem;align-items:center}
      .tl-batch-mcv-item{display:flex;align-items:center;gap:.48rem;min-width:0;color:#514b50;font-size:.86rem;line-height:1.3}
      .tl-batch-mcv-dot{width:.62rem;height:.62rem;flex:0 0 .62rem;border-radius:50%}
      @media(max-width:900px){.tl-batch-mcv-legend{grid-template-columns:repeat(2,minmax(0,1fr));column-gap:1rem}}
      @media(max-width:420px){.tl-batch-mcv-legend{grid-template-columns:minmax(0,1fr);row-gap:.5rem}}
    </style>
    <div class="tl-batch-mcv-legend" aria-label="Phenotype legend">
      <div class="tl-batch-mcv-item"><span class="tl-batch-mcv-dot" style="background:#A30D3B"></span><span>Beta-thal pattern</span></div>
      <div class="tl-batch-mcv-item"><span class="tl-batch-mcv-dot" style="background:#63A8E8"></span><span>HbE pattern</span></div>
      <div class="tl-batch-mcv-item"><span class="tl-batch-mcv-dot" style="background:#E66A72"></span><span>Alpha-thal pattern</span></div>
      <div class="tl-batch-mcv-item"><span class="tl-batch-mcv-dot" style="background:#E9A2A9"></span><span>Iron / Mixed</span></div>
    </div>""")
    st.plotly_chart(batch_mcv_hba2_scatter(results, thresholds), width="stretch")
    st.plotly_chart(population_sankey(results))


st.html("""<style>
.st-key-screen-submit-row [data-testid="stButton"] button[kind="primary"] {width:100%;min-height:3rem;background:#851538;border-color:#851538}
.st-key-screen-cbc,.st-key-screen-iron,.st-key-screen-typing {border-color:#e9dce1;border-radius:12px;background:#fff}
@media(max-width:760px){.st-key-screen-cbc [data-testid="stHorizontalBlock"],.st-key-screen-iron [data-testid="stHorizontalBlock"],.st-key-screen-typing [data-testid="stHorizontalBlock"]{flex-wrap:wrap}.st-key-screen-cbc [data-testid="column"],.st-key-screen-iron [data-testid="column"],.st-key-screen-typing [data-testid="column"]{min-width:100%!important;flex:1 1 100%}}
</style>""")
st.markdown("**Module 01** · Laboratory Screening")
case_header = st.container()
st.markdown("### Laboratory Input")
examples, new_case = st.columns([1, 1], gap="small")
examples.button("Load example", on_click=start_case, args=(True,), icon=":material/science:", key="screen_load_example")
new_case.button("Clear Form", on_click=start_case, args=(False,), icon=":material/delete_sweep:", key="screen_new_case")
if st.session_state.get("screen_source") == "demo":
    st.warning("Synthetic demonstration data. Reports will identify this provenance.")
row, actions = patient_inputs()
thresholds = thresholds_panel(key_prefix="single", state_key="screen_thresholds")
row["data_source"] = PROVENANCE.get(st.session_state.screen_source, "Entered data")
input_digest = sha256(json.dumps([row, thresholds], sort_keys=True, default=str).encode()).hexdigest()
if st.session_state.get("screen_result") is not None and input_digest != st.session_state.get("screen_analyzed_inputs"):
    st.session_state.pop("screen_result")
    st.session_state.pop("screen_analysis_time", None)
    st.session_state.setdefault("screen_analyzed_inputs", None)
    st.session_state.screen_stage = 1

if st.session_state.get("screen_partner", {}).get("index_id") != row["sample_id"]:
    st.session_state.screen_partner = {"index_id": row["sample_id"]}
    for field in ("partner_id", "partner_oft", "partner_dcip"):
        st.session_state.pop(patient_key(field), None)

with case_header:
    if row["sample_id"]:
        st.caption(f"Current sample: {row['sample_id']} · Examination date: {row.get('exam_date') or '—'}")
    show_steps(3 if st.session_state.get("screen_result") is not None else 1)
with actions:
    if critical_hb_flag(row.get("hb_g_dl"), thresholds["severe_hb"]):
        st.error(f"Critical review · Hb {row['hb_g_dl']:g} g/dL below the configured critical threshold {thresholds['severe_hb']:g} g/dL")
    if st.button("Analyze Results", icon=":material/play_circle:", type="primary", key="screen_analyze"):
        if not row.get("sample_id"):
            st.error("Sample ID is required before analysis.")
        else:
            st.session_state.screen_result = analyze_screening(row, thresholds)
            st.session_state.screen_analyzed_inputs = input_digest
            st.session_state.screen_analysis_time = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M")
            st.session_state.screen_stage = 3
            st.rerun()

result = st.session_state.get("screen_result")
if result is not None:
    st.markdown("## Screening Results")
    st.caption(f"Sample {result.sample_id} · Analyzed {st.session_state.get('screen_analysis_time', '')}")
    if result.normalized["age_specific_review"]:
        st.info(f"Age under {MIN_TYPING_AGE_YEARS}: age and method specific review required; pattern ranking and EE score are withheld. See [infant Hb reference]({INFANT_REFERENCE}) and [BSH HbA2 guidance]({BSH_REFERENCE}).")
    if result.normalized["hbf_review_flag"]:
        st.warning(f"HbF {result.normalized['hbf_percent']:g}% · review the Hb typing result against assay references.")
    if result.normalized.get("missing_for_ranking"):
        st.warning("Inputs needed for phenotype ranking: " + result.normalized["missing_for_ranking"])
    screening_summary(result)
    st.markdown("## Analysis & Interpretation")
    analysis(result)
    st.markdown("### Recommendations")
    for item in result.recommendations:
        st.markdown(f"- {item}")
    review_report(result)
    disclaimer()
    st.caption("Research prototype for supervised laboratory review; not independently validated for standalone clinical use.")
elif "screen_analyzed_inputs" in st.session_state:
    st.warning("ข้อมูลตัวอย่างหรือเกณฑ์แปลผลเปลี่ยนแล้ว กรุณาเลือก Analyze Results อีกครั้งเพื่อดูผลและดาวน์โหลดรายงาน")
else:
    st.info("Complete the laboratory inputs and select Analyze Results to display the screening findings.")
with st.expander("Batch CSV analysis"):
    batch_dashboard()
production_footer()
