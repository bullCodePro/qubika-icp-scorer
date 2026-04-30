"""
score.py
--------
Aplica el ICP definido en config/icp.yaml a las cuentas enriquecidas.

LOGICA
======
Cada cuenta recibe un score 0-100 sumando puntos por:
  - Vertical fit (case study density de Qubika)
  - Tamaño (sweet spot 500-3000)
  - AI/Data momentum (hiring + AI mentions)
  - Stack signal (Databricks > Snowflake > AWS)
  - Geografia (US HQ)
  - Case study analog (hay caso de Qubika analogo)

Despues se aplican PENALTIES para anti-fits:
  - Competidores (-100): Globant, Endava, EPAM
  - Gigantes lockeados (-50): Walmart, JPMorgan
  - Demasiado grandes (-15): >10k empleados
  - Demasiado chicos (-5): <300 empleados

OUTPUT
======
DataFrame con columnas:
  - todas las del enriquecimiento
  - total_score
  - score_<dimension> (breakdown por señal)
  - flags (anti-fit detectados)
"""

from __future__ import annotations
from pathlib import Path
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
CONFIG_DIR = ROOT / "config"


def load_icp_config() -> dict:
    """Carga el ICP desde config/icp.yaml."""
    with open(CONFIG_DIR / "icp.yaml") as f:
        return yaml.safe_load(f)


def score_account(row: pd.Series, cfg: dict) -> dict:
    """Scorea una cuenta. Devuelve dict con total_score + breakdown + flags."""
    breakdown = {}

    # 1) Vertical fit
    vertical = row.get("vertical_hint", "")
    breakdown["vertical_fit"] = cfg["vertical_scores"].get(vertical, 0)

    # 2) Size fit
    band = row.get("employee_band", "unknown")
    breakdown["size_fit"] = cfg["size_scores"].get(band, 5)

    # 3) AI/Data momentum
    momentum = 0
    if bool(row.get("hiring_data_ml", False)):
        momentum += cfg["momentum_scores"]["hiring_data_ml"]
    if bool(row.get("homepage_mentions_ai", False)):
        momentum += cfg["momentum_scores"]["homepage_mentions_ai"]
    breakdown["ai_data_momentum"] = momentum

    # 4) Stack signal (con cap)
    stack = 0
    if bool(row.get("mentions_databricks", False)):
        stack += cfg["stack_scores"]["mentions_databricks"]
    if bool(row.get("mentions_snowflake", False)):
        stack += cfg["stack_scores"]["mentions_snowflake"]
    cloud = str(row.get("cloud_mentioned", "") or "")
    if "aws" in cloud:
        stack += cfg["stack_scores"]["cloud_aws"]
    breakdown["stack_signal"] = min(stack, cfg["stack_scores"]["stack_cap"])

    # 5) Geo
    country = row.get("country", "")
    breakdown["geo_fit"] = cfg["geo_scores"].get(country, cfg["geo_scores"]["other"])

    # 6) Case analog
    has_analog = vertical in cfg["verticals_with_case_analog"]
    breakdown["case_analog"] = 10 if has_analog else 0

    total = sum(breakdown.values())

    # Anti-fit penalties
    flags = []
    penalties = cfg["anti_fit_penalties"]

    if vertical == "competitor":
        total += penalties["competitor"]
        flags.append("ANTI_FIT_COMPETITOR")

    if vertical in ("retail-giant", "bank-giant"):
        total += penalties["giant_locked"]
        flags.append("ANTI_FIT_GIANT_LOCKED")

    if band == "10000+" and vertical not in ("competitor", "retail-giant", "bank-giant"):
        total += penalties["too_big"]
        flags.append("LIKELY_BIG4_LOCKED")

    if band == "<300":
        total += penalties["too_small"]
        flags.append("BELOW_BUDGET_THRESHOLD")

    return {
        "total_score": max(total, 0),
        **{f"score_{k}": v for k, v in breakdown.items()},
        "flags": "|".join(flags),
    }


def score_all(enriched: pd.DataFrame, cfg: dict = None) -> pd.DataFrame:
    """Scorea todas las cuentas y devuelve el DataFrame ordenado por score."""
    if cfg is None:
        cfg = load_icp_config()
    scores = enriched.apply(lambda r: score_account(r, cfg), axis=1, result_type="expand")
    out = pd.concat([enriched, scores], axis=1)
    return out.sort_values("total_score", ascending=False).reset_index(drop=True)


if __name__ == "__main__":
    enriched = pd.read_csv(DATA_DIR / "enriched_cache.csv")
    cfg = load_icp_config()
    ranked = score_all(enriched, cfg)

    # Guardar snapshot intermedio
    intermediate = DATA_DIR / "intermediate" / "03_scored.csv"
    intermediate.parent.mkdir(exist_ok=True)
    ranked.to_csv(intermediate, index=False)
    print(f"[score] snapshot guardado: {intermediate}")

    cols = ["company_name", "vertical_hint", "employee_band", "total_score", "flags"]
    print("\n[score] TOP 15:")
    print(ranked[cols].head(15).to_string(index=False))
    print("\n[score] BOTTOM 10:")
    print(ranked[cols].tail(10).to_string(index=False))
    print(f"\n[score] Distribucion de scores:")
    print(ranked["total_score"].describe())