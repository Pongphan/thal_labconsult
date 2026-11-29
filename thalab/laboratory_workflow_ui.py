"""Nine-stage laboratory PCR workflow, isolated from the Stand-alone draft."""
from __future__ import annotations

import html
import json
from datetime import datetime

import streamlit as st

from thalab.pdf_report import report_download_options
from thalab.pcr_workflow import (
    CAP_DECISIONS, PANEL, available_targets, compatible_genotypes, evidence_digest,
    parse_csv, review_rows,
)
from thalab.standalone_genetics import (
    RULE_VERSION, VALIDATION_STATUS, genotype_text, inheritance_assessment,
    interpret_genotype,
)
from thalab.genetics import PANEL_PROVENANCE

STEPS = [
    "เลือกรูปแบบ", "ข้อมูลผู้รับบริการ", "บันทึกผล PCR", "วิเคราะห์ Allele",
    "ภาพ Gel", "สร้างและยืนยัน Genotype", "จับคู่และคำนวณ", "ผลความเสี่ยง", "สรุปและรายงาน",
]
LAB_GENES = {"alpha": "α-globin · HBA1/HBA2", "beta": "β-globin · HBB"}
LAB_METHODS = {
    "alpha": ["Gap-PCR", "ARMS-PCR", "Sequencing"],
    "beta": ["ARMS-PCR", "Sequencing", "RFLP"],
}
LAB_CALLS = ["Pending confirmation", "Detected", "Not detected", "Not tested", "Indeterminate", "Invalid"]
CONTROL_CALLS = ["Pending", "Passed", "Failed", "Not applicable"]
GENOTYPE_STATES = ["Pending confirmation", "Resolved", "Unresolved", "Ambiguous"]


def _people(case):
    return ["A", "B"] if case.get("lab_assessment_type") == "Couple" else ["A"]


def _stepper(step):
    nodes = []
    for index, name in enumerate(STEPS, start=1):
        state = "done" if index < step else "current" if index == step else "pending"
        mark = "✓" if state == "done" else str(index)
        current = ' aria-current="step"' if state == "current" else ""
        nodes.append(f'<li class="{state}"{current}><span>{mark}</span><small>{html.escape(name)}</small></li>')
    st.markdown(
        "<style>"
        ".lab-steps{display:grid;grid-template-columns:repeat(9,minmax(72px,1fr));gap:4px;list-style:none;padding:14px;margin:0 0 16px;border:1px solid #ddd;border-radius:12px;overflow:auto}"
        ".lab-steps li{display:flex;align-items:center;flex-direction:column;gap:6px;text-align:center;color:#777;min-width:72px;font-size:12px}"
        ".lab-steps li span{display:grid;place-items:center;width:30px;height:30px;border-radius:50%;border:1px solid #aaa}"
        ".lab-steps li.done span,.lab-steps li.current span{background:#900b20;color:white;border-color:#900b20}"
        ".lab-steps li.done,.lab-steps li.current{color:#740b20;font-weight:700}"
        "@media(prefers-color-scheme:dark){.lab-steps{border-color:#444;background:#202124}.lab-steps li{color:#bbb}.lab-steps li.done,.lab-steps li.current{color:#ffb6c3}}"
        "</style>"
        + f'<ol class="lab-steps" aria-label="ขั้นตอนห้องปฏิบัติการ">{"".join(nodes)}</ol>',
        unsafe_allow_html=True,
    )


def _move(case, step):
    case["lab_step"] = step
    st.rerun()


def _footer_navigation(case, can_continue=True):
    step = int(case.get("lab_step", 1))
    left, right = st.columns(2)
    if step > 1 and left.button("ย้อนกลับ", key=f"lab_back_{step}"):
        _move(case, step - 1)
    if step < len(STEPS):
        if right.button("ถัดไป", key=f"lab_next_{step}", type="primary", disabled=not can_continue):
            _move(case, step + 1)


def _init(case):
    case.setdefault("lab_step", 1)
    case.setdefault("lab_assessment_type", None)
    case.setdefault("lab_people", {"A": {"patient": {}, "tests": {}, "methods": {}}})
    case.setdefault("lab_results", {})
    case.setdefault("lab_controls", {})
    case.setdefault("lab_genotypes", {})
    case.setdefault("lab_confirmations", {})
    case.setdefault("lab_inheritance", {})
    case.setdefault("lab_saved_input_digests", {})


