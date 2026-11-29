from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from thalab.core import is_missing


def report_sections(result: Any, partner: dict[str, str] | None = None) -> list[tuple[str, list[str]]]:
    values = result.to_flat_dict()
    def display(value: Any) -> str:
        return "Unavailable" if is_missing(value) else str(value)

    summary = [
        f"Sample ID: {result.sample_id}", f"Data source: {values['data_source']}",
        f"Examination date: {display(values.get('exam_date'))} | Age: {display(values.get('age'))} years | Sex: {display(values.get('sex'))} | Pregnancy: {display(values.get('pregnant'))}",
        f"Consult risk: {result.consult_risk}", f"Pattern: {result.top_pattern}",
        f"Review action: {values['review_action']}",
        f"Consult score: {display(result.consult_score)}",
        f"Critical Hb flag: {display(result.severe_anemia_flag)} (Hb threshold {values['severe_hb_cutoff']:g} g/dL)",
    ]
    cbc = [
        f"Hb / Hct: {display(values['hb_g_dl'])} g/dL / {display(values['hct_percent'])}%",
        f"Anemia flag: {display(result.anemia)} (Hb < {display(values['hb_anemia_cutoff'])} g/dL or Hct < {display(values['hct_anemia_cutoff'])}%)",
        f"Microcytosis: {display(result.microcytosis)} (MCV < {display(values['mcv_cutoff'])} fL)",
        f"Hypochromia: {display(result.hypochromia)} (MCH < {display(values['mch_cutoff'])} pg)",
        f"OF: {values.get('oft_reported', values['oft'])} | DCIP: {values.get('dcip_reported', values['dcip'])} | HbH inclusion: {values.get('hbh_inclusion_reported', values['hbh_inclusion'])}",
        f"Hb analysis method: {values['hb_method']} | EE score: {display(values['ee_score'])}",
        f"HbA: {display(values['hba_percent'])}% | HbA2: {display(values['hba2_percent'])}% | HbA2/E: {display(values['hba2e_percent'])}%",
        f"HbF: {display(values['hbf_percent'])}% | HbE: {display(values['hbe_percent'])}% | Elevated HbF review flag: {display(values['hbf_review_flag'])}",
        f"Other Hb variant: {display(values.get('other_variant_text'))} | Other variant fraction: {display(values.get('other_hb_percent'))}%",
        f"Analyzer: {display(values.get('manufacturer'))} {display(values.get('analyzer'))} | SOP: {display(values.get('method_sop'))} | Retention/peak: {display(values.get('retention_time'))} | Migration/fraction: {display(values.get('migration_zone'))}",
        f"Ferritin: {display(values.get('ferritin_ng_ml'))} ng/mL | Serum iron: {display(values.get('serum_iron'))} µg/dL | TIBC: {display(values.get('tibc'))} µg/dL | Transferrin saturation: {display(values.get('transferrin_saturation'))}%",
        f"Measured Hb fraction total: {display(values.get('typing_fraction_total'))}% | Typing data warning: {display(values.get('typing_data_warning'))}",
    ]
    sections = [
        ("Consult summary", summary), ("Screening findings", cbc),
        ("Experimental internal prototype screening scores (not probabilities)", [f"{name}: {display(getattr(result, field))}/100" for name, field in (
            ("β-thalassemia", "beta_trait_score"), ("α-thalassemia", "alpha_trait_score"),
            ("HbE", "hbe_score"), ("Iron deficiency", "iron_deficiency_score"))]),
        ("Evidence", result.evidence), ("Recommendations", result.recommendations),
    ]
    if partner:
        sections.append(("Partner screening", [f"Partner sample ID: {partner['sample_id'] or 'Unspecified'}",
            f"OF: {partner['oft']} | DCIP: {partner['dcip']}", partner["advice"]]))
    if result.caveats:
        sections.append(("Caveats", result.caveats))
    sections.append(("Review", ["This report is laboratory decision support and requires professional review."]))
    return sections


def screening_report_markdown(result: Any, partner: dict[str, str] | None = None) -> str:
    lines = ["# Thalassemia Laboratory Consult Report", f"Generated: {datetime.now().isoformat(timespec='seconds')}"]
    for title, items in report_sections(result, partner):
        lines.extend(["", f"## {title}", *(f"- {item}" for item in items)])
    return "\n".join(lines)


def screening_report_json(result: Any, partner: dict[str, str] | None = None) -> bytes:
    payload = {key: None if is_missing(value) else value for key, value in result.to_flat_dict().items()}
    payload["partner_screening"] = partner
    return json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")

def to_json_bytes(obj: Any) -> bytes:
    if hasattr(obj, "to_flat_dict"):
        obj = obj.to_flat_dict()
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str).encode("utf-8")
