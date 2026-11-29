from __future__ import annotations
from datetime import datetime
import html
from typing import Any
import streamlit as st
from thalab.pcr_workflow import (CALLS, GENOTYPES, METHODS, PANEL, available_targets,
                                 evidence_digest, parse_csv, review_rows)
from thalab.standalone_genetics import RULE_VERSION, VALIDATION_STATUS, genotype_text, inheritance_assessment, interpret_genotype, normalize_genotype
from thalab.pdf_report import report_download_options
from thalab.reporting import to_json_bytes

MODE_LABELS = {
    "Individual": ":material/person_outline:  \n**ประเมินรายบุคคล**  \n*Individual Assessment*  \nสำหรับวิเคราะห์ผลตรวจทางอณูพันธุศาสตร์ของผู้รับบริการหนึ่งคน  \n\n- ระบุ Allele และ Genotype\n- แปลผลสถานะโรคและพาหะ\n- จัดทำรายงานรายบุคคล",
    "Couple": ":material/group:  \n**ประเมินเป็นคู่**  \n*Couple Assessment*  \nสำหรับประเมินความเสี่ยงการถ่ายทอดโรคธาลัสซีเมียสู่บุตร  \n\n- วิเคราะห์ Genotype ของทั้งสองบุคคล\n- คำนวณความน่าจะเป็นของการถ่ายทอด\n- แจ้งเตือนความเสี่ยงที่สำคัญทางคลินิก",
}
GENE_LABELS = {"alpha": "α-globin · HBA1/HBA2", "beta": "β-globin · HBB"}
STEP_NAMES = {1: "รูปแบบการประเมิน", 3: "ระบุ Allele / Genotype", 4: "แปลผล Genotype", 5: "ประเมินการถ่ายทอด", 6: "สรุปผลและรายงาน"}
def _people(case):
    return ["A", "B"] if case.get("standalone_assessment_type") == "Couple" else ["A"]


def _steps(case):
    return [1, 3, 4, 5, 6] if case.get("standalone_assessment_type") == "Couple" else [1, 3, 4, 6]


def _go(case, step):
    case["standalone_step"] = step
    st.rerun()


def _stepper(case):
    ids = _steps(case)
    step = case.get("standalone_step", 1)
    current = ids.index(step) if step in ids else 0
    entries = []
    for i, key in enumerate(ids):
        state = "done" if i < current else "current" if i == current else "pending"
        mark = "&#10003;" if state == "done" else str(i + 1)
        aria = ' aria-current="step"' if state == "current" else ""
        entries.append(f'<li class="{state}"{aria}><span class="pcr-step-node">{mark}</span><span>{html.escape(STEP_NAMES[key])}</span></li>')
    n = len(ids)
    st.markdown(f'<ol class="pcr-progress pcr-count-{n}" aria-label="ขั้นตอนการประเมิน">{"".join(entries)}</ol>', unsafe_allow_html=True)
    st.markdown(f'<style>.pcr-progress.pcr-count-{n}{{grid-template-columns:repeat({n},minmax(0,1fr))}}@media(max-width:1100px){{.pcr-progress.pcr-count-{n}{{grid-template-columns:repeat(3,minmax(0,1fr))}}}}</style>', unsafe_allow_html=True)


def _actions(case, back, target, caption, disabled=False):
    left, right = st.columns(2)
    if back and left.button("ย้อนกลับ", icon=":material/arrow_back:", key=f"standalone_back_{case['standalone_step']}"):
        _go(case, back)
    if right.button(caption, icon=":material/arrow_forward:", type="primary", key=f"standalone_next_{case['standalone_step']}", disabled=disabled, width="stretch"):
        _go(case, target)


def _selection(case):
    st.caption("กรุณาเลือกจำนวนผู้รับบริการที่ต้องการประเมิน")
    with st.container(key="pcr_assessment"):
        previous = case.get("standalone_assessment_type")
        mode = st.radio("รูปแบบการประเมิน", ["Individual", "Couple"], index=["Individual", "Couple"].index(previous) if previous in {"Individual", "Couple"} else None, horizontal=True, format_func=MODE_LABELS.get, label_visibility="collapsed", key="standalone_assessment_choice")
    with st.container(key="pcr_bottom_action"):
        left, right = st.columns([1, 1])
        left.markdown(f"ขั้นตอนที่ 1 จาก {len(_steps(case))}")
        if right.button("เริ่มการประเมิน →", type="primary", icon=":material/arrow_forward:", key="standalone_start", disabled=mode not in MODE_LABELS, width="stretch"):
            if previous != mode:
                case["standalone_genotypes"] = {}
                case["standalone_confirmations"] = {}
                case.pop("standalone_interpretations", None)
                case.pop("standalone_inheritance", None)
                case.pop("standalone_report", None)
                case.pop("standalone_genotype_digest", None)
                for person in ("A", "B"):
                    for gene in ("alpha", "beta"):
                        for prefix in ("status", "method", "direct", "a1", "a2", "review"):
                            st.session_state.pop(f"standalone_{prefix}_{person}_{gene}", None)
            case["standalone_assessment_type"] = mode
            case["standalone_step"] = 3
            st.rerun()
    st.html('<div class="pcr-grow" aria-hidden="true"></div>')


