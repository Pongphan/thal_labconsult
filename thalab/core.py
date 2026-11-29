from __future__ import annotations

from dataclasses import dataclass
from collections import Counter
from math import fsum
from typing import Any
import numpy as np
import pandas as pd
from thalab.csv_records import csv_records

SCREENING_COLUMNS = [
    "sample_id","age","sex","hb_g_dl","rbc_10e12_l","hct_percent","mcv_fl","mch_pg",
    "mchc_g_dl","rdw_percent","retic_percent","ferritin_ng_ml","hba_percent","hba2_percent",
    "hba2e_percent","hbf_percent","hbe_percent", "bart_percent", "hbh_percent", "hbcs_percent", "hb_method",
    "oft","dcip","hbh_inclusion","transfusion_recent","pregnant","smear_target_cells","family_history",
    "ee_sop_eligible","data_source","exam_date","serum_iron","tibc","transferrin_saturation",
    "inflammation_context","other_variant_text","other_hb_percent","manufacturer","analyzer",
    "method_sop","retention_time","migration_zone"
]

# ปรับ rdw_high เป็น 14.5 ตามตาราง
DEFAULT_THRESHOLDS = {"mcv_microcytosis":80.0,"mch_hypochromia":26.0,"hba2_beta_trait":3.5,"hbf_elevated":1.0,"hbe_present":10.0,"ferritin_deficient":15.0,"ferritin_borderline":30.0,"rbc_high":5.0,"mentzer_beta_like":13.0,"rdw_high":14.5,"severe_hb":7.0}

# Conservative scope for this prototype's post-infancy Hb fraction rules.
# Wong et al., doi:10.4084/MJHID.2016.012; BSH guideline, doi:10.1111/bjh.18794.
MIN_TYPING_AGE_YEARS = 2
INFANT_REFERENCE = "https://pmc.ncbi.nlm.nih.gov/articles/PMC4771140/"
BSH_REFERENCE = "https://doi.org/10.1111/bjh.18794"
FRACTION_REVIEW = "Hb fraction review"
REVIEW_ACTIONS = {
    "Critical review": "Urgent critical-result review",
    "High": "Laboratory review / consider confirmatory tests",
    "Moderate": "Laboratory review / consider confirmatory tests",
    "Low / inconclusive": "Routine review",
    FRACTION_REVIEW: "Verify Hb fractions against the laboratory report",
    "Age-specific review": "Pediatric laboratory review",
    "Insufficient data": "Complete missing data",
}
SCREENING_ALIASES = {
    "hb": "hb_g_dl", "rbc": "rbc_10e12_l", "hct": "hct_percent", "mcv": "mcv_fl",
    "mch": "mch_pg", "mchc": "mchc_g_dl", "rdw": "rdw_percent", "ferritin": "ferritin_ng_ml",
    "hba": "hba_percent", "hba2": "hba2_percent", "hba2e": "hba2e_percent",
    "hba2/e": "hba2e_percent", "hbf": "hbf_percent", "hbe": "hbe_percent",
}

def is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == "" or value.strip().lower() in {"nan","na","none","null"}
    try:
        return bool(pd.isna(value))
    except Exception:
        return False

def safe_num(value: Any, default: float = np.nan) -> float:
    try:
        if is_missing(value): return default
        number = float(value)
        return number if np.isfinite(number) else default
    except Exception:
        return default


def critical_hb_flag(hb_g_dl: Any, cutoff: float) -> bool | None:
    hb = safe_num(hb_g_dl)
    return bool(hb < cutoff) if np.isfinite(hb) else None


def canonical_screening_record(row: dict, line: int | None = None) -> dict:
    """Coalesce unit-compatible aliases; preserve the original measurement when only one is present."""
    canonical = {}
    for raw_name, value in row.items():
        name = str(raw_name).strip().casefold()
        field = SCREENING_ALIASES.get(name, name)
        if field in canonical and not is_missing(canonical[field]):
            if is_missing(value):
                continue
            if value != canonical[field] and safe_num(value) != safe_num(canonical[field]):
                location = f"แถว {line} · " if line is not None else ""
                raise ValueError(f"{location}คอลัมน์ที่แทน {field} มีค่าขัดแย้งกัน กรุณาตรวจหน่วยและแก้ข้อมูล")
        canonical[field] = value
    return canonical

def yn(value: Any) -> bool:
    if isinstance(value, bool): return value
    if value is None or (isinstance(value, float) and np.isnan(value)): return False
    return str(value).strip().lower() in {"yes","y","true","positive","pos","1","+","detected","present"}