def _assessment_selection(case):
    st.subheader("1 · Assessment Selection")
    st.caption("เมื่อปิด Stand-alone Mode สามารถกรอกผล PCR ด้วยตนเองหรืออัปโหลดไฟล์ CSV ได้")
    choice = st.radio("รูปแบบการประเมิน", ["Individual", "Couple"], horizontal=True,
                      index=["Individual", "Couple"].index(case["lab_assessment_type"])
                      if case.get("lab_assessment_type") in {"Individual", "Couple"} else None,
                      format_func=lambda value: "ประเมินรายบุคคล · Individual" if value == "Individual" else "ประเมินเป็นคู่ · Couple",
                      key="lab_assessment_choice")
    if choice != case.get("lab_assessment_type"):
        case["lab_assessment_type"] = choice
        if choice == "Individual":
            case["lab_people"].pop("B", None)
        else:
            case["lab_people"].setdefault("B", {"patient": {}, "tests": {}, "methods": {}})
        _invalidate(case, "assessment")
    st.caption("โหมดห้องปฏิบัติการบันทึกข้อมูลแยกจาก Stand-alone Mode")
    return choice is not None


def _invalidate(case, changed):
    if changed in {"assessment", "patients", "tests"}:
        case["lab_input_epoch"] = case.get("lab_input_epoch", 0) + 1
        case["lab_results"] = {}
        case["lab_controls"] = {}
        case["lab_saved_input_digests"] = {}
    if changed in {"assessment", "patients", "tests", "results"}:
        case["lab_genotype_epoch"] = case.get("lab_genotype_epoch", 0) + 1
        case["lab_genotypes"] = {}
        case["lab_confirmations"] = {}
        case["lab_inheritance"] = {}
        case.pop("lab_report_payload", None)
    elif changed == "genotypes":
        case["lab_inheritance"] = {}
        case.pop("lab_report_payload", None)


def _patient_setup(case):
    st.subheader("2 · Person A & B Input")
    old_digest = case.get("lab_setup_digest")
    people = _people(case)
    for person in people:
        with st.container(border=True):
            st.markdown(f"### Person {person}")
            current = case["lab_people"].setdefault(person, {"patient": {}, "tests": {}, "methods": {}})
            patient = current.setdefault("patient", {})
            id_col, name_col, age_col = st.columns(3)
            sample = id_col.text_input("Sample ID", value=patient.get("sample_id", ""), key=f"lab_sample_{person}")
            name = name_col.text_input("Patient name/identifier", value=patient.get("identifier", ""), key=f"lab_identifier_{person}")
            age = age_col.text_input("ข้อมูลอายุ (ถ้ามี)", value=patient.get("age", ""), key=f"lab_age_{person}")
            patient.update(sample_id=sample.strip(), identifier=name.strip(), age=age.strip())
            tests, methods = {}, {}
            for gene in ("alpha", "beta"):
                enabled = st.checkbox(f"ส่งตรวจ {LAB_GENES[gene]}", value=current.get("tests", {}).get(gene, False), key=f"lab_test_{person}_{gene}")
                tests[gene] = enabled
                if enabled:
                    choices = LAB_METHODS[gene]
                    old_method = current.get("methods", {}).get(gene)
                    method = st.selectbox(f"วิธีตรวจ {gene}", choices,
                                          index=choices.index(old_method) if old_method in choices else 0,
                                          key=f"lab_method_{person}_{gene}")
                    methods[gene] = method
            current["tests"], current["methods"] = tests, methods
    setup_digest = evidence_digest({person: {
        "sample_id": case["lab_people"][person]["patient"].get("sample_id"),
        "tests": case["lab_people"][person]["tests"],
        "methods": case["lab_people"][person]["methods"],
    } for person in people})
    if old_digest is not None and setup_digest != old_digest:
        _invalidate(case, "tests")
    case["lab_setup_digest"] = setup_digest
    valid = bool(people) and all(
        case["lab_people"][p]["patient"].get("sample_id")
        and any(case["lab_people"][p]["tests"].values())
        and all(not enabled or gene in case["lab_people"][p]["methods"]
                for gene, enabled in case["lab_people"][p]["tests"].items())
        for p in people
    )
    if not valid:
        st.info("ระบุ Sample ID และเลือกระบบยีน/วิธีตรวจอย่างน้อยหนึ่งระบบต่อบุคคล")
    elif len({case["lab_people"][p]["patient"]["sample_id"] for p in people}) != len(people):
        st.error("รหัสตัวอย่างของบุคคล A และ B ต้องไม่ซ้ำกัน")
        return False
    return valid


def _measurement_digest(rows):
    # Interpretation and adjudication are downstream of the assay controls.
    return evidence_digest([{k: v for k, v in row.items()
                             if k not in {"adjudication_reason", "lab_interpretation"}} for row in rows])


def _current_controls(case, person, gene):
    rows = case["lab_results"].get(person, {}).get(gene, [])
    controls = case["lab_controls"].get(person, {}).get(gene, {})
    if rows and controls.get("evidence_digest") == _measurement_digest(rows):
        return controls
    return {}