def _entry_screen(case):
    st.caption("กรอกตามผลตรวจที่มีอยู่ ไม่ต้องระบุวิธี PCR ระบบจะไม่ตีความ Unknown หรือข้อมูลที่ไม่ครบเป็นความเสี่ยง 0%")
    people = _people(case)
    columns = st.columns(len(people))
    values = {}
    for person, col in zip(people, columns):
        pdata, entries = case.setdefault("standalone_genotypes", {}).setdefault(person, {}), {}
        with col.container(border=True):
            st.markdown(f"### Person {person}")
            st.caption(case.get("standalone_patients", {}).get(person, {}).get("identifier", ""))
            for gene in ("alpha", "beta"):
                prior = pdata.get(gene, {})
                with st.container(border=True):
                    st.markdown(f"#### {GENE_LABELS[gene]}")
                    methods = ["Allele / Haplotype", "Genotype"]
                    method = st.radio("วิธีระบุ", methods, index=1 if prior.get("method") == "Genotype" else 0,
                                      horizontal=True, key=f"standalone_method_{person}_{gene}",
                                      format_func=lambda v: "เลือก Allele / Haplotype" if v == methods[0] else "ระบุ Genotype โดยตรง")
                    raw, label, partial = "", None, False
                    if method == "Allele / Haplotype":
                        alleles = [None, *dict.fromkeys(a for pair in GENOTYPES[gene].values() for a in pair)]
                        saved_pair = (prior.get("raw") or "").split("/")
                        if len(saved_pair) != 2:
                            saved_pair = GENOTYPES[gene].get(prior.get("genotype_label"), (None, None))
                        first_index, second_index = (alleles.index(a) if a in alleles else 0 for a in saved_pair)
                        c1, c2 = st.columns(2)
                        first = c1.selectbox("Haplotype 1" if gene == "alpha" else "Allele 1", alleles, index=first_index, format_func=lambda v: "เลือก…" if v is None else v, key=f"standalone_a1_{person}_{gene}")
                        second = c2.selectbox("Haplotype 2" if gene == "alpha" else "Allele 2", alleles, index=second_index, format_func=lambda v: "เลือก…" if v is None else v, key=f"standalone_a2_{person}_{gene}")
                        if first or second:
                            raw = f"{first or ''}/{second or ''}"
                        if first and second:
                            label = normalize_genotype(gene, raw)
                        else:
                            partial = bool(first or second)
                    elif method == "Genotype":
                        raw = st.text_input("Genotype ตามรายงานต้นทาง", prior.get("raw", ""), placeholder="เช่น αα/αα หรือ βA/βE", key=f"standalone_direct_{person}_{gene}").strip()
                        label = normalize_genotype(gene, raw)
                    status = "Confirmed" if label else "Unresolved" if raw or partial else "Not tested"
                    if partial: st.info("เลือก Allele ให้ครบทั้งสองช่อง หรือปล่อยว่างหากไม่มีผลตรวจ")
                    elif raw and not label: st.error("รูปแบบนี้ยังไม่อยู่ในรายการที่ระบบรองรับ กรุณาตรวจสอบผลที่กรอก")
                    if label: st.success(f"Genotype: {genotype_text(gene, label)}")
                    entries[gene] = {"status": status, "method": method, "raw": raw, "genotype_label": label, "normalized_genotype": genotype_text(gene, label)}
        values[person] = entries
    digest = evidence_digest(values)
    if case.get("standalone_genotype_digest") != digest:
        case["standalone_genotype_digest"] = digest
        case["standalone_confirmations"] = {}
        for key in list(st.session_state):
            if key.startswith("standalone_review_all_"):
                st.session_state.pop(key, None)
        case.pop("standalone_interpretations", None)
        case.pop("standalone_inheritance", None)
        case.pop("standalone_report", None)
    case["standalone_genotypes"] = values
    _actions(case, 1, 4, "ถัดไป: แปลผล Genotype")


