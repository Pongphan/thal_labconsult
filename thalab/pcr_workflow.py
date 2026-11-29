"""PCR assessment data used by the individual and couple workspaces."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math

import pandas as pd

from thalab.csv_records import csv_records
from thalab.genetics import (
    ALPHA_GENOTYPES, BETA_GENOTYPES, CAP40_REVIEW, allele_dataframe, punnett,
)


GENES = {"alpha": "α-globin (HBA1/HBA2)", "beta": "β-globin (HBB)"}
GENOTYPES = {"alpha": ALPHA_GENOTYPES, "beta": BETA_GENOTYPES}
PROBABILITY_FIELD = "genotype_probability_percent_per_pregnancy"
MIXED = "Combined panel"
METHODS = {"alpha": ["Gap-PCR", "ARMS-PCR", "Sequencing", MIXED], "beta": ["ARMS-PCR", "Sequencing", "RFLP", MIXED]}
CALLS = ["Detected", "Not detected", "Not tested", "Indeterminate", "Invalid", "Pending confirmation"]
QC = ["Pending", "Passed", "Failed"]
UNMODELED_TARGETS = {"FIL_DEL", "PAKSE", "QS"}
CAP_CONFIRMED = "β+ confirmed in laboratory report"
CAP_DECISIONS = ["Pending", "Unresolved / excluded from inheritance", CAP_CONFIRMED]
PANEL = allele_dataframe().set_index("target_code")
RESULT_ALIASES = {
    **dict.fromkeys(("positive", "pos", "+", "detected", "present", "yes", "true", "1"), CALLS[0]),
    **dict.fromkeys(("negative", "neg", "-", "not detected", "absent", "no", "false", "0"), CALLS[1]),
    **dict.fromkeys(("not tested", "not performed", "not done"), CALLS[2]),
    **dict.fromkeys(("inconclusive", "indeterminate", "equivocal"), CALLS[3]),
    "invalid": CALLS[4],
    **dict.fromkeys(("pending", "pending confirmation", "awaiting confirmation"), CALLS[5]),
}


def available_targets(gene: str, method: str) -> list[str]:
    mask = (PANEL["system"] == gene) & (PANEL["variant_class"] != "normal")
    if method != MIXED:
        mask &= PANEL["method"].str.contains(method, case=False, regex=False)
    return PANEL.index[mask].tolist()


def parse_csv(data: bytes, profiles: dict) -> list[dict]:
    """Accept the project's PCR CSV schema, preserving identifiers such as 001."""
    by_id = {p["sample_id"]: person for person, p in profiles.items()}
    if len(by_id) != len(profiles):
        raise ValueError("รหัสตัวอย่างของแต่ละบุคคลต้องไม่ซ้ำกัน")
    seen, rows = set(), []
    for line, row in csv_records(data, required=("sample_id", "target_code", "result")):
        prefix = f"แถว {line} · "
        sample, target = row["sample_id"].strip(), row["target_code"].strip().upper()
        if sample not in by_id:
            raise ValueError(prefix + "รหัสตัวอย่างไม่ตรงกับข้อมูลบุคคล")
        person = by_id[sample]
        if target not in PANEL.index:
            raise ValueError(prefix + "ไม่พบ target_code นี้ในแผงอัลลีล")
        gene = PANEL.at[target, "system"]
        method = profiles[person]["methods"].get(gene)
        if not method or target not in available_targets(gene, method):
            raise ValueError(prefix + "เป้าหมายไม่ตรงกับยีนและวิธีตรวจที่เลือก")
        if (person, target) in seen:
            raise ValueError(prefix + "พบเป้าหมายซ้ำในตัวอย่างเดียวกัน")
        seen.add((person, target))
        call = RESULT_ALIASES.get(row["result"].strip().lower())
        if not call:
            raise ValueError(prefix + "กรุณาระบุสถานะผลตรวจที่รองรับ")
        size_text = row.get("observed_bp", "").strip()
        try:
            size = float(size_text) if size_text else None
        except ValueError as exc:
            raise ValueError(prefix + "ขนาดแถบต้องเป็นตัวเลข bp") from exc
        if size is not None and (not math.isfinite(size) or size <= 0 or size > 1000000):
            raise ValueError(prefix + "ขนาดแถบอยู่นอกช่วง 0–1,000,000 bp")
        if size is not None and method == "Sequencing":
            raise ValueError(prefix + "ให้เว้นช่อง observed_bp สำหรับผลจากการตรวจ Sequencing")
        rows.append(dict(person=person, sample_id=sample, gene=gene, target_code=target, result=call,
                         run_id=row.get("run_id", "").strip(),
                         observed_bp=size, lane=row.get("lane", "").strip() or f"{person}-{target}"))
    for person, profile in profiles.items():
        for gene in profile["methods"]:
            group = [r for r in rows if r["person"] == person and r["gene"] == gene]
            if not group:
                raise ValueError(f"กรุณาเพิ่มผลของ Person {person} สำหรับ {GENES[gene]}")
            if len({r["run_id"] for r in group}) > 1:
                raise ValueError(f"กรุณาแยกรอบตรวจ (run_id) ของ Person {person} · {GENES[gene]} ก่อนยืนยัน controls")
    return rows