def normalize_call(value: Any) -> str:
    if yn(value):
        return "Positive"
    if str(value).strip().lower() in {"negative", "neg", "-", "no", "n", "false", "0", "not detected", "absent"}:
        return "Negative"
    if str(value).strip().lower() in {"equivocal", "inconclusive", "indeterminate"}:
        return "Inconclusive"
    return "Unknown"


def validate_screening_record(row: dict, line: int) -> None:
    """Flag invalid uploaded measurements before they can be used as laboratory findings."""
    for field in ("hb_g_dl", "hct_percent", "age", "rbc_10e12_l", "mcv_fl", "mch_pg", "mchc_g_dl", "rdw_percent",
                  "retic_percent", "ferritin_ng_ml", "hba_percent", "hba2_percent", "hba2e_percent", "hbf_percent",
                  "hbe_percent", "bart_percent", "hbh_percent", "hbcs_percent", "other_hb_percent", "hba2", "hba2e", "hba2/e",
                  "serum_iron", "tibc", "transferrin_saturation"):
        if is_missing(row.get(field)):
            continue
        value = safe_num(row[field])
        percent = field.endswith("_percent") or field in {"hba2", "hba2e", "hba2/e", "transferrin_saturation"}
        if np.isnan(value) or value < 0 or (percent and value > 100):
            raise ValueError(f"แถว {line} · {field} มีค่าไม่ถูกต้อง โปรดตรวจตัวเลขและหน่วย")
    for field in ("oft", "dcip", "hbh_inclusion", "transfusion_recent", "pregnant",
                  "smear_target_cells", "family_history", "ee_sop_eligible"):
        raw = row.get(field)
        if not is_missing(raw) and normalize_call(raw) == "Unknown":
            if str(raw).strip().lower() not in {"unknown", "no result", "not done", "not tested", "pending", "n/a", "not performed", "ยังไม่ได้ตรวจ", "ไม่ทราบ"}:
                raise ValueError(f"แถว {line} · {field} มีค่าสถานะที่ระบบไม่รู้จัก: {raw}")

# ----- ชุดฟังก์ชันเกณฑ์ตามตารางใหม่ -----
def anemia_threshold(age: float, sex: str | None = None, pregnant: bool = False) -> float:
    if pregnant: return 11.0
    if np.isnan(age) or age >= 15:
        s = (sex or "").strip().lower()
        return 13.0 if s.startswith("m") else 12.0
    if age < 5: return 11.0     
    if age < 12: return 11.5   
    return 12.0

def hct_threshold(age: float, sex: str | None = None, pregnant: bool = False) -> float:
    if pregnant: return 33.0
    if np.isnan(age) or age >= 15:
        s = (sex or "").strip().lower()
        return 40.0 if s.startswith("m") else 36.0
    if age < 1.0: return 42.0  # infant 
    if age < 10.0: return 33.0 # 1-9y
    if age < 13.0: return 35.0 # 10-12y
    return 36.0

def mcv_threshold(age: float) -> float:
    if np.isnan(age) or age >= 12: return 80.0
    if age < 14/365: return 98.0
    if age < 1/12: return 88.0
    if age < 2/12: return 91.0
    if age < 4/12: return 84.0
    if age < 6/12: return 76.0
    if age < 9/12: return 68.0
    if age < 1.0: return 70.0
    if age < 2.0: return 71.0
    if age < 6.0: return 75.0
    if age < 12.0: return 77.0
    return 80.0

def mch_threshold(age: float) -> float:
    if np.isnan(age) or age >= 12: return 26.0
    if age < 14/365: return 31.0
    if age < 1/12: return 30.0
    if age < 2/12: return 29.0
    if age < 4/12: return 27.0
    if age < 6/12: return 25.0
    if age < 9/12: return 24.0
    if age < 1.0: return 25.0
    if age < 6.0: return 24.0
    if age < 12.0: return 25.0
    return 26.0
# -----------------------------------

def clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    if np.isnan(value): return lo
    return max(lo, min(hi, float(value)))

def derived_indices(row: dict[str, Any] | pd.Series) -> dict[str, float]:
    hb, rbc, mcv, mch, rdw, hct = [safe_num(row.get(k)) for k in ["hb_g_dl","rbc_10e12_l","mcv_fl","mch_pg","rdw_percent","hct_percent"]]
    mentzer = mcv / rbc if rbc and not np.isnan(mcv) and rbc > 0 else np.nan
    rdwi = (mcv * rdw / rbc) if rbc and not np.isnan(mcv) and not np.isnan(rdw) and rbc > 0 else np.nan
    shine_lal = (mcv ** 2 * mch / 100.0) if not np.isnan(mcv) and not np.isnan(mch) else np.nan
    england_fraser = mcv - rbc - (5 * hb) - 3.4 if not any(np.isnan(x) for x in [mcv, rbc, hb]) else np.nan
    green_king = ((mcv ** 2) * rdw / (100 * hb)) if hb and not any(np.isnan(x) for x in [mcv, rdw]) and hb > 0 else np.nan
    return {"mentzer_index":round(mentzer,2) if not np.isnan(mentzer) else np.nan,"rdwi":round(rdwi,2) if not np.isnan(rdwi) else np.nan,"shine_lal_index":round(shine_lal,2) if not np.isnan(shine_lal) else np.nan,"england_fraser_index":round(england_fraser,2) if not np.isnan(england_fraser) else np.nan,"green_king_index":round(green_king,2) if not np.isnan(green_king) else np.nan,"calculated_mchc":round((hb*100/hct),2) if hct and not np.isnan(hb) and hct > 0 else np.nan}