def _interpretation_screen(case):
    results = {}
    people = _people(case)
    review_items = []
    for person, col in zip(people, st.columns(len(people))):
        with col.container(border=True):
            st.markdown(f"### Person {person} · {case.get('standalone_patients', {}).get(person, {}).get('identifier', '')}")
            person_results = {}
            for gene in ("alpha", "beta"):
                entry = case.get("standalone_genotypes", {}).get(person, {}).get(gene, {})
                st.markdown(f"#### {GENE_LABELS[gene]}")
                if entry.get("status") != "Confirmed" or not entry.get("genotype_label"):
                    st.warning("ข้อมูลทางพันธุกรรมไม่เพียงพอสำหรับการแปลผลหรือประเมินความเสี่ยง")
                    person_results[gene] = {"status": "unavailable", "category": "unresolved", "phenotype": None}
                    continue
                result = interpret_genotype(gene, entry["genotype_label"])
                person_results[gene] = result
                st.write(f"Genotype: **{entry['normalized_genotype']}**")
                st.info(f"ผลตามแบบจำลอง: {_format_phenotype(result['phenotype'])} · {format_clinical_display_label(result['category'])}")
                st.caption(f"กฎแบบจำลอง {result['rule_version']} · ต้องได้รับการทบทวนโดยผู้เชี่ยวชาญ")
                review_items.append((person, gene))
            results[person] = person_results
    reviewed_all = True
    if review_items:
        confirmations = case.setdefault("standalone_confirmations", {})
        previously_reviewed = all(confirmations.get(person, {}).get(gene, False)
                                  for person, gene in review_items)
        digest = case.get("standalone_genotype_digest") or evidence_digest(
            case.get("standalone_genotypes", {}))
        reviewed_all = st.checkbox(
            "ตรวจสอบ Genotype กับรายงานต้นทางแล้ว",
            value=previously_reviewed,
            key=f"standalone_review_all_{digest}",
        )
        for person, gene in review_items:
            confirmations.setdefault(person, {})[gene] = reviewed_all
    case["standalone_interpretations"] = results
    couple = case.get("standalone_assessment_type") == "Couple"
    _actions(case, 3, 5 if couple else 6, "ถัดไป: ประเมินการถ่ายทอด" if couple else "ถัดไป: สรุปผลและรายงาน", not reviewed_all)


def get_clinical_color_tokens(category):
    return {
        "disease_associated_review": ("#FEE2E2", "#B91C1C", "#B91C1C"),
        "carrier_or_variant_associated": ("#FEF3C7", "#92400E", "#D97706"),
        "within_assessed_model_scope": ("#DCFCE7", "#166534", "#15803D"),
        "unresolved": ("#F1F5F9", "#64748B", "#94A3B8"),
    }.get(category, ("#F1F5F9", "#64748B", "#94A3B8"))


def format_clinical_display_label(category):
    return {
        "disease_associated_review": "ควรได้รับการประเมินโดยผู้เชี่ยวชาญ",
        "carrier_or_variant_associated": "สัมพันธ์กับพาหะหรือ Variant",
        "within_assessed_model_scope": "ไม่พบความผิดปกติในขอบเขตที่ประเมิน",
        "unresolved": "ยังไม่สามารถสรุปผลได้",
    }.get(category, "ต้องทบทวนผล")


def _format_phenotype(value):
    labels = {
        "Hb Bart hydrops fetalis risk": "Hb Bart's hydrops fetalis-associated genotype",
    }
    labels["HbE/" + chr(0x03B2) + "0-thalassemia genotype"] = "Hb E/β⁰-thalassemia · ความรุนแรงแปรผัน"
    return labels.get(value, value or "ยังไม่มีข้อมูลการแปลผล")


def _format_result_status(value):
    return {"Confirmed": "ยืนยันผลแล้ว", "Unknown": "ไม่ทราบผล", "Not tested": "ไม่ได้ตรวจ",
            "Unresolved": "ผลยังสรุปไม่ได้"}.get(value, "ข้อมูลไม่เพียงพอ")


