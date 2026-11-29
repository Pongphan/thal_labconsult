"""Deterministic, versioned Mendelian rule engine for supported genotypes."""
from __future__ import annotations

from itertools import product
from typing import Any

from thalab.genetics import ALPHA_GENOTYPES, BETA_GENOTYPES, UnsupportedAlleleError, classify_genotype

RULE_VERSION = "thalink-genetic-rules-1.0.0"
VALIDATION_STATUS = "requires_specialist_validation"
GENOTYPES = {"alpha": ALPHA_GENOTYPES, "beta": BETA_GENOTYPES}
ALLELE_ORDER = {
    "alpha": ["--SEA", "--THAI", "-\u03b1", "\u03b1CS\u03b1", "\u03b1\u03b1"],
    "beta": ["\u03b2A", "\u03b20", "\u03b2+", "\u03b2E"],
}
ALLELE_ID_CANDIDATES = {
    "alpha": {
        "αα": ["HBA_WT"], "-α": ["A37_DEL", "A42_DEL"],
        "--SEA": ["SEA_DEL"], "--THAI": ["THAI_DEL"], "αCSα": ["CS"],
    },
    "beta": {
        "βA": ["HBB_WT"], "βE": ["HBE"],
        "β0": ["CD41_42", "IVS1_1", "CD17", "CD71_72"],
        "β+": ["IVS1_5", "PROM28", "CAP40_43"],
    },
}
RISK_CLASS_ORDER = ("minimal", "low", "moderate", "high", "critical")


def normalize_allele_pair(gene: str, allele1: str, allele2: str) -> str:
    """Canonicalize order only; distinct molecular alleles remain distinct."""
    if gene not in ALLELE_ORDER:
        raise UnsupportedAlleleError(f"Unknown gene system: {gene}")
    rank = {allele: index for index, allele in enumerate(ALLELE_ORDER[gene])}
    if allele1 not in rank or allele2 not in rank:
        raise UnsupportedAlleleError("Unsupported allele in genotype")
    return "/".join(sorted((allele1, allele2), key=rank.__getitem__))


def normalize_genotype(gene: str, value: str | None) -> str | None:
    """Resolve only catalogued selectable parental genotype labels."""
    if gene not in GENOTYPES or not value or value.strip().casefold() in {
        "unknown", "not tested", "unresolved", "pending", "indeterminate", "invalid"
    }:
        return None
    parts = [part.strip() for part in value.strip().split("/")]
    if len(parts) != 2 or any(not part for part in parts):
        return None
    try:
        canonical = normalize_allele_pair(gene, *parts)
    except UnsupportedAlleleError:
        return None
    for label, alleles in GENOTYPES[gene].items():
        try:
            if normalize_allele_pair(gene, *alleles) == canonical:
                return label
        except UnsupportedAlleleError:
            continue
    return None


def genotype_text(gene: str, label: str | None) -> str | None:
    if gene not in GENOTYPES or not label or label not in GENOTYPES[gene]:
        return None
    return normalize_allele_pair(gene, *GENOTYPES[gene][label])


def unresolved_interpretation(reason: str = "Genotype or allele is outside the approved rule catalog") -> dict[str, Any]:
    return {
        "status": "unresolved", "category": "unresolved", "phenotype": None,
        "severity": "unresolved", "rule_id": None, "rule_version": RULE_VERSION,
        "validation_status": VALIDATION_STATUS, "review_status": "requires_laboratory_review",
        "unresolved_reason": reason,
    }


def _category(severity: str) -> str:
    if severity in {"critical", "high"}:
        return "disease_associated_review"
    if severity in {"moderate", "low"}:
        return "carrier_or_variant_associated"
    return "within_assessed_model_scope"


def interpret_alleles(gene: str, allele1: str, allele2: str) -> dict[str, Any]:
    try:
        canonical = normalize_allele_pair(gene, allele1, allele2)
        result = classify_genotype(gene, *canonical.split("/"))
    except (UnsupportedAlleleError, ValueError) as exc:
        return unresolved_interpretation(str(exc))
    return {
        **result, "category": _category(result["severity"]),
        "allele_identifier_candidates": [ALLELE_ID_CANDIDATES[gene][allele]
                                          for allele in canonical.split("/")],
        "rule_version": RULE_VERSION, "validation_status": VALIDATION_STATUS,
        "data_entry_source": "standalone_manual_genotype",
        "review_status": "draft_requires_specialist_review",
    }