@dataclass
class ScreeningResult:
    sample_id: str; top_pattern: str; consult_risk: str; consult_score: float
    beta_trait_score: float; alpha_trait_score: float; hbe_score: float; iron_deficiency_score: float
    severe_anemia_flag: bool | None; microcytosis: bool | None; hypochromia: bool | None; anemia: bool | None
    evidence: list[str]; recommendations: list[str]; caveats: list[str]
    derived: dict[str, float]; normalized: dict[str, Any]
    def to_flat_dict(self) -> dict[str, Any]:
        out = {"sample_id":self.sample_id,"top_pattern":self.top_pattern,"consult_risk":self.consult_risk,"consult_score":self.consult_score,"beta_trait_score":self.beta_trait_score,"alpha_trait_score":self.alpha_trait_score,"hbe_score":self.hbe_score,"iron_deficiency_score":self.iron_deficiency_score,"severe_anemia_flag":self.severe_anemia_flag,"microcytosis":self.microcytosis,"hypochromia":self.hypochromia,"anemia":self.anemia,"evidence":" | ".join(self.evidence),"recommendations":" | ".join(self.recommendations),"caveats":" | ".join(self.caveats)}
        out.update(self.derived); out.update(self.normalized); return out

def analyze_screening(row: dict[str, Any] | pd.Series, thresholds: dict[str, float] | None = None) -> ScreeningResult:
    source = row.to_dict() if hasattr(row, "to_dict") else dict(row)
    return _analyze_record(canonical_screening_record(source), thresholds)