def _render_clinical_warning_summary(results, missing):
    warnings = []
    for gene, result in results.items():
        for outcome in result.get("outcomes", []):
            interpretation = outcome.get("interpretation", {})
            if interpretation.get("category") == "disease_associated_review":
                warnings.append((gene, outcome))
    if missing:
        st.warning("ข้อมูล Genotype ไม่ครบหรือยังไม่ได้ยืนยัน ระบบจึงไม่คำนวณความน่าจะเป็นของระบบยีนที่ขาดข้อมูล")
    if not warnings:
        if not missing:
            st.success("ไม่พบ Genotype ที่จัดอยู่ในกลุ่มโรคสำคัญตามแบบจำลองที่ประเมิน")
        return
    cards = []
    for gene, outcome in warnings:
        interp = outcome["interpretation"]
        name = html.escape(str(_format_phenotype(interp.get("phenotype"))))
        genotype = html.escape(str(outcome.get("genotype") or "ต้องทบทวนผล"))
        gene_label = html.escape(GENE_LABELS[gene])
        probability = float(outcome["probability"])
        cards.append(f'<div class="risk-warning-item"><b>{name}</b><span>{gene_label} · {genotype}</span><strong>{probability:g}%</strong><small>ต่อการตั้งครรภ์แต่ละครั้ง · ควรทบทวนโดยผู้เชี่ยวชาญ</small></div>')
    st.markdown('<section class="risk-warning"><h3>⚠ พบความเสี่ยงของโรคที่มีความสำคัญทางคลินิก</h3><p>ความน่าจะเป็นต่อการตั้งครรภ์แต่ละครั้ง</p><div class="risk-warning-grid">'+"".join(cards)+'</div><small>ผลตามกฎต้นแบบ ต้องยืนยัน Genotype และ phase ทบทวนโดยห้องปฏิบัติการ/ผู้เชี่ยวชาญ และรับ Genetic counseling</small></section>', unsafe_allow_html=True)


def _render_parental_genotype_cards(gene, parent_a, parent_b, case):
    patient_a = case.get("standalone_patients", {}).get("A", {})
    patient_b = case.get("standalone_patients", {}).get("B", {})
    name_a = html.escape(str(patient_a.get("identifier") or "Person A"))
    name_b = html.escape(str(patient_b.get("identifier") or "Person B"))
    a_label = html.escape(str(parent_a.get("normalized_genotype") if parent_a.get("status") == "Confirmed" else "ข้อมูลไม่เพียงพอ"))
    b_label = html.escape(str(parent_b.get("normalized_genotype") if parent_b.get("status") == "Confirmed" else "ข้อมูลไม่เพียงพอ"))
    a_pheno = _format_phenotype(case.get("standalone_interpretations", {}).get("A", {}).get(gene, {}).get("phenotype"))
    b_pheno = _format_phenotype(case.get("standalone_interpretations", {}).get("B", {}).get(gene, {}).get("phenotype"))
    a_pheno, b_pheno = html.escape(str(a_pheno)), html.escape(str(b_pheno))
    st.markdown(f'<div class="parent-genotypes"><div class="parent-card"><small>{name_a}</small><strong>{a_label}</strong><span>{a_pheno}</span></div><div class="parent-cross" aria-label="ร่วมประเมิน">×</div><div class="parent-card"><small>{name_b}</small><strong>{b_label}</strong><span>{b_pheno}</span></div></div>', unsafe_allow_html=True)


def _render_punnett_square(gene, label_a, label_b, raw_outcomes):
    gametes_a, gametes_b = GENOTYPES[gene][label_a], GENOTYPES[gene][label_b]
    by_gametes = {(item["parent_a_gamete"], item["parent_b_gamete"]): item
                  for item in raw_outcomes}
    cells = ['<div class="thal-gamete-header">Person B</div>']
    cells.extend(f'<div class="thal-gamete-header">{html.escape(g)}</div>' for g in gametes_b)
    for gamete_a in gametes_a:
        cells.append(f'<div class="thal-gamete-header">{html.escape(gamete_a)}</div>')
        for gamete_b in gametes_b:
            item = by_gametes.get((gamete_a, gamete_b))
            if item:
                genotype = item["genotype"]
                prob = float(item["probability"])
                interp = item.get("interpretation", {})
                category = interp.get("category", "unresolved")
                clinical = _format_phenotype(interp.get("phenotype"))
            else:
                genotype, prob, category, clinical = "ยังสรุปผลไม่ได้", 0.0, "unresolved", "ต้องทบทวนผล"
            category_class = {
                "within_assessed_model_scope": "thal-normal",
                "carrier_or_variant_associated": "thal-carrier",
                "disease_associated_review": "thal-disease",
                "unresolved": "thal-unresolved",
            }.get(category, "thal-unresolved")
            cells.append(
                f'<div class="thal-punnett-cell {category_class}">'
                f'<div class="thal-cell-genotype">{html.escape(genotype)}</div>'
                f'<div class="thal-cell-probability">{prob:g}%</div>'
                f'<div class="thal-cell-interpretation">{html.escape(str(clinical))}</div></div>'
            )
    st.html('<div class="thal-punnett-grid">'+"".join(cells)+'</div>')