def interpret_genotype(gene: str, label: str | None) -> dict[str, Any]:
    if gene not in GENOTYPES or not label or label not in GENOTYPES[gene]:
        return unresolved_interpretation()
    return interpret_alleles(gene, *GENOTYPES[gene][label])


def inheritance_assessment(gene: str, parent_a: str | None, parent_b: str | None,
                           data_entry_source: str = "manual_confirmed_genotype") -> dict[str, Any]:
    """Return independent raw Punnett cells and normalized aggregate offspring results."""
    if gene not in GENOTYPES or parent_a not in GENOTYPES.get(gene, {}) or parent_b not in GENOTYPES.get(gene, {}):
        return {
            "status": "unavailable", "raw_outcomes": [], "outcomes": [],
            "total_probability": None, "risk_class_probabilities": {},
            "rule_version": RULE_VERSION, "validation_status": VALIDATION_STATUS,
            "data_entry_source": data_entry_source, "review_status": "requires_laboratory_review",
        }
    gametes_a, gametes_b = GENOTYPES[gene][parent_a], GENOTYPES[gene][parent_b]
    cell_probability = 100.0 / (len(gametes_a) * len(gametes_b))
    raw_outcomes = []
    for gamete_a, gamete_b in product(gametes_a, gametes_b):
        child = normalize_allele_pair(gene, gamete_a, gamete_b)
        interpretation = interpret_alleles(gene, gamete_a, gamete_b)
        raw_outcomes.append({
            "parent_a_gamete": gamete_a, "parent_b_gamete": gamete_b,
            "offspring_genotype": f"{gamete_a}/{gamete_b}",
            "genotype": child, "probability": cell_probability,
            "interpretation": interpretation,
        })
    buckets: dict[str, dict[str, Any]] = {}
    for cell in raw_outcomes:
        key = cell["genotype"]
        if key not in buckets:
            buckets[key] = {
                "genotype": key, "probability": 0.0,
                "interpretation": cell["interpretation"],
            }
        buckets[key]["probability"] += cell["probability"]
    outcomes = sorted(buckets.values(), key=lambda row: (
        RISK_CLASS_ORDER.index(row["interpretation"]["severity"])
        if row["interpretation"]["severity"] in RISK_CLASS_ORDER else len(RISK_CLASS_ORDER),
        row["genotype"],
    ))
    risk_class_probabilities: dict[str, float] = {}
    for item in outcomes:
        severity = item["interpretation"]["severity"]
        if severity in RISK_CLASS_ORDER:
            risk_class_probabilities[severity] = risk_class_probabilities.get(severity, 0.0) + item["probability"]
    total = sum(item["probability"] for item in outcomes)
    unresolved = any(item["interpretation"]["status"] != "interpreted" for item in outcomes)
    return {
        "status": "unresolved" if unresolved else "resolved",
        "raw_outcomes": raw_outcomes, "outcomes": outcomes,
        "total_probability": None if unresolved else total,
        "risk_class_probabilities": risk_class_probabilities,
        "input_genotypes": {"parent_a": parent_a, "parent_b": parent_b},
        "applied_rule_ids": sorted({cell["interpretation"]["rule_id"] for cell in raw_outcomes
                                     if cell["interpretation"]["rule_id"]}),
        "rule_version": RULE_VERSION, "validation_status": VALIDATION_STATUS,
        "data_entry_source": data_entry_source,
        "review_status": "draft_requires_specialist_review",
    }


def joint_probability_percent(probability_a: float, probability_b: float) -> float:
    """Joint probability for explicitly independent systems, in percent units."""
    if not (0 <= probability_a <= 100 and 0 <= probability_b <= 100):
        raise ValueError("Probabilities must be between 0 and 100 percent")
    return probability_a * probability_b / 100