def _analyze_record(source: dict, thresholds: dict[str, float] | None = None) -> ScreeningResult:
    t = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    n = {c: source.get(c, np.nan) for c in SCREENING_COLUMNS}

    n["sample_id"] = str(n.get("sample_id")) if not is_missing(n.get("sample_id")) else "CASE-001"
    n["sex"] = str(n.get("sex")) if not is_missing(n.get("sex")) else "Not specified"
    n["hb_method"] = str(n.get("hb_method")).strip().upper() if not is_missing(n.get("hb_method")) else "Unknown"
    n["data_source"] = "Entered data" if is_missing(source.get("data_source")) else str(source["data_source"])
    
    for k in ["oft", "dcip", "hbh_inclusion"]:
        raw_status = n.get(k)
        raw_text = "" if is_missing(raw_status) else str(raw_status).strip()
        status_key = raw_text.casefold()
        if not raw_text or status_key == "no result":
            reported_status = "No result"
        elif status_key in {"not done", "not tested", "not performed"}:
            reported_status = "Not performed"
        elif normalize_call(raw_status) == "Unknown":
            reported_status = "Unknown"
        else:
            reported_status = normalize_call(raw_status)
        n[f"{k}_reported"] = reported_status
        n[k] = normalize_call(raw_status)
    for k in ["transfusion_recent","pregnant","smear_target_cells","family_history"]:
        call = normalize_call(n.get(k))
        n[k] = call == "Positive" if call in {"Positive", "Negative"} else None
    
    for k in ["age","hb_g_dl","rbc_10e12_l","hct_percent","mcv_fl","mch_pg","mchc_g_dl",
              "rdw_percent","retic_percent","ferritin_ng_ml","hba_percent","hba2_percent",
              "hbf_percent","hbe_percent","hba2e_percent", "bart_percent", "hbh_percent", "hbcs_percent", "other_hb_percent"]:
        n[k] = safe_num(n.get(k))
    for k in ("serum_iron", "tibc", "transferrin_saturation"):
        n[k] = safe_num(n.get(k))
    n["exam_date"] = "" if is_missing(n.get("exam_date")) else str(n["exam_date"])
    n["other_variant_text"] = "" if is_missing(n.get("other_variant_text")) else str(n["other_variant_text"]).strip()
    n["inflammation_context"] = yn(source.get("inflammation_context"))
    
    d = derived_indices(n)
    hb, rbc, mcv, mch, rdw, ferritin, hct = n["hb_g_dl"], n["rbc_10e12_l"], n["mcv_fl"], n["mch_pg"], n["rdw_percent"], n["ferritin_ng_ml"], n["hct_percent"]
    hba2, hbf, hbe = n["hba2_percent"], n["hbf_percent"], n["hbe_percent"]
    bart, hbh, hbcs = n["bart_percent"], n["hbh_percent"], n["hbcs_percent"]
    age, sex, pregnant = n["age"], n["sex"], n["pregnant"]

    fraction_fields = ("hba_percent", "hba2_percent", "hba2e_percent", "hbf_percent", "hbe_percent",
                       "bart_percent", "hbh_percent", "hbcs_percent", "other_hb_percent")
    measured_fractions = [n[field] for field in fraction_fields if np.isfinite(n[field])]
    fraction_total = fsum(measured_fractions)
    n["typing_fraction_total"] = round(fraction_total, 2) if measured_fractions else np.nan
    fraction_conflict = fraction_total > 102
    n["typing_fraction_conflict"] = fraction_conflict
    n["typing_data_warning"] = ""
    if fraction_conflict:
        n["typing_data_warning"] = (
            f"Measured Hb fractions total {fraction_total:.2f}%, exceeding the 102% rounding limit. "
            "Verify the fractions and method against the laboratory report before phenotype ranking."
        )
    elif len(measured_fractions) == 1:
        n["typing_data_warning"] = "Hemoglobin typing fractions are incomplete; interpret measured fractions with the laboratory report."

    has_age = np.isfinite(age) and age >= 0
    age_specific_review = has_age and age < MIN_TYPING_AGE_YEARS
    typing_supported = has_age and age >= MIN_TYPING_AGE_YEARS and not fraction_conflict
    n["age_specific_review"] = bool(age_specific_review)
    adult_context = sex.lower() == "male" or (sex.lower() == "female" and pregnant is not None)
    anemia_context = has_age and (age < 15 or adult_context or pregnant is True)
    dynamic_anemia_hb = anemia_threshold(age, sex, pregnant) if anemia_context else np.nan
    dynamic_anemia_hct = hct_threshold(age, sex, pregnant) if anemia_context else np.nan
    dynamic_mcv_t = (t["mcv_microcytosis"] if age >= 12 else mcv_threshold(age)) if has_age else np.nan
    dynamic_mch_t = (t["mch_hypochromia"] if age >= 12 else mch_threshold(age)) if has_age else np.nan
    d.update(hb_anemia_cutoff=dynamic_anemia_hb, hct_anemia_cutoff=dynamic_anemia_hct,
             mcv_cutoff=dynamic_mcv_t, mch_cutoff=dynamic_mch_t,
             severe_hb_cutoff=t["severe_hb"], rdw_cutoff=t["rdw_high"],
             ferritin_low_cutoff=t["ferritin_deficient"], ferritin_borderline_cutoff=t["ferritin_borderline"])
    
    # Anemia จะเช็คทั้ง Hb และ Hct (ตัวใดตัวหนึ่งต่ำ ถือว่าซีด)
    hb_anemia = not np.isnan(hb) and hb < dynamic_anemia_hb
    hct_anemia = not np.isnan(hct) and hct < dynamic_anemia_hct
    anemia = bool(hb_anemia or hct_anemia) if anemia_context and (np.isfinite(hb) or np.isfinite(hct)) else None
    
    micro = bool(mcv < dynamic_mcv_t) if has_age and np.isfinite(mcv) else None
    hypo = bool(mch < dynamic_mch_t) if has_age and np.isfinite(mch) else None
    # -------------------------
    
    high_rbc = not np.isnan(rbc) and rbc >= t["rbc_high"]
    mentzer_beta_like = not np.isnan(d["mentzer_index"]) and d["mentzer_index"] < t["mentzer_beta_like"]
    rdw_high = not np.isnan(rdw) and rdw > t["rdw_high"]
    ferritin_low = not np.isnan(ferritin) and ferritin < t["ferritin_deficient"]
    ferritin_border = not np.isnan(ferritin) and ferritin < t["ferritin_borderline"]
    hba2_high = typing_supported and hba2 >= t["hba2_beta_trait"]
    hbf_high = typing_supported and hbf > t["hbf_elevated"]
    hbe_present = typing_supported and hbe >= t["hbe_present"]
    hbf_review = bool(hbf > 5) if typing_supported and np.isfinite(hbf) else None
    n["hbf_review_flag"] = hbf_review
    of_pos, dcip_pos, hbh_pos = n["oft"] == "Positive", n["dcip"] == "Positive", n["hbh_inclusion"] == "Positive"
    
    beta = clamp((38 if hba2_high else 0)+(14 if micro else 0)+(10 if hypo else 0)+(10 if high_rbc else 0)+(10 if mentzer_beta_like else 0)+(6 if hbf_high else 0)+(6 if of_pos else 0)+(4 if n["family_history"] else 0)+(-15 if ferritin_low else 0))
    alpha = clamp((20 if micro else 0)+(12 if hypo else 0)+(12 if high_rbc else 0)+(12 if mentzer_beta_like else 0)+(18 if (micro or hypo) and not hba2_high and np.isfinite(hba2) else 0)+(24 if hbh_pos else 0)+(8 if of_pos else 0)+(6 if n["family_history"] else 0)+(-12 if ferritin_low else 0))
    hbe_score = clamp((46 if hbe_present else 0)+(34 if dcip_pos else 0)+(8 if micro else 0)+(6 if hba2_high else 0)+(6 if n["family_history"] else 0))
    iron = clamp((44 if ferritin_low else 0)+(20 if ferritin_border and not ferritin_low else 0)+(12 if micro else 0)+(10 if hypo else 0)+(10 if rdw_high else 0)+(8 if (micro or hypo) and not high_rbc and np.isfinite(rbc) else 0)+(8 if (micro or hypo) and d["mentzer_index"] >= t["mentzer_beta_like"] else 0)+(-12 if hba2_high else 0))
    
    # A disease-specific score needs a measurement that can assess that group.
    if np.isnan(hba2) and np.isnan(hbf):
        beta = np.nan
    if np.isnan(hba2) and n["hbh_inclusion"] not in {"Negative", "Positive"} and not any(v > 0 for v in (bart, hbh, hbcs)):
        alpha = np.nan
    if np.isnan(hbe) and n["dcip"] not in {"Negative", "Positive"} and not (n["hba2e_percent"] > 25):
        hbe_score = np.nan
    if np.isnan(ferritin):
        iron = np.nan
    scores = {"β-thalassemia trait / HBB variant pattern": beta, "α-thalassemia carrier / HbH-spectrum pattern": alpha,
              "HbE / β-globin structural variant pattern": hbe_score, "Iron deficiency or mixed microcytosis pattern": iron}
    eligible = {name: value for name, value in scores.items() if np.isfinite(value)}
    top_pattern = max(eligible, key=eligible.get) if eligible else "Insufficient data for phenotype ranking"
    consult_score = eligible.get(top_pattern, np.nan)
    severe = critical_hb_flag(hb, t["severe_hb"])
    risk = "High" if consult_score >= 75 else "Moderate" if consult_score >= 45 else "Low / inconclusive"
    
    evidence=[]
    if n["typing_data_warning"]:
        evidence.append(n["typing_data_warning"])
    if n["inflammation_context"]:
        evidence.append("Inflammation/infection is reported; ferritin may be increased and should be interpreted with clinical context and other iron studies.")
    if n["other_variant_text"]:
        evidence.append(f"Other reported hemoglobin variant: {n['other_variant_text']}.")
    if severe: evidence.append(f"Critical Hb: {hb:g} g/dL is below the configured threshold of {t['severe_hb']:g} g/dL.")
    if hb_anemia: evidence.append(f"Hb below age/sex/pregnancy-adjusted anemia threshold ({hb:g} g/dL < {dynamic_anemia_hb:g} g/dL).")
    if micro: evidence.append(f"Microcytosis: MCV {mcv:g} fL < {dynamic_mcv_t:g} fL (Adjusted for age).")
    if hypo: evidence.append(f"Hypochromia: MCH {mch:g} pg < {dynamic_mch_t:g} pg (Adjusted for age).")
    if high_rbc: evidence.append(f"Relatively high RBC count ({rbc:g} ×10¹²/L), supportive of thalassemia carrier physiology when microcytosis is present.")
    if hba2_high: evidence.append(f"HbA2 is elevated ({hba2:g}%), supporting β-thalassemia trait in the appropriate context.")
    if hbf_high: evidence.append(f"HbF is increased ({hbf:g}%), which can accompany β-thalassemia/HBB variants.")
    if hbe_present: evidence.append(f"HbE fraction is present/increased ({hbe:g}%).")
    if dcip_pos: evidence.append("DCIP screening is positive, supporting HbE or unstable Hb reflex workup.")
    if of_pos: evidence.append("Osmotic fragility screening is positive, consistent with microcytic/hypochromic red-cell phenotype.")
    if hbh_pos: evidence.append("HbH inclusion body is positive, raising concern for HbH disease or α-thalassemia spectrum.")
    if ferritin_low: evidence.append(f"Ferritin is low ({ferritin:g} ng/mL), favoring iron deficiency or mixed thalassemia + iron deficiency.")
    iron_results = [("serum iron", n["serum_iron"], "µg/dL"), ("TIBC", n["tibc"], "µg/dL"),
                    ("transferrin saturation", n["transferrin_saturation"], "%")]
    available_iron_results = [f"{label} {value:g} {unit}" for label, value, unit in iron_results if np.isfinite(value)]
    if available_iron_results:
        evidence.append("Additional iron studies recorded: " + "; ".join(available_iron_results) + ". Interpret against the laboratory method-specific reference intervals.")
    if age_specific_review:
        evidence.append("Hb fractions change during early development. Review the raw fractions against pediatric references for this age and method.")
    
    combined_peak = n["hba2e_percent"]
    typing_peak = hba2 if np.isfinite(hba2) else combined_peak
    peak_name = "HbA2" if np.isfinite(hba2) else "HbA2/E"

    extra_hb = []
    if not np.isnan(bart) and bart > 0: extra_hb.append(f"Bart: {bart}%")
    if not np.isnan(hbh) and hbh > 0: extra_hb.append(f"HbH: {hbh}%")
    if not np.isnan(hbcs) and hbcs > 0: extra_hb.append(f"HbCS: {hbcs}%")
    
    if extra_hb:
        evidence.append(f"Reported Hb variants: {', '.join(extra_hb)}.")
        if typing_supported:
            top_pattern = "Suspected α-thalassemia / HbH Disease Spectrum"
            risk = "High"
            consult_score = 100.0

    if typing_supported and not extra_hb:
        if hbe_present or combined_peak > 25:
            top_pattern = "Suspected Hb E / β-globin structural variant pattern"
            risk = "High"; consult_score = max(consult_score, hbe_score, 75.0)
        elif hba2_high and hba2 <= 10:
            top_pattern = "Suspected Beta-Thalassemia Trait with or without alpha-thalassemia"
            risk = "High"; consult_score = 100.0
        elif hbf_review:
            top_pattern = "Elevated HbF requiring hemoglobin analysis review"
            risk = "High"
            consult_score = max(consult_score, 75.0)
    if np.isfinite(typing_peak):
        evidence.append(f"{peak_name} reported: {typing_peak:g}%.")

    core_fields = {"age": "age", "hb_g_dl": "Hb", "mcv_fl": "MCV", "mch_pg": "MCH", "rbc_10e12_l": "RBC"}
    missing = [label for field, label in core_fields.items() if not np.isfinite(n[field])]
    if not eligible:
        missing.append("Hb analysis, ferritin, DCIP or HbH inclusion")
    n["missing_for_ranking"] = ", ".join(missing)
    n["ranking_available"] = not missing and typing_supported
    if not n["ranking_available"]:
        if fraction_conflict:
            top_pattern, risk = "Phenotype ranking withheld pending verification of Hb fractions", FRACTION_REVIEW
        elif age_specific_review:
            top_pattern, risk = "Pediatric age-specific interpretation required", "Age-specific review"
        else:
            top_pattern, risk = "Insufficient data for phenotype ranking", "Insufficient data"
        beta = alpha = iron = hbe_score = consult_score = np.nan
    elif risk == "Low / inconclusive" and not (ferritin_low or hbh_pos or dcip_pos):
        top_pattern = "No dominant screening pattern"
    if hbf_review and risk == "Insufficient data":
        risk = "High"
    if severe:
        risk = "Critical review"
    ee_eligible = (typing_supported and n["hb_method"] in {"CE", "CZE"} and yn(source.get("ee_sop_eligible"))
                   and n["transfusion_recent"] is False and n["hba_percent"] == 0 and hbe > 0
                   and np.isfinite(hba2) and np.isfinite(hbf))
    n["ee_sop_eligible"] = yn(source.get("ee_sop_eligible"))
    d["ee_score"] = round(7.3 * hba2 + hbf, 2) if ee_eligible else np.nan

    if missing: evidence.append("Phenotype ranking requires: " + ", ".join(missing) + ".")
    if not evidence: evidence.append("No strong abnormal screening pattern was detected from the supplied values.")
    
    n["review_action"] = REVIEW_ACTIONS[risk]
    recommendations=[]
    if risk == "Low / inconclusive" and (of_pos or dcip_pos):
        n["review_action"] = "Review positive screening findings under the laboratory SOP"
        recommendations.append(n["review_action"] + ".")
    if severe: recommendations.append("Review the critical Hb result promptly according to the laboratory's critical-result SOP.")
    if fraction_conflict: recommendations.append(REVIEW_ACTIONS[FRACTION_REVIEW] + " before interpreting this pattern.")
    if hbf_review: recommendations.append(f"Review the measured HbF of {hbf:g}% against the assay reference and clinical history even when HbA2 is unavailable.")
    if age_specific_review: recommendations.append("Request age- and method-specific pediatric interpretation of the hemoglobin analysis.")
    if missing: recommendations.append("Complete the missing inputs before interpreting phenotype scores.")
    if typing_supported and (risk == "High" or hba2_high or hbe_present or hbh_pos): recommendations.append("Review hemoglobin analysis and consider molecular confirmation guided by the full laboratory pattern.")
    if hba2_high: recommendations.append("Reflex to HBB mutation panel/sequencing if β-thalassemia carrier confirmation is clinically or reproductively relevant.")
    if typing_supported and (alpha >= 45 or hbh_pos or extra_hb): recommendations.append("Reflex to HBA1/HBA2 deletion-duplication analysis; add nondeletional α-globin variant testing when HbH/Constant Spring is suspected.")
    if hbe_score >= 45: recommendations.append("Confirm HbE by Hb analysis and targeted HBB c.79G>A testing if genotype documentation is required.")
    if iron >= 45: recommendations.append("Evaluate iron status and inflammatory context; repeat HbA2 interpretation after iron repletion if values are borderline.")
    if n["pregnant"] or n["family_history"]: recommendations.append("Recommend partner testing and genetic counseling pathway if a carrier state is confirmed or strongly suspected.")
    if n["transfusion_recent"]: recommendations.append("Interpret Hb fractions with caution; recent transfusion may mask endogenous Hb patterns.")
    if not recommendations: recommendations.append("Review smear and clinical context; repeat screening or order Hb analysis if population/family risk is high.")
    if not np.isfinite(hba2) and not np.isfinite(hbe) and not np.isfinite(n["hba2e_percent"]):
        recommendations.append("Consider hemoglobin analysis (HPLC or capillary electrophoresis) if not already performed.")
    
    caveats=[]
    if age_specific_review:
        caveats.append(f"Below {MIN_TYPING_AGE_YEARS} years this prototype defers phenotype ranking and EE scoring to pediatric review. "
                       f"Infant Hb fractions (Wong et al.): {INFANT_REFERENCE}. HbA2 development (BSH guideline): {BSH_REFERENCE}")
    if n["transfusion_recent"]: caveats.append("Recent transfusion can invalidate Hb fraction interpretation.")
    if ferritin_low: caveats.append("Iron deficiency can modify red-cell indices and may reduce or obscure HbA2 elevation.")
    if risk == "Low / inconclusive": caveats.append("Low score does not exclude silent α-thalassemia or rare globin variants.")
    
    return ScreeningResult(n["sample_id"], top_pattern, risk, consult_score, round(beta,1), round(alpha,1), round(hbe_score,1), round(iron,1), severe, micro, hypo, anemia, evidence, recommendations, caveats, d, n)