def _render_clinical_color_legend():
    st.html('''<div class="thal-color-legend" aria-label="คำอธิบายสี">
      <span><i class="thal-legend-swatch thal-normal"></i>ปกติในขอบเขตที่ประเมิน</span>
      <span><i class="thal-legend-swatch thal-carrier"></i>พาหะหรือ Variant</span>
      <span><i class="thal-legend-swatch thal-disease"></i>สัมพันธ์กับโรค · ต้องทบทวน</span>
      <span><i class="thal-legend-swatch thal-unresolved"></i>ยังสรุปผลไม่ได้</span>
    </div>''')


def _render_offspring_probability_bars(outcomes):
    bars = []
    for item in outcomes:
        probability = float(item["probability"])
        interp = item.get("interpretation", {})
        category = interp.get("category", "unresolved")
        bar_class = {
            "within_assessed_model_scope": "thal-bar-normal",
            "carrier_or_variant_associated": "thal-bar-carrier",
            "disease_associated_review": "thal-bar-disease",
            "unresolved": "thal-bar-unresolved",
        }.get(category, "thal-bar-unresolved")
        phenotype = _format_phenotype(interp.get("phenotype"))
        genotype = html.escape(str(item.get("genotype") or "ต้องทบทวนผล"))
        bars.append(
            f'<div class="thal-probability-item"><div class="thal-probability-heading">'
            f'<span><b>{genotype}</b><small>{html.escape(str(phenotype))}</small></span>'
            f'<strong>{probability:g}%</strong></div>'
            f'<div class="thal-probability-track"><div class="thal-probability-fill {bar_class}" '
            f'style="width:{min(100,max(0,probability))}%"></div></div></div>'
        )
    st.html('<div class="thal-probability-list">'+"".join(bars)+'</div>')


def _render_genetic_system_assessment(case, gene, result):
    a = case.get("standalone_genotypes", {}).get("A", {}).get(gene, {})
    b = case.get("standalone_genotypes", {}).get("B", {}).get(gene, {})
    st.markdown(f"### {GENE_LABELS[gene]}")
    _render_parental_genotype_cards(gene, a, b, case)
    if result.get("status") != "resolved":
        st.info("ข้อมูลไม่เพียงพอสำหรับคำนวณการถ่ายทอด จึงไม่แสดงความน่าจะเป็น")
        return
    if abs(float(result.get("total_probability") or 0) - 100) > 1e-8:
        st.error("ผลรวมความน่าจะเป็นไม่ครบ 100% ระบบระงับผลนี้เพื่อทบทวน")
        return
    _render_punnett_square(gene, a["genotype_label"], b["genotype_label"], result["raw_outcomes"])
    _render_clinical_color_legend()
    st.markdown("#### ความน่าจะเป็นของ Genotype บุตร")
    _render_offspring_probability_bars(result["outcomes"])
    st.caption(f"ผลรวม {result['total_probability']:g}% · ความน่าจะเป็นต่อการตั้งครรภ์แต่ละครั้ง")
    with st.expander("ดูรายละเอียดผลการคำนวณ"):
        for item in result["outcomes"]:
            interpretation = item.get("interpretation", {})
            phenotype = _format_phenotype(interpretation.get("phenotype"))
            st.write(f"{item['genotype']} · {phenotype} · {item['probability']:g}% · {interpretation.get('rule_id') or 'Unresolved'}")
        st.caption(f"กฎ {result['rule_version']} · source: {result['data_entry_source']} · review: {result['review_status']} · สถานะตรวจสอบความถูกต้องทางคลินิก: {result['validation_status']}")