def _store_rows(case, person, gene, rows):
    old = case["lab_results"].setdefault(person, {}).get(gene, [])
    if _measurement_digest(rows) != _measurement_digest(old):
        case["lab_results"][person][gene] = rows
        case["lab_controls"].setdefault(person, {}).pop(gene, None)
        _invalidate(case, "results")


def _record_controls(case, person, gene, rows):
    digest = _measurement_digest(rows)
    controls = _current_controls(case, person, gene)
    key = f"{person}_{gene}_{digest}"
    run = rows[0].get("run_id") or "ไม่ระบุรหัสรอบ"
    st.caption(f"Controls · {rows[0]['sample_id']} · {run} · {len(rows)} target(s)")
    left, right = st.columns(2)
    selections = {}
    for name, column in (("positive", left), ("negative", right)):
        selections[name] = column.selectbox(f"{name.capitalize()} control", CONTROL_CALLS,
                                             index=CONTROL_CALLS.index(controls.get(name, "Pending")),
                                             key=f"lab_{name}_control_{key}")
    if "Not applicable" in selections.values():
        selections["sop_basis"] = st.text_input("SOP ที่ระบุว่าไม่ต้องใช้ control นี้",
                                                 controls.get("sop_basis", ""), key=f"lab_control_sop_{key}").strip()
    complete = "Pending" not in selections.values() and selections.get("sop_basis", True)
    recorded = dict(selections, evidence_digest=digest, run_id=rows[0].get("run_id", ""))
    if st.button("บันทึก Controls ของผลชุดนี้", key=f"lab_save_controls_{person}_{gene}", disabled=not complete):
        if controls != recorded:
            case["lab_controls"].setdefault(person, {})[gene] = recorded
            _invalidate(case, "results")
        controls = recorded
    if "Failed" in selections.values():
        st.error("Control ไม่ผ่าน · ให้ทบทวนรอบตรวจ")
    if controls != recorded:
        st.info("กรุณาบันทึกสถานะ controls สำหรับข้อมูลชุดปัจจุบัน")
    return complete and controls == recorded


def _pcr_results_input(case):
    st.subheader("3 · PCR Result Input")
    st.caption("บันทึกผลแต่ละรอบ แล้วระบุผล controls ของรอบนั้น")
    epoch = case.get("lab_input_epoch", 0)
    ready = True
    for person in _people(case):
        profile = case["lab_people"][person]
        for gene, method in profile["methods"].items():
            key = f"{person}_{gene}_{epoch}"
            sample = profile["patient"]["sample_id"]
            saved = case["lab_results"].get(person, {}).get(gene, [])
            source = saved[0].get("data_entry_source", "manual") if saved else "manual"
            with st.expander(f"Person {person} · {gene} · {method}", expanded=True):
                mode = st.radio("วิธีนำเข้าผล", ["manual", "csv_import"], index=int(source == "csv_import"),
                                format_func={"manual": "กรอกเอง", "csv_import": "CSV"}.get,
                                horizontal=True, key=f"lab_entry_{key}")
                reference = None
                if method != "Sequencing":
                    stored_sop = (saved[0].get("band_reference") or {}) if saved else {}
                    sop = st.text_input("SOP ID/Revision (ถ้าใช้เทียบ band)", stored_sop.get("sop_id", ""),
                                        key=f"lab_sop_{key}").strip()
                    if sop:
                        left, right = st.columns(2)
                        low = left.number_input("SOP min bp", min_value=0.0, value=float(stored_sop.get("min_bp", 0)), key=f"lab_sop_min_{key}")
                        high = right.number_input("SOP max bp", min_value=0.0, value=float(stored_sop.get("max_bp", 0)), key=f"lab_sop_max_{key}")
                        if not 0 < low <= high <= 1_000_000:
                            st.warning("กรุณาระบุช่วง bp ตาม SOP")
                            ready = False
                            continue
                        reference = dict(method=method, sop_id=sop, min_bp=low, max_bp=high)

                if mode == "manual":
                    targets = available_targets(gene, method)
                    prior = {row["target_code"]: row for row in saved} if source == mode else {}
                    run = st.text_input("รหัสรอบตรวจ (Run ID)", saved[0].get("run_id", "") if prior else "",
                                        key=f"lab_run_{key}").strip()
                    choices = st.multiselect("Targets ใน panel นี้", targets, default=list(prior) if prior else targets,
                                             format_func=lambda code: f"{code} · {PANEL.at[code, 'common_name']}",
                                             key=f"lab_targets_{key}")
                    draft = []
                    for target in choices:
                        row = prior.get(target, {})
                        columns = st.columns([2.2, 1.5, 1])
                        status = columns[1].selectbox("Result", LAB_CALLS, index=LAB_CALLS.index(row.get("result", LAB_CALLS[0])),
                                                      key=f"lab_result_{person}_{gene}_{target}_{epoch}")
                        bp = None
                        if method != "Sequencing":
                            bp = columns[2].number_input("Observed bp", min_value=0.0, max_value=1_000_000.0,
                                                         value=float(row.get("observed_bp") or 0), step=1.0,
                                                         key=f"lab_bp_{person}_{gene}_{target}_{epoch}") or None
                        lane = columns[0].text_input(f"{target} · Lane", row.get("lane", ""),
                                                     key=f"lab_lane_{person}_{gene}_{target}_{epoch}")
                        draft.append(dict(sample_id=sample, person=person, gene=gene, method=method, run_id=run,
                                          target_code=target, result=status, observed_bp=bp, lane=lane.strip(),
                                          band_reference=reference, data_entry_source=mode))
                    if st.button("บันทึกผล PCR", key=f"lab_save_results_{person}_{gene}", disabled=not draft):
                        _store_rows(case, person, gene, draft)
                        st.rerun()
                    dirty = not saved or _measurement_digest(draft) != _measurement_digest(saved)
                else:
                    uploaded = st.file_uploader("นำเข้าผลจาก CSV", type=["csv"], key=f"lab_csv_{key}")
                    file_id = uploaded.file_id if uploaded is not None else None
                    import_key = f"{person}:{gene}"
                    if st.button("นำเข้า CSV", key=f"lab_import_{person}_{gene}", disabled=uploaded is None):
                        try:
                            imported = parse_csv(uploaded.getvalue(), {person: {"sample_id": sample, "methods": {gene: method}}})
                        except ValueError as exc:
                            st.error(str(exc))
                            ready = False
                            continue
                        rows = [dict(row, method=method, band_reference=reference, data_entry_source=mode)
                                for row in imported]
                        # Two uploads with identical calls may represent separate runs.
                        if not rows[0]["run_id"]:
                            for row in rows:
                                row["source_upload_id"] = file_id
                        _store_rows(case, person, gene, rows)
                        case["lab_saved_input_digests"][import_key] = file_id
                        st.rerun()
                    dirty = (not saved or source != mode or reference != saved[0].get("band_reference")
                             or (file_id is not None and file_id != case["lab_saved_input_digests"].get(import_key)))
                if dirty:
                    st.info("บันทึกผล PCR ชุดปัจจุบันก่อนยืนยัน controls")
                    ready = False
                else:
                    controls_saved = _record_controls(case, person, gene, saved)
                    ready = ready and controls_saved
    return ready


