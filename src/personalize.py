"""
personalize.py
--------------
Genera una linea de personalizacion para outbound, anclada en una señal
concreta de la cuenta y en un asset real de Qubika.

LOGICA
======
Para cada cuenta:
  1. Elegimos el ANCHOR de Qubika que mejor matchea (Databricks > case por vertical)
  2. Construimos el HOOK basado en la señal mas fuerte detectada
  3. Generamos el ANGLE de venta para el body del email

NO USAMOS LLM
=============
Los hooks son templates parametrizados con las señales recolectadas.
Esto evita alucinaciones (LLM inventando datos) y hace el output reproducible
y auditable. En produccion se podria pasar a LLM con grounding estricto.
"""

from __future__ import annotations
from pathlib import Path
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
CONFIG_DIR = ROOT / "config"


def load_assets() -> dict:
    """Carga el catalogo de assets de Qubika."""
    with open(CONFIG_DIR / "qubika_assets.yaml") as f:
        return yaml.safe_load(f)


# ============================================================================
# Anchor selection
# ============================================================================

def pick_anchor(row: pd.Series, assets: dict) -> dict:
    """
    Elige el activo de Qubika que mejor matchea con la cuenta.

    Prioridad:
      1. Si menciona Databricks -> Databricks Gold Partner (anchor mas fuerte)
      2. Si menciona Snowflake -> Snowflake Partner
      3. Por vertical -> case study mas relevante
      4. Fallback -> Agentic Factory
    """
    vertical = row.get("vertical_hint", "")
    has_databricks = bool(row.get("mentions_databricks", False))
    has_snowflake = bool(row.get("mentions_snowflake", False))

    # Regla 1: Databricks customer -> partnership
    if has_databricks:
        return {
            "label": assets["partners"]["databricks_gold"]["label"],
            "metric": assets["partners"]["databricks_gold"]["metric"],
        }

    # Regla 2: Snowflake customer -> partnership
    if has_snowflake:
        return {
            "label": assets["partners"]["snowflake_partner"]["label"],
            "metric": assets["partners"]["snowflake_partner"]["metric"],
        }

    # Regla 3: caso por vertical
    desc = str(row.get("short_description", "")).lower()
    notes = str(row.get("notes", "")).lower()
    full_text = desc + " " + notes

    if vertical == "fintech":
        # lender vs neobank/consumer
        if any(k in full_text for k in ["lend", "credit", "underwrit", "bnpl", "loan"]):
            case = assets["cases"]["avant"]
        else:
            case = assets["cases"]["onepay"]
        return {"label": case["label"], "metric": case["metric"]}

    if vertical == "healthtech":
        if any(k in full_text for k in ["device", "wearable", "sensor", "monitor"]):
            case = assets["cases"]["cardiex_celbrea"]
        else:
            case = assets["cases"]["tabula_rasa"]
        return {"label": case["label"], "metric": case["metric"]}

    if vertical == "insurtech":
        # avant funciona para underwriting/risk
        case = assets["cases"]["avant"]
        return {"label": case["label"], "metric": case["metric"]}

    if vertical == "saas_b2b":
        case = assets["cases"]["databook"]
        return {"label": case["label"], "metric": case["metric"]}

    # Fallback
    acc = assets["accelerators"]["agentic_factory"]
    return {"label": acc["label"], "metric": acc["metric"]}


# ============================================================================
# Hook construction
# ============================================================================