def analyze_dataframe(df: pd.DataFrame, thresholds: dict[str, float] | None = None) -> pd.DataFrame:
    return _analyze_records([canonical_screening_record(row) for row in df.to_dict("records")], thresholds)


def analyze_screening_csv(data: bytes, thresholds: dict[str, float] | None = None) -> tuple[pd.DataFrame, list[str]]:
    records = []
    ignored = []
    for line, raw in csv_records(data):
        row = canonical_screening_record(raw, line)
        if not records:
            ignored = [name for name in raw if SCREENING_ALIASES.get(name, name) not in SCREENING_COLUMNS]
            fields = set(row).intersection(SCREENING_COLUMNS) - {
                "sample_id", "age", "sex", "data_source", "ee_sop_eligible", "hb_method",
            }
            if not fields:
                raise ValueError("ไม่พบคอลัมน์ผลตรวจที่รองรับ · " + ", ".join(raw))
        validate_screening_record(row, line)
        row["data_source"] = "Synthetic example" if row.get("data_source") == "Synthetic example" else "Uploaded CSV"
        row["source_csv_line"] = line
        records.append(row)
    if not records:
        raise ValueError("ไม่พบแถวข้อมูลในไฟล์ CSV")
    return _analyze_records(records, thresholds), ignored


def _analyze_records(records: list[dict], thresholds: dict[str, float] | None) -> pd.DataFrame:
    supplied = Counter(str(row["sample_id"]).strip() for row in records if not is_missing(row.get("sample_id")))
    used = set(supplied)
    results = []
    next_id = 1
    for index, row in enumerate(records, 1):
        if is_missing(row.get("sample_id")):
            next_id = max(next_id, index)
            while f"CASE-{next_id:03d}" in used:
                next_id += 1
            row["sample_id"] = f"CASE-{next_id:03d}"
            used.add(row["sample_id"])
            status = "Generated"
        else:
            row["sample_id"] = str(row["sample_id"]).strip()
            status = "Duplicate supplied ID" if supplied[row["sample_id"]] > 1 else "Supplied"
        result = _analyze_record(row, thresholds).to_flat_dict()
        result["sample_id_status"] = status
        if "source_csv_line" in row:
            result["source_csv_line"] = row["source_csv_line"]
        results.append(result)
    return pd.DataFrame(results)