def _analysis(case):
    st.subheader("4 · PCR Analysis & Allele Identification")
    any_rows = False
    for person in _people(case):
        for gene, rows in case["lab_results"].get(person, {}).items():
            any_rows = True
            st.markdown(f"#### Person {person} · {LAB_GENES[gene]}")
            try:
                reviewed = review_rows(rows)
            except ValueError as exc:
                reviewed = [dict(row, needs_review=True, band_comparison=f"SOP review required: {exc}") for row in rows]
            detected = []
            for raw, row in zip(rows, reviewed):
                key = f"{person}_{gene}_{row['target_code']}_{_measurement_digest([raw])}"
                changed = False
                if row.get("band_discrepancy"):
                    reason = st.text_input(f"{row['target_code']} · เหตุผลและหลักฐานที่ยืนยันผลเมื่อขนาดแถบขัดแย้ง",
                                           raw.get("adjudication_reason", ""), key=f"lab_band_reason_{key}").strip()
                    if reason != raw.get("adjudication_reason", ""):
                        raw["adjudication_reason"] = reason
                        changed = True
                if row["target_code"] == "CAP40_43" and row["result"] == "Detected":
                    previous = raw.get("lab_interpretation", {})
                    decision = st.selectbox("ผลทบทวน CAP40_43 ของห้องปฏิบัติการ", CAP_DECISIONS,
                                            index=CAP_DECISIONS.index(previous.get("decision", "Pending")),
                                            key=f"lab_cap_decision_{key}")
                    basis = st.text_input("หลักฐานและเลขที่รายงานสำหรับ CAP40_43", previous.get("basis", ""),
                                          key=f"lab_cap_basis_{key}").strip()
                    interpretation = dict(decision=decision, basis=basis)
                    if interpretation != previous:
                        raw["lab_interpretation"] = interpretation
                        changed = True
                if changed:
                    _invalidate(case, "results")
                    row, = review_rows([raw])
                source = PANEL.loc[row["target_code"]].to_dict()
                display = {"Result": row["result"], "Target": row["target_code"],
                           "Gene": source["gene"], "Variant": source["common_name"],
                           "Variant class": source["variant_class"], "HGVS (catalog)": source["hgvs"],
                           "Catalog interpretation": source["interpretation"],
                           "Observed bp": row.get("observed_bp"),
                           "Band comparison": row.get("band_comparison"),
                           "Review required": row.get("needs_review", False),
                           "Evidence source": row.get("data_entry_source", "manual")}
                st.write(display)
                if row["result"] == "Detected":
                    detected.append(row["target_code"])
            controls = _current_controls(case, person, gene)
            if controls.get("positive") not in {"Passed", "Not applicable"} or controls.get("negative") not in {"Passed", "Not applicable"}:
                st.warning("Controls ยังไม่ผ่านหรือยังไม่ครบ · การระบุ Allele อยู่ระหว่างรอยืนยัน")
            elif detected:
                st.success("ตรวจพบ target: " + ", ".join(detected) + " · เป็นผลระดับ target ยังไม่ใช่ genotype/zygosity")
            else:
                st.info("ไม่มี target ที่บันทึกเป็น Detected · ไม่อนุมานว่าเป็นอัลลีลปกติ")
    if not any_rows:
        st.info("ยังไม่มีผล PCR ให้ทบทวน")