def build_hook(row: pd.Series, assets: dict) -> str:
    """
    Construye el opener anclado en la señal mas fuerte de la cuenta.
    Sigue la prioridad definida en hook_templates de qubika_assets.yaml.
    """
    company = row.get("company_name", "")
    vertical = row.get("vertical_hint", "")
    has_dbx = bool(row.get("mentions_databricks", False))
    has_snw = bool(row.get("mentions_snowflake", False))
    has_ai = bool(row.get("homepage_mentions_ai", False))
    is_hiring = bool(row.get("hiring_data_ml", False))

    templates = assets["hook_templates"]

    # Prioridad 1: Databricks (mas fuerte)
    if has_dbx:
        return templates["databricks_signal"]["template"].format(company=company)

    # Prioridad 2: hiring + AI
    if is_hiring and has_ai:
        return templates["hiring_plus_ai"]["template"].format(company=company)

    # Prioridad 3: AI only
    if has_ai:
        return templates["ai_only"]["template"].format(company=company)

    # Prioridad 4: hiring only
    if is_hiring:
        return templates["hiring_only"]["template"].format(company=company)

    # Prioridad 5: Snowflake
    if has_snw:
        return templates["snowflake_signal"]["template"].format(company=company)

    # Prioridad 6: vertical fallback
    analog_map = {
        "fintech": "Avant",
        "healthtech": "Tabula Rasa",
        "insurtech": "Avant",
        "saas_b2b": "Databook",
    }
    analog = analog_map.get(vertical, "peers")
    return templates["vertical_only"]["template"].format(
        company=company, vertical=vertical, analog=analog
    )


# ============================================================================
# Angle suggestion
# ============================================================================

def build_angle(row: pd.Series, anchor: dict) -> str:
    """Angulo de venta principal para el body del email."""
    vertical = row.get("vertical_hint", "")
    has_dbx = bool(row.get("mentions_databricks", False))

    if has_dbx:
        return (f"Position Qubika as the implementation partner for their Databricks "
                f"investment. Lead with: {anchor['metric']}.")
    if vertical == "fintech":
        return (f"Lead with regulated fintech experience and {anchor['label']} "
                f"({anchor['metric']}). Hook on faster model iteration without "
                f"compromising compliance.")
    if vertical == "healthtech":
        return (f"Lead with HIPAA-aware delivery and {anchor['label']} "
                f"({anchor['metric']}). Hook on AI in regulated clinical workflows.")
    if vertical == "insurtech":
        return (f"Lead with risk/underwriting ML pedigree from financial services. "
                f"Reference {anchor['label']} ({anchor['metric']}).")
    if vertical == "saas_b2b":
        return (f"Position around modernizing data infrastructure and AI features. "
                f"Reference {anchor['label']} ({anchor['metric']}).")
    return f"Generic AI/Data positioning anchored on {anchor['label']}."


# ============================================================================
# Personalize all
# ============================================================================

def personalize_all(df: pd.DataFrame, assets: dict = None) -> pd.DataFrame:
    """Aplica personalizacion a todas las cuentas."""
    if assets is None:
        assets = load_assets()
    df = df.copy()
    anchors = df.apply(lambda r: pick_anchor(r, assets), axis=1)
    df["qubika_anchor"] = anchors.apply(lambda a: a["label"])
    df["qubika_anchor_metric"] = anchors.apply(lambda a: a["metric"])
    df["personalization_hook"] = df.apply(lambda r: build_hook(r, assets), axis=1)
    df["suggested_angle"] = df.apply(
        lambda r: build_angle(r, pick_anchor(r, assets)), axis=1
    )
    return df


if __name__ == "__main__":
    df = pd.read_csv(DATA_DIR / "enriched_cache.csv")
    assets = load_assets()
    out = personalize_all(df, assets)

    # Guardar snapshot intermedio
    intermediate = DATA_DIR / "intermediate" / "04_personalized.csv"
    intermediate.parent.mkdir(exist_ok=True)
    out.to_csv(intermediate, index=False)
    print(f"[personalize] snapshot guardado: {intermediate}")

    print("\n[personalize] Sample (top 10 by company name):")
    sample = out.head(10)[["company_name", "qubika_anchor", "personalization_hook"]]
    for _, r in sample.iterrows():
        print(f"\n  {r['company_name']}")
        print(f"    anchor: {r['qubika_anchor']}")
        print(f"    hook: {r['personalization_hook']}")