def example_screening_dataframe() -> pd.DataFrame:
    df = pd.DataFrame([
        {"sample_id":"CASE-BTT-001","age":24,"sex":"Female","hb_g_dl":11.2,"rbc_10e12_l":5.8,"hct_percent":35,"mcv_fl":67,"mch_pg":20.5,"mchc_g_dl":31.2,"rdw_percent":14.2,"retic_percent":1.2,"ferritin_ng_ml":85,"hba_percent":94,"hba2_percent":5.1,"hbf_percent":1.2,"hbe_percent":0,"oft":"Positive","dcip":"Negative","hbh_inclusion":"Negative","transfusion_recent":False,"pregnant":False,"smear_target_cells":True,"family_history":True},
        {"sample_id":"CASE-HBE-002","age":29,"sex":"Male","hb_g_dl":12.4,"rbc_10e12_l":5.2,"hct_percent":38,"mcv_fl":74,"mch_pg":23,"mchc_g_dl":31,"rdw_percent":14,"retic_percent":1.0,"ferritin_ng_ml":90,"hba_percent":72,"hba2_percent":3.8,"hbf_percent":0.8,"hbe_percent":23.5,"oft":"Positive","dcip":"Positive","hbh_inclusion":"Negative","transfusion_recent":False,"pregnant":False,"smear_target_cells":True,"family_history":False},
        {"sample_id":"CASE-ALPHA-003","age":19,"sex":"Female","hb_g_dl":11.8,"rbc_10e12_l":5.7,"hct_percent":36,"mcv_fl":69,"mch_pg":21,"mchc_g_dl":32,"rdw_percent":13.7,"retic_percent":1.3,"ferritin_ng_ml":110,"hba_percent":96.7,"hba2_percent":2.5,"hbf_percent":0.4,"hbe_percent":0,"oft":"Positive","dcip":"Negative","hbh_inclusion":"Negative","transfusion_recent":False,"pregnant":False,"smear_target_cells":False,"family_history":True},
        {"sample_id":"CASE-HBH-004","age":33,"sex":"Female","hb_g_dl":8.8,"rbc_10e12_l":5.9,"hct_percent":30,"mcv_fl":58,"mch_pg":18,"mchc_g_dl":30,"rdw_percent":18.5,"retic_percent":3.2,"ferritin_ng_ml":135,"hba_percent":88,"hba2_percent":1.8,"hbf_percent":0.9,"hbe_percent":0,"oft":"Positive","dcip":"Negative","hbh_inclusion":"Positive","transfusion_recent":False,"pregnant":False,"smear_target_cells":True,"family_history":True},
        {"sample_id":"CASE-IDA-005","age":38,"sex":"Female","hb_g_dl":9.7,"rbc_10e12_l":4.2,"hct_percent":31,"mcv_fl":72,"mch_pg":22,"mchc_g_dl":30.6,"rdw_percent":18.2,"retic_percent":0.9,"ferritin_ng_ml":8,"hba_percent":97,"hba2_percent":2.6,"hbf_percent":0.3,"hbe_percent":0,"oft":"Negative","dcip":"Negative","hbh_inclusion":"Negative","transfusion_recent":False,"pregnant":False,"smear_target_cells":False,"family_history":False},
        {"sample_id":"CASE-BORDER-006","age":30,"sex":"Male","hb_g_dl":13.5,"rbc_10e12_l":5.4,"hct_percent":41,"mcv_fl":79,"mch_pg":26,"mchc_g_dl":32,"rdw_percent":14.8,"retic_percent":1.0,"ferritin_ng_ml":34,"hba_percent":95.8,"hba2_percent":3.4,"hbf_percent":0.9,"hbe_percent":0,"oft":"Positive","dcip":"Negative","hbh_inclusion":"Negative","transfusion_recent":False,"pregnant":False,"smear_target_cells":False,"family_history":False},
    ])
    df["hba2e_percent"] = np.nan
    # 5. เพิ่ม Mock data สำหรับสร้าง Template ไฟล์ CSV
    df["bart_percent"] = np.nan
    df["hbh_percent"] = np.nan
    df["hbcs_percent"] = np.nan
    df["hb_method"] = "CZE"
    df["data_source"] = "Synthetic example"
    return df[[c for c in SCREENING_COLUMNS if c in df.columns]]