def _gel_viewer(case):
    st.subheader("5 · Virtual PCR Gel Viewer")
    st.warning("ภาพ schematic เป็นภาพประกอบจากผลที่บันทึก ไม่ใช่หลักฐาน gel จริงหรือผลการทดลอง")
    actual = st.file_uploader("แนบภาพ gel จริง (ถ้ามี)", type=["png", "jpg", "jpeg", "tif", "tiff"], key="lab_actual_gel")
    if actual:
        st.image(actual, caption="ภาพ gel ที่ผู้ใช้แนบ · ตรวจสอบต้นฉบับและ lane ด้วยผู้ปฏิบัติงาน")
    gel_methods = {method for p in _people(case) for gene, method in case["lab_people"][p]["methods"].items()
                   if case["lab_people"][p]["tests"].get(gene) and method != "Sequencing"}
    if not gel_methods:
        st.info("การตรวจที่เลือกไม่สร้าง gel image · สามารถข้ามขั้นตอนนี้ได้")
        if st.button("ข้าม Virtual Gel Viewer", key="lab_skip_gel"):
            _move(case, 6)
        return
    lanes = ['<div class="gel-lane gel-label">Ladder</div>']
    ladder = '<div class="gel-lane">' + "".join('<i></i>' for _ in range(8)) + "</div>"
    lanes.append(ladder)
    for person in _people(case):
        for gene, rows in case["lab_results"].get(person, {}).items():
            for row in rows:
                detected = row["result"] == "Detected"
                band = '<b></b>' if detected else ''
                lanes.append(f'<div class="gel-lane"><strong>{html.escape(person)} · {html.escape(row["target_code"])}</strong>{band}</div>')
        for gene in case["lab_people"][person]["methods"]:
            controls = case["lab_controls"].get(person, {}).get(gene, {})
            lanes.append(f'<div class="gel-lane"><strong>{person} positive control</strong>{"<b></b>" if controls.get("positive") == "Passed" else ""}</div>')
            lanes.append(f'<div class="gel-lane"><strong>{person} negative control</strong>{"<b></b>" if controls.get("negative") == "Passed" else ""}</div>')
    st.html('<style>.gel-schematic{display:grid;grid-template-columns:repeat(auto-fit,minmax(90px,1fr));gap:6px;background:#20262e;padding:16px;border-radius:10px;color:#fff}.gel-lane{height:130px;background:#253644;border:1px solid #91a4b3;border-radius:4px;position:relative;display:flex;justify-content:center;align-items:flex-end;padding:4px;font-size:10px;text-align:center;overflow:hidden}.gel-lane i,.gel-lane b{position:absolute;left:10%;right:10%;height:3px;background:#aee8ff;box-shadow:0 0 8px #8df}.gel-lane i:nth-child(1){top:12%}.gel-lane i:nth-child(2){top:22%}.gel-lane i:nth-child(3){top:32%}.gel-lane i:nth-child(4){top:42%}.gel-lane i:nth-child(5){top:52%}.gel-lane i:nth-child(6){top:62%}.gel-lane i:nth-child(7){top:72%}.gel-lane i:nth-child(8){top:82%}.gel-lane b{top:50%;background:#ffe384;box-shadow:0 0 8px #ffd54f}</style><div class="gel-schematic">'+"".join(lanes)+'</div>')
    st.caption("ตำแหน่งแถบใน schematic ไม่ได้คำนวณจาก molecular weight และไม่ใช้ยืนยันขนาด amplicon")