def _inheritance_screen(case):
    st.markdown("## ผลการประเมินความเสี่ยงทางพันธุกรรม")
    st.caption("Genetic Risk Assessment · Couple Assessment")
    results, missing = {}, []
    for gene in ("alpha", "beta"):
        a = case.get("standalone_genotypes", {}).get("A", {}).get(gene, {})
        b = case.get("standalone_genotypes", {}).get("B", {}).get(gene, {})
        if any(x.get("status") != "Confirmed" or not x.get("genotype_label") for x in (a, b)):
            results[gene] = {"status": "unavailable", "outcomes": [], "total_probability": None,
                             "rule_version": RULE_VERSION, "validation_status": VALIDATION_STATUS}
            missing.append(gene)
        elif not all(case.get("standalone_confirmations", {}).get(p, {}).get(gene, False) for p in ("A", "B")):
            results[gene] = {"status": "unavailable", "outcomes": [], "total_probability": None,
                             "rule_version": RULE_VERSION, "validation_status": VALIDATION_STATUS}
            missing.append(gene)
        else:
            results[gene] = inheritance_assessment(gene, a["genotype_label"], b["genotype_label"])
    _render_clinical_warning_summary(results, missing)
    for gene in ("alpha", "beta"):
        _render_genetic_system_assessment(case, gene, results[gene])
    case["standalone_inheritance"] = results
    assessed = sum(result.get("status") == "resolved" for result in results.values())
    review_outcomes = sum(
        outcome.get("interpretation", {}).get("category") == "disease_associated_review"
        for result in results.values() for outcome in result.get("outcomes", [])
    )
    st.markdown("### สรุปภาพรวม")
    st.write(f"ประเมินระบบยีนได้ {assessed} จาก 2 ระบบ · พบผลลัพธ์ที่ควรทบทวนโดยผู้เชี่ยวชาญ {review_outcomes} รายการ")
    if missing:
        st.caption("ยังมีระบบยีนที่ข้อมูลไม่ครบหรือยังไม่ได้ยืนยัน ระบบดังกล่าวไม่มีการแสดงความน่าจะเป็น")
    else:
        st.caption("ความเสี่ยงของ α-globin และ β-globin แสดงแยกกัน ไม่รวมเป็นคะแนนความรุนแรงหรือความน่าจะเป็นเดียวกัน")
    _actions(case, 4, 6, "ถัดไป: สรุปผลและรายงาน")


def _report_payload(case):
    people = _people(case)
    return {"assessment_type": case.get("standalone_assessment_type"), "operating_mode": "stand_alone",
            "patients": {p: case.get("standalone_patients", {}).get(p, {}) for p in people},
            "genotypes": {p: case.get("standalone_genotypes", {}).get(p, {}) for p in people},
            "interpretations": {p: case.get("standalone_interpretations", {}).get(p, {}) for p in people},
            "inheritance": case.get("standalone_inheritance", {}) if len(people) == 2 else {},
            "rule_version": RULE_VERSION, "validation_status": VALIDATION_STATUS,
            "report_status": "Draft · ยังไม่ได้รับการทบทวนโดยผู้เชี่ยวชาญ",
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "limitations": ["ใช้ได้เฉพาะ Genotype ที่ระบบรองรับ", "กฎแปลผลต้องผ่านผู้เชี่ยวชาญทบทวน", "ความน่าจะเป็นเป็นผลต่อการตั้งครรภ์แต่ละครั้ง"],
            "disclaimer": "ระบบนี้เป็นเครื่องมือสนับสนุนการตัดสินใจทางห้องปฏิบัติการ ไม่สามารถใช้ทดแทนการวินิจฉัยและการให้คำปรึกษาทางพันธุศาสตร์โดยผู้เชี่ยวชาญได้"}