def evidence_digest(value) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def review_rows(rows: list[dict]) -> list[dict]:
    """Compare a measurement only against the range supplied by the reporting lab for that assay."""
    result = []
    for row in rows:
        code, call = row["target_code"], row["result"]
        measured, reference = row.get("observed_bp"), row.get("band_reference")
        comparison, discrepant = "No laboratory comparison", False
        if reference is not None:
            low, high = reference["min_bp"], reference["max_bp"]
            if not reference["sop_id"].strip() or not (0 < low <= high <= 1_000_000):
                raise ValueError("กรุณาระบุ SOP และตรวจสอบช่วงขนาดแถบ")
            if reference["method"] != row.get("method") or reference["method"] not in METHODS[row["gene"]] or reference["method"] in {MIXED, "Sequencing"}:
                raise ValueError("วิธีตรวจของช่วงอ้างอิงต้องตรงกับวิธีที่ใช้วัดแถบ")
            if measured is not None:
                within = low <= measured <= high
                comparison = "Within laboratory range" if within else "Outside laboratory range"
                discrepant = (call == "Detected" and not within) or (call == "Not detected" and within)
        reason = row.get("adjudication_reason", "").strip() if discrepant else ""
        reviewed = dict(row, common_name=PANEL.at[code, "common_name"], band_comparison=comparison,
                        band_discrepancy=discrepant, adjudication_reason=reason, needs_review=(
            call in {"Inconclusive", "Indeterminate", "Invalid", "Pending confirmation"}
            or (discrepant and not reason)))
        if code == "CAP40_43" and call == "Detected":
            interpretation = row.get("lab_interpretation", {})
            reviewed["curation"] = CAP40_REVIEW.copy()
            if interpretation.get("decision") != CAP_CONFIRMED or not interpretation.get("basis", "").strip():
                reviewed["needs_review"] = True
        result.append(reviewed)
    return result


def compatible_genotypes(gene: str, rows: list[dict], *, independent_report: bool = False) -> list[str]:
    """Return possible genotype labels only from interpretable detected evidence.

    A negative-only panel yields no candidates. For an independently confirmed
    report, return only labels that do not contradict any interpretable call.
    """
    tested = [row for row in rows if row.get("result") != "Not tested"]
    if gene not in GENOTYPES or not tested or any(
        row.get("needs_review") or row.get("result") not in {"Detected", "Not detected"} for row in tested
    ):
        return []
    alpha = {"SEA_DEL": "--SEA", "THAI_DEL": "--THAI", "A37_DEL": "-α", "A42_DEL": "-α", "CS": "αCSα"}
    components = []
    excluded = set()
    for row in tested:
        code = row["target_code"]
        if code in {"HBA_WT", "HBB_WT"}:
            continue
        allele = alpha.get(code, "outside model") if gene == "alpha" else (
            "βE" if code == "HBE" else PANEL.at[code, "variant_class"])
        if row["result"] == "Detected":
            if code == "CAP40_43":
                interpretation = row.get("lab_interpretation", {})
                if interpretation.get("decision") != CAP_CONFIRMED or not interpretation.get("basis", "").strip():
                    return []
                allele = "β+"
            components.append(allele)
        elif row["result"] == "Not detected" and code in {"SEA_DEL", "THAI_DEL", "CS", "HBE"}:
            # Other model categories (e.g. β0 or -α) each span multiple variants.
            excluded.add(allele)
    required = Counter(components)
    if not required and not independent_report:
        return []
    return [label for label, alleles in GENOTYPES[gene].items()
            if not excluded.intersection(alleles) and not (required - Counter(alleles))]


def inheritance(gene: str, first: str, second: str) -> list[dict]:
    """Return normalized aggregate offspring probabilities from the raw four cells."""
    table = punnett(GENOTYPES[gene][first], GENOTYPES[gene][second], gene)
    order = {
        "alpha": ["--SEA", "--THAI", "-α", "αCSα", "αα"],
        "beta": ["βA", "β0", "β+", "βE"],
    }[gene]
    rank = {allele: index for index, allele in enumerate(order)}
    totals = {}
    for row in table.to_dict("records"):
        child = "/".join(sorted(row["offspring_genotype"].split("/"), key=rank.__getitem__))
        totals[child] = totals.get(child, 0.0) + float(row["probability"])
    return [{"offspring_genotype": genotype, PROBABILITY_FIELD: probability}
            for genotype, probability in sorted(totals.items())]