def _genotype_options(case, person, gene):
    rows = case["lab_results"].get(person, {}).get(gene, [])
    controls = _current_controls(case, person, gene)
    passes = {"Passed", "Not applicable"}
    if controls.get("positive") not in passes or controls.get("negative") not in passes:
        return []
    if "Not applicable" in controls.values() and not controls.get("sop_basis"):
        return []
    try:
        reviewed = review_rows(rows)
    except ValueError:
        return []
    return compatible_genotypes(gene, reviewed, independent_report=True)


def _confirmation_digest(case, person, gene, entry):
    return evidence_digest({
        "rows": case["lab_results"].get(person, {}).get(gene, []),
        "controls": _current_controls(case, person, gene),
        "genotype": entry.get("genotype_label"),
        "reference": entry.get("evidence_reference"),
    })


def _lab_confirmed(case, person, gene):
    entry = case["lab_genotypes"].get(person, {}).get(gene, {})
    return (entry.get("status") == "Resolved"
            and entry.get("genotype_label") in _genotype_options(case, person, gene)
            and bool(entry.get("evidence_reference", "").strip())
            and case["lab_confirmations"].get(person, {}).get(gene) is True
            and entry.get("confirmation_digest") == _confirmation_digest(case, person, gene, entry))


def _genotype_review(case):
    st.subheader("6 · Genotype Construction & Validation")
    st.caption("ยืนยันจีโนไทป์และ phase จากรายงานห้องปฏิบัติการของตัวอย่างนี้")
    epoch = case.get("lab_genotype_epoch", 0)
    ready = True
    for person in _people(case):
        for gene in case["lab_people"][person]["methods"]:
            with st.container(border=True):
                st.markdown(f"#### Person {person} · {LAB_GENES[gene]}")
                state = case["lab_genotypes"].setdefault(person, {}).get(gene, {})
                options = _genotype_options(case, person, gene)
                allowed_states = GENOTYPE_STATES if options else ["Pending confirmation", "Unresolved", "Ambiguous"]
                rows = case["lab_results"].get(person, {}).get(gene, [])
                if not options:
                    st.warning("ทบทวน controls, ผล target, ความสอดคล้องของแถบ และการแปลผลราย variant ก่อนยืนยัน")
                elif not any(row["result"] == "Detected" for row in rows):
                    st.info("แผงตรวจนี้ไม่พบ target ที่ทดสอบ ต้องมีรายงานยืนยันจีโนไทป์จากหลักฐานเพิ่มเติมก่อนเลือก Resolved")
                previous = state.get("status")
                status = st.selectbox("Interpretation status", allowed_states,
                                      index=allowed_states.index(previous) if previous in allowed_states else 0,
                                      key=f"lab_gt_status_{person}_{gene}_{epoch}")
                entry = {"status": status, "method": "PCR laboratory review"}
                confirmed = False
                if status == "Resolved":
                    previous_label = state.get("genotype_label")
                    label = st.selectbox("จีโนไทป์ตามรายงานยืนยัน", options,
                                         index=options.index(previous_label) if previous_label in options else None,
                                         placeholder="เลือกจีโนไทป์ที่สอดคล้องกับหลักฐาน",
                                         key=f"lab_gt_label_{person}_{gene}_{epoch}")
                    reference = st.text_input("เลขที่รายงานยืนยันจีโนไทป์และหลักฐาน zygosity/phase",
                                              state.get("evidence_reference", ""),
                                              key=f"lab_gt_evidence_{person}_{gene}_{epoch}").strip()
                    entry.update(genotype_label=label, normalized_genotype=genotype_text(gene, label),
                                 evidence_reference=reference)
                    signature = _confirmation_digest(case, person, gene, entry)
                    confirmed = st.checkbox("ยืนยันว่าได้ตรวจรายงานต้นทางและความสอดคล้องกับข้อมูล PCR แล้ว",
                                            value=state.get("confirmation_digest") == signature,
                                            disabled=not (label and reference),
                                            key=f"lab_gt_confirm_{person}_{gene}_{epoch}_{signature}")
                    if confirmed and label and reference:
                        entry["confirmation_digest"] = signature
                else:
                    entry["genotype_label"] = None
                    entry["reason"] = st.text_input("เหตุผล/หมายเหตุการทบทวน", value=state.get("reason", ""),
                                                    key=f"lab_gt_reason_{person}_{gene}_{epoch}")
                case["lab_confirmations"].setdefault(person, {})[gene] = confirmed
                case["lab_genotypes"][person][gene] = entry
                if entry != state:
                    _invalidate(case, "genotypes")
                ready = ready and (status in {"Unresolved", "Ambiguous"} or _lab_confirmed(case, person, gene))
    return ready