def _report_preview_html(payload):
    try:
        generated = datetime.fromisoformat(payload["generated_at"]).astimezone().strftime("%d/%m/%Y %H:%M")
    except (KeyError, TypeError, ValueError):
        generated = "ไม่ระบุ"

    person_sections = []
    for person, genes in payload.get("genotypes", {}).items():
        rows = []
        for gene in ("alpha", "beta"):
            entry = genes.get(gene, {})
            result = payload.get("interpretations", {}).get(person, {}).get(gene, {})
            genotype = entry.get("normalized_genotype") or "ไม่มีผลตรวจที่กรอก"
            phenotype = _format_phenotype(result.get("phenotype")) if result.get("phenotype") else "ยังแปลผลไม่ได้"
            rows.append(
                "<tr>"
                f"<th>{html.escape(GENE_LABELS[gene])}</th>"
                f"<td><strong>{html.escape(str(genotype))}</strong></td>"
                f"<td>{html.escape(str(phenotype))}</td>"
                "</tr>"
            )
        person_sections.append(
            '<section class="report-section"><h2>ผลตรวจรายบุคคล · '
            f'{html.escape("Person " + person)}</h2>'
            '<table><thead><tr><th>ระบบยีน</th><th>Genotype</th><th>ผลแปลตามแบบจำลอง</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></section>'
        )

    inheritance_sections = []
    if payload.get("inheritance"):
        for gene in ("alpha", "beta"):
            result = payload["inheritance"].get(gene, {})
            gene_rows = []
            for outcome in result.get("outcomes", []):
                interpretation = outcome.get("interpretation", {})
                severity = interpretation.get("category", "unresolved")
                row_class = "report-risk" if severity == "disease_associated_review" else ""
                phenotype = _format_phenotype(interpretation.get("phenotype"))
                gene_rows.append(
                    f'<tr class="{row_class}"><td><strong>{html.escape(str(outcome.get("genotype") or "ยังสรุปผลไม่ได้"))}</strong></td>'
                    f'<td>{html.escape(str(phenotype))}</td>'
                    f'<td class="report-probability">{float(outcome.get("probability") or 0):g}%</td></tr>'
                )
            if result.get("status") == "resolved":
                content = (
                    '<table><thead><tr><th>Genotype บุตรที่คาดการณ์</th><th>ผลตามแบบจำลอง</th>'
                    '<th>ความน่าจะเป็น</th></tr></thead><tbody>' + "".join(gene_rows) + '</tbody></table>'
                )
            else:
                content = '<p class="report-missing">ข้อมูลผลตรวจของทั้งสองคนไม่ครบหรือยังไม่ได้ยืนยัน จึงยังประเมินระบบยีนนี้ไม่ได้</p>'
            inheritance_sections.append(
                '<section class="report-section"><h2>ความเสี่ยงการถ่ายทอด · '
                f'{html.escape(GENE_LABELS[gene])}</h2>{content}</section>'
            )

    disclaimer = html.escape(str(payload.get("disclaimer", "")))
    return f'''<style>
    .thal-report {{max-width:1000px;margin:8px auto 18px;background:#fff;border:1px solid #e2e8f0;border-radius:12px;overflow:hidden;color:#1f2937;font-family:"Noto Sans Thai","Sarabun",sans-serif;box-shadow:0 4px 20px #0f172a0a}}
    .thal-report * {{box-sizing:border-box}}
    .thal-report-head {{padding:28px 34px 24px;background:linear-gradient(120deg,#8f1027,#b11d3c);color:white}}
    .thal-report-brand {{font-size:13px;font-weight:700;letter-spacing:.04em;opacity:.9}}
    .thal-report-head h1 {{margin:12px 0 4px;font-size:27px;line-height:1.35;color:white}}
    .thal-report-head p {{margin:0;color:#ffe9ed;font-size:14px}}
    .thal-report-meta {{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:14px 34px;background:#fff8f8;border-bottom:1px solid #f1dfe3;color:#64748b;font-size:13px}}
    .thal-report-draft {{padding:5px 10px;border-radius:99px;background:#fff0c2;color:#875500;font-weight:700;white-space:nowrap}}
    .thal-report-body {{padding:12px 34px 30px}}
    .thal-report .report-section {{margin-top:22px}}
    .thal-report .report-section h2 {{margin:0 0 10px;font-size:18px;color:#831329}}
    .thal-report table {{width:100%;border-collapse:collapse;font-size:14px}}
    .thal-report th,.thal-report td {{padding:10px 12px;border:1px solid #e5e7eb;text-align:left;vertical-align:top}}
    .thal-report thead th {{background:#f8fafc;color:#475569;font-weight:700}}
    .thal-report .report-probability {{width:130px;text-align:right;font-weight:750;white-space:nowrap}}
    .thal-report .report-risk td {{background:#fff1f2;color:#9f1239}}
    .thal-report .report-missing {{padding:12px 14px;border-left:3px solid #d99a20;background:#fffbeb;color:#79520b}}
    .thal-report-foot {{margin-top:22px;padding:14px 16px;border-left:4px solid #b11d3c;background:#f8fafc;color:#475569;font-size:13px;line-height:1.65}}
    @media(max-width:640px) {{.thal-report-head,.thal-report-body{{padding-left:18px;padding-right:18px}}.thal-report-meta{{padding-left:18px;padding-right:18px;align-items:flex-start;flex-direction:column}}.thal-report table{{font-size:12px}}.thal-report th,.thal-report td{{padding:8px 7px}}}}
    @media print {{.thal-report{{max-width:none;border:0;box-shadow:none;margin:0}}.thal-report-head{{print-color-adjust:exact;-webkit-print-color-adjust:exact}}}}
    </style>
    <article class="thal-report" aria-label="ใบรายงานผลการตรวจทางอณูพันธุศาสตร์">
      <header class="thal-report-head"><div class="thal-report-brand">ThalLink Laboratory</div>
        <h1>ใบรายงานผลการตรวจทางอณูพันธุศาสตร์</h1>
        <p>Molecular Genetics &amp; Thalassemia Risk Assessment</p></header>
      <div class="thal-report-meta"><span>วันที่จัดทำ: {html.escape(generated)} · แบบประเมิน: {html.escape(str(payload.get("assessment_type") or "ไม่ระบุ"))}</span>
        <span class="thal-report-draft">รายงานฉบับร่าง · รอผู้เชี่ยวชาญทบทวน</span></div>
      <div class="thal-report-body">{"".join(person_sections)}{"".join(inheritance_sections)}
        <div class="thal-report-foot"><strong>ข้อจำกัดและคำแนะนำ</strong><br>{disclaimer}<br>
        ใช้เฉพาะ Genotype ที่ระบบรองรับ · ผลความน่าจะเป็นเป็นผลต่อการตั้งครรภ์แต่ละครั้ง · โปรดยืนยันผลและทบทวนกับผู้เชี่ยวชาญก่อนใช้ทางคลินิก<br>
        กฎแบบจำลอง: {html.escape(RULE_VERSION)}</div>
      </div>
    </article>'''


