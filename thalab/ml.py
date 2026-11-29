from __future__ import annotations

import numpy as np
import pandas as pd

from .core import FRACTION_REVIEW, analyze_dataframe, safe_num

ML_FEATURE_COLUMNS = [
    "hb_g_dl",
    "rbc_10e12_l",
    "mcv_fl",
    "mch_pg",
    "rdw_percent",
    "ferritin_ng_ml",
    "hba2_percent",
    "hbf_percent",
    "hbe_percent",
    "mentzer_index",
]

# Interpretable laboratory prototypes. These are not a substitute for a locally
# trained classifier; they provide a safe ML-shaped baseline for UI validation,
# feature export, and later replacement by a fitted model.
PHENOTYPE_PROTOTYPES = {
    "β-thalassemia trait-like": {
        "hb_g_dl": 11.5,
        "rbc_10e12_l": 5.6,
        "mcv_fl": 67.0,
        "mch_pg": 21.0,
        "rdw_percent": 14.0,
        "ferritin_ng_ml": 80.0,
        "hba2_percent": 5.0,
        "hbf_percent": 1.2,
        "hbe_percent": 0.0,
        "mentzer_index": 12.0,
    },
    "α-thalassemia carrier-like": {
        "hb_g_dl": 12.0,
        "rbc_10e12_l": 5.5,
        "mcv_fl": 70.0,
        "mch_pg": 22.0,
        "rdw_percent": 13.5,
        "ferritin_ng_ml": 90.0,
        "hba2_percent": 2.5,
        "hbf_percent": 0.6,
        "hbe_percent": 0.0,
        "mentzer_index": 12.8,
    },
    "HbE / structural variant-like": {
        "hb_g_dl": 12.0,
        "rbc_10e12_l": 5.2,
        "mcv_fl": 74.0,
        "mch_pg": 23.0,
        "rdw_percent": 14.0,
        "ferritin_ng_ml": 80.0,
        "hba2_percent": 3.8,
        "hbf_percent": 0.8,
        "hbe_percent": 24.0,
        "mentzer_index": 14.0,
    },
    "Iron deficiency-like": {
        "hb_g_dl": 9.8,
        "rbc_10e12_l": 4.2,
        "mcv_fl": 72.0,
        "mch_pg": 22.0,
        "rdw_percent": 18.5,
        "ferritin_ng_ml": 8.0,
        "hba2_percent": 2.5,
        "hbf_percent": 0.4,
        "hbe_percent": 0.0,
        "mentzer_index": 17.0,
    },
    "Non-carrier / normal-like": {
        "hb_g_dl": 13.5,
        "rbc_10e12_l": 4.8,
        "mcv_fl": 88.0,
        "mch_pg": 29.0,
        "rdw_percent": 13.0,
        "ferritin_ng_ml": 75.0,
        "hba2_percent": 2.7,
        "hbf_percent": 0.5,
        "hbe_percent": 0.0,
        "mentzer_index": 18.0,
    },
}

_FEATURE_SCALE = {
    "hb_g_dl": 2.5,
    "rbc_10e12_l": 1.1,
    "mcv_fl": 12.0,
    "mch_pg": 4.0,
    "rdw_percent": 4.0,
    "ferritin_ng_ml": 60.0,
    "hba2_percent": 2.0,
    "hbf_percent": 2.0,
    "hbe_percent": 14.0,
    "mentzer_index": 5.0,
}


def ml_feature_matrix(df: pd.DataFrame) -> pd.DataFrame:
    """Features for callers supplying raw laboratory records."""
    return analyze_dataframe(df).reindex(columns=["sample_id", *ML_FEATURE_COLUMNS])


def phenotype_similarity(df: pd.DataFrame) -> pd.DataFrame:
    """Prototype-based phenotype similarity for demo ML workflows.

    The returned score is a similarity measure from 0 to 100, not a calibrated
    probability. Replace this function with a locally trained and validated model
    when molecular-confirmed labels are available.
    """
    return similarity_from_features(analyze_dataframe(df))


def similarity_from_features(features: pd.DataFrame) -> pd.DataFrame:
    """Compare measurements already normalized by the screening engine."""
    out_rows: list[dict[str, float | str]] = []
    for _, row in features.iterrows():
        if not row["ranking_available"]:
            status = "Age-specific review" if row["age_specific_review"] else "Insufficient data"
            if row.get("typing_fraction_conflict", False):
                status = FRACTION_REVIEW
            out_rows.append({"sample_id": row["sample_id"], "ml_prototype_pattern": status,
                             "ml_runner_up": status, "ml_similarity_score": np.nan, "ml_runner_up_score": np.nan,
                             "ml_note": "Prototype comparison withheld."})
            continue
        distances: dict[str, float] = {}
        for label, proto in PHENOTYPE_PROTOTYPES.items():
            parts = []
            for col in ML_FEATURE_COLUMNS:
                value = safe_num(row.get(col))
                if np.isnan(value):
                    continue
                parts.append(((value - proto[col]) / _FEATURE_SCALE[col]) ** 2)
            distances[label] = float(np.sqrt(np.mean(parts))) if parts else np.inf
        best_label = min(distances, key=distances.get)
        best_distance = distances[best_label]
        similarity = 0.0 if not np.isfinite(best_distance) else 100.0 / (1.0 + best_distance)
        sorted_labels = sorted(distances, key=distances.get)
        second_label = sorted_labels[1] if len(sorted_labels) > 1 else ""
        second_similarity = 0.0 if not second_label or not np.isfinite(distances[second_label]) else 100.0 / (1.0 + distances[second_label])
        out_rows.append(
            {
                "sample_id": row["sample_id"],
                "ml_prototype_pattern": best_label,
                "ml_similarity_score": round(similarity, 1),
                "ml_runner_up": second_label,
                "ml_runner_up_score": round(second_similarity, 1),
                "ml_note": "Prototype similarity only; replace with validated local model for diagnostic use.",
            }
        )
    return pd.DataFrame(out_rows)