def _prepare_inheritance(case):
    results = {}
    couple = case.get("lab_assessment_type") == "Couple"
    for gene in ("alpha", "beta"):
        if couple and all(case["lab_people"][p]["tests"].get(gene) and _lab_confirmed(case, p, gene)
                          for p in ("A", "B")):
            a, b = (case["lab_genotypes"][p][gene]["genotype_label"] for p in ("A", "B"))
            results[gene] = inheritance_assessment(gene, a, b, data_entry_source="laboratory_confirmed_genotype")
        else:
            results[gene] = {"status": "unavailable", "outcomes": [], "raw_outcomes": [],
                             "total_probability": None, "rule_version": RULE_VERSION,
                             "validation_status": VALIDATION_STATUS}
    case["lab_inheritance"] = results
    return results


def _matching(case):
    st.subheader("7 · Genotype Matching & Inheritance")
    if case.get("lab_assessment_type") != "Couple":
        st.info("Individual Assessment ไม่มี Person B จึงไม่แสดง Punnett Square หรือคำนวณความเสี่ยงของบุตร")
        return
    results = _prepare_inheritance(case)
    from thalab.molecular_ui import _render_genetic_system_assessment
    display_genotypes = {}
    for person in _people(case):
        display_genotypes[person] = {}
        for gene, entry in case["lab_genotypes"].get(person, {}).items():
            display_genotypes[person][gene] = dict(
                entry, status="Confirmed" if entry.get("status") == "Resolved" else entry.get("status")
            )
    adapted = {
        "standalone_patients": {p: case["lab_people"][p]["patient"] for p in _people(case)},
        "standalone_genotypes": display_genotypes,
        "standalone_confirmations": case["lab_confirmations"],
        "standalone_interpretations": {
            p: {gene: interpret_genotype(gene, case["lab_genotypes"].get(p, {}).get(gene, {}).get("genotype_label"))
                for gene in ("alpha", "beta")} for p in _people(case)
        },
    }
    for gene, result in results.items():
        _render_genetic_system_assessment(adapted, gene, result)


def _risk_results(case):
    st.subheader("8 · Genetic Risk Results")
    if case.get("lab_assessment_type") != "Couple":
        st.info("ไม่มีการคำนวณ offspring risk ใน Individual Assessment")
        return
    results = _prepare_inheritance(case)
    from thalab.molecular_ui import _render_clinical_warning_summary, _render_offspring_probability_bars
    missing = [gene for gene, value in results.items() if value.get("status") != "resolved"]
    _render_clinical_warning_summary(results, missing)
    for gene, value in results.items():
        st.markdown(f"#### {LAB_GENES[gene]}")
        if value.get("status") != "resolved":
            st.info("Genotype ของผู้ปกครองไม่ครบ/ยังไม่ resolved · ไม่มีการคำนวณความน่าจะเป็นสำหรับระบบนี้")
            continue
        _render_offspring_probability_bars(value["outcomes"])
        st.caption(f"รวม {value['total_probability']:g}% · กฎ {value['rule_version']} · ต้องทบทวนโดยผู้เชี่ยวชาญ")