def _report_screen(case):
    payload = _report_payload(case)
    case["standalone_report"] = payload
    sections = []
    for person in _people(case):
        lines = []
        for gene in ("alpha", "beta"):
            entry = payload["genotypes"].get(person, {}).get(gene, {})
            interp = payload["interpretations"].get(person, {}).get(gene, {})
            lines.append(f"{GENE_LABELS[gene]}: {entry.get('normalized_genotype') or _format_result_status(entry.get('status'))}")
            if interp.get("phenotype"): lines.append(f"ผลตามแบบจำลอง: {_format_phenotype(interp['phenotype'])} · {format_clinical_display_label(interp.get('category'))}")
        sections.append((f"Person {person}", lines))
    if payload["inheritance"]:
        for gene, results in payload["inheritance"].items():
            lines = [f"{x['genotype']} · {x['probability']:g}% · {x['interpretation']['phenotype']}" for x in results.get("outcomes", [])]
            sections.append((f"{GENE_LABELS[gene]} · โอกาสต่อการตั้งครรภ์", lines or ["ประเมินไม่ได้"]))
    sections.append(("ข้อจำกัดและคำแนะนำ", [*payload["limitations"], payload["disclaimer"]]))
    st.html(_report_preview_html(payload))
    back, json_col, pdf_col, reset = st.columns(4)
    if back.button("ย้อนกลับไปแก้ไข", key="standalone_report_back", icon=":material/edit:"):
        _go(case, 4 if case.get("standalone_assessment_type") == "Individual" else 5)
    json_col.download_button("ส่งออก JSON", to_json_bytes(payload), "thalink_molecular_assessment.json", "application/json")
    pdf_col.download_button(
        **report_download_options("ใบรายงานผลการตรวจทางอณูพันธุศาสตร์", payload["report_status"],
                                  sections, "thalink_molecular_assessment.pdf", "ดาวน์โหลด PDF"),
        type="primary",
    )
    if reset.button("เริ่มการประเมินใหม่", key="standalone_reset"):
        case["standalone_reset_pending"] = True
    if case.get("standalone_reset_pending"):
        st.warning("ยืนยันการเริ่มใหม่หรือไม่? ข้อมูลการประเมินนี้จะถูกล้างจาก session")
        yes, no = st.columns(2)
        if yes.button("ยืนยันและล้างข้อมูล", key="standalone_reset_yes", type="primary"):
            for key in list(case):
                if key.startswith("standalone_") or key == "contributors_confirmed": case.pop(key, None)
            st.session_state["standalone_assessment_choice"] = None
            st.rerun()
        if no.button("ยกเลิก", key="standalone_reset_no"):
            case["standalone_reset_pending"] = False
            st.rerun()


def render_standard_pcr(case):
    from thalab.laboratory_workflow_ui import render_laboratory
    render_laboratory(case)


def render_standalone(case):
    case.setdefault("standalone_step", 1)
    case.setdefault("standalone_assessment_type", None)
    # Remove synthetic data left in sessions by the retired example loader.
    if case.pop("standalone_example_key", None):
        case["standalone_genotypes"] = {}
        case["standalone_patients"] = {}
        case["standalone_confirmations"] = {}
        for key in ("standalone_interpretations", "standalone_inheritance", "standalone_report",
                    "standalone_genotype_digest"):
            case.pop(key, None)
        for person in ("A", "B"):
            for gene in ("alpha", "beta"):
                for prefix in ("status", "method", "direct", "a1", "a2"):
                    st.session_state.pop(f"standalone_{prefix}_{person}_{gene}", None)
    step = case.get("standalone_step", 1)
    if step == 2:
        # Migrate saved sessions past the retired patient details step.
        case["standalone_step"] = step = 3
    if step == 5 and case.get("standalone_assessment_type") != "Couple":
        case["standalone_step"] = step = 6
    if step == 6:
        _report_screen(case)
        return
    st.markdown(f"### {STEP_NAMES.get(step, STEP_NAMES[1])}")
    _stepper(case)
    {1: _selection, 3: _entry_screen, 4: _interpretation_screen, 5: _inheritance_screen}.get(step, _selection)(case)