def _summary_report(case):
    st.subheader("9 · Summary & Report")
    if case.get("lab_assessment_type") == "Couple":
        _prepare_inheritance(case)
    summary = {"assessment_type": case.get("lab_assessment_type"), "mode": "laboratory",
               "people": case.get("lab_people"), "pcr_results": case.get("lab_results"),
               "controls": case.get("lab_controls"), "genotypes": case.get("lab_genotypes"),
               "inheritance": case.get("lab_inheritance", {}), "rule_version": RULE_VERSION,
               "validation_status": VALIDATION_STATUS, "panel": PANEL_PROVENANCE,
               "clinical_review_status": "Draft · ต้องทบทวนโดยผู้เชี่ยวชาญ",
               "predefined_review_guidance": [
                   "ทบทวน Genotype, หลักฐาน assay และ phase โดยผู้เชี่ยวชาญ",
                   "พิจารณา Genetic counseling ก่อนใช้ผลประกอบการวางแผนครอบครัว",
               ],
               "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
               "limitations": ["การไม่พบ target ไม่ยืนยัน wild type", "ต้องยืนยัน genotype และ phase",
                               "ข้อมูล assay และช่วง band ต้องผ่าน local SOP", "ไม่ใช่การวินิจฉัยทางคลินิก"]}
    case["lab_report_payload"] = summary
    for person in _people(case):
        info = case["lab_people"][person]
        st.markdown(f"### Person {person} · {info['patient'].get('sample_id', '')}")
        for gene, enabled in info["tests"].items():
            if enabled:
                genotype = case["lab_genotypes"].get(person, {}).get(gene, {})
                st.write(f"{LAB_GENES[gene]} · {genotype.get('status', 'Pending confirmation')} · {genotype.get('normalized_genotype', 'ยังไม่มี Genotype ที่ยืนยัน')}")
    if case.get("lab_assessment_type") == "Couple":
        for gene, result in case.get("lab_inheritance", {}).items():
            st.markdown(f"#### {LAB_GENES[gene]}")
            if result.get("status") == "resolved":
                for outcome in result["outcomes"]:
                    interp = outcome["interpretation"]
                    st.write(f"{outcome['genotype']} · {outcome['probability']:g}% · {interp.get('phenotype')} · {interp.get('rule_id')}")
            else:
                st.write("ยังไม่คำนวณ · Genotype parental ไม่ครบหรือยังไม่ได้ยืนยัน")
    st.caption(f"Rule version {RULE_VERSION} · {VALIDATION_STATUS} · clinical review required")
    st.download_button("ส่งออก JSON", data=json.dumps(summary, ensure_ascii=False, indent=2),
                       file_name="thalink_laboratory_assessment.json", mime="application/json", key="lab_json_export")
    sections = [("Assessment", [f"Type: {summary['assessment_type']}", f"Rule: {RULE_VERSION}",
                                f"Panel: {PANEL_PROVENANCE['revision']}", PANEL_PROVENANCE["review_scope"]])]
    for person in _people(case):
        info = case["lab_people"][person]
        lines = [f"Sample ID: {info['patient'].get('sample_id', '')}"]
        for gene, method in info["methods"].items():
            entry = case["lab_genotypes"][person][gene]
            controls = _current_controls(case, person, gene)
            lines.append(f"{gene} · {method} · {entry['status']} · {entry.get('normalized_genotype') or 'Unresolved'}")
            lines.append(f"Evidence: {entry.get('evidence_reference') or entry.get('reason') or 'Unspecified'}")
            lines.append(f"Run: {controls.get('run_id') or 'Unspecified'} · Positive: {controls.get('positive')} · Negative: {controls.get('negative')}")
            if controls.get("sop_basis"):
                lines.append(f"Control SOP: {controls['sop_basis']}")
            for row in review_rows(case["lab_results"][person][gene]):
                lines.append(f"{row['target_code']} · {row['result']}")
                if row.get("observed_bp") is not None:
                    sop = row.get("band_reference") or {}
                    lines.append(f"{row['observed_bp']:g} bp · {row['band_comparison']} · SOP {sop.get('sop_id', 'Unspecified')}")
                if row.get("adjudication_reason"):
                    lines.append(f"Band review: {row['adjudication_reason']}")
                if row.get("lab_interpretation"):
                    interp = row["lab_interpretation"]
                    lines.append(f"Variant review: {interp['decision']} · {interp['basis']}")
        sections.append((f"Person {person}", lines))
    if case.get("lab_assessment_type") == "Couple":
        for gene, result in case.get("lab_inheritance", {}).items():
            lines = []
            if result.get("status") == "resolved":
                lines = [f"{row['genotype']} · {row['probability']:g}% · {row['interpretation'].get('phenotype')}"
                         for row in result["outcomes"]]
            else:
                lines = ["No inheritance calculation; parental genotype unresolved or unconfirmed."]
            sections.append((f"{LAB_GENES[gene]} reproductive risk", lines))
    sections.append(("Predefined review guidance", summary["predefined_review_guidance"]))
    sections.append(("Limitations", summary["limitations"]))
    st.download_button(
        **report_download_options("ThalLink Laboratory Assessment", summary["clinical_review_status"],
                                  sections, "thalink_laboratory_assessment.pdf", "ดาวน์โหลด PDF"),
        key="lab_pdf_export",
    )


def render_laboratory(case):
    _init(case)
    step = int(case.get("lab_step", 1))
    assays = [(p, g) for p in _people(case) for g in case["lab_people"][p]["methods"]]
    if step > 3 and any(not _current_controls(case, p, g) for p, g in assays):
        _invalidate(case, "results")
        case["lab_step"] = step = 3
    if step > 6 and any(case["lab_genotypes"].get(p, {}).get(g, {}).get("status") not in {"Unresolved", "Ambiguous"}
                        and not _lab_confirmed(case, p, g) for p, g in assays):
        _invalidate(case, "genotypes")
        case["lab_step"] = step = 6
    st.markdown("### Laboratory Workflow · PCR Allele Matching")
    _stepper(step)
    valid = True
    if step == 1:
        valid = _assessment_selection(case)
    elif step == 2:
        valid = _patient_setup(case)
    elif step == 3:
        valid = _pcr_results_input(case)
    elif step == 4:
        _analysis(case)
    elif step == 5:
        _gel_viewer(case)
    elif step == 6:
        valid = _genotype_review(case)
    elif step == 7:
        _matching(case)
    elif step == 8:
        _risk_results(case)
    elif step == 9:
        _summary_report(case)
    _footer_navigation(case, valid)
