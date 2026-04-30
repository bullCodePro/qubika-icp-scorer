"""
run_pipeline.py
---------------
Orchestrator end-to-end del Qubika ICP Scorer.

USAGE
=====
    python run_pipeline.py              # usa cache de enrichment
    python run_pipeline.py --refresh    # rehace el enrichment con HTTP

OUTPUT
======
data/output_ranked.csv -- el deliverable principal del ejercicio.

PIPELINE
========
1. Seed -> carga las 51 cuentas del CSV inicial
2. Enrich -> scraping hibrido + Greenhouse/Lever
3. Score -> aplica el ICP del config y devuelve ranking
4. Personalize -> genera anchor + hook + angle por cuenta
5. Output -> guarda el CSV final con columnas listas para SDR
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import pandas as pd
from src.enrich import enrich_all
from src.score import score_all, load_icp_config
from src.personalize import personalize_all, load_assets

DATA = ROOT / "data"
INTERMEDIATE = DATA / "intermediate"


def run(refresh: bool = False) -> Path:
    print("=" * 70)
    print("QUBIKA ICP SCORER -- PIPELINE END-TO-END")
    print("=" * 70)

    # ========================================================================
    # 1. Seed
    # ========================================================================
    print("\n[1/4] Cargando seed list...")
    seed = pd.read_csv(DATA / "seed_companies.csv")
    print(f"      {len(seed)} cuentas cargadas")
    print(f"      distribucion por vertical:")
    for v, n in seed["vertical_hint"].value_counts().items():
        print(f"        {v:20s} {n}")

    # ========================================================================
    # 2. Enrich
    # ========================================================================
    print(f"\n[2/4] Enriquecimiento (refresh={refresh})...")
    enriched = enrich_all(seed, refresh=refresh)
    print(f"      homepage_ok: {enriched['homepage_ok'].sum()}/{len(enriched)}")
    print(f"      mentions_ai: {enriched['homepage_mentions_ai'].sum()}/{len(enriched)}")
    print(f"      mentions_databricks: {enriched['mentions_databricks'].sum()}/{len(enriched)}")
    print(f"      hiring_data_ml: {enriched['hiring_data_ml'].sum()}/{len(enriched)}")

    # ========================================================================
    # 3. Score
    # ========================================================================
    print("\n[3/4] Aplicando scoring contra ICP...")
    cfg = load_icp_config()
    scored = score_all(enriched, cfg)
    INTERMEDIATE.mkdir(exist_ok=True)
    scored.to_csv(INTERMEDIATE / "03_scored.csv", index=False)
    print(f"      score medio: {scored['total_score'].mean():.1f}")
    print(f"      score max: {scored['total_score'].max()}")
    print(f"      score min: {scored['total_score'].min()}")

    # ========================================================================
    # 4. Personalize
    # ========================================================================
    print("\n[4/4] Generando hooks + anchors...")
    assets = load_assets()
    final = personalize_all(scored, assets)
    final.to_csv(INTERMEDIATE / "04_personalized.csv", index=False)

    # ========================================================================
    # Output final
    # ========================================================================
    final.insert(0, "rank", range(1, len(final) + 1))

    cols_for_sdr = [
        "rank", "company_name", "domain", "total_score",
        "vertical_hint", "employee_band", "flags",
        "qubika_anchor", "qubika_anchor_metric",
        "personalization_hook", "suggested_angle",
        "score_vertical_fit", "score_size_fit", "score_ai_data_momentum",
        "score_stack_signal", "score_geo_fit", "score_case_analog",
        "hiring_data_ml", "homepage_mentions_ai", "mentions_databricks",
        "mentions_snowflake", "cloud_mentioned",
        "employee_estimate", "founded_year", "country", "fetch_method",
    ]
    # Solo las columnas que existen
    cols_for_sdr = [c for c in cols_for_sdr if c in final.columns]
    final = final[cols_for_sdr]

    out_path = DATA / "output_ranked.csv"
    final.to_csv(out_path, index=False)

    print("\n" + "=" * 70)
    print(f"PIPELINE COMPLETO. Output: {out_path}")
    print("=" * 70)

    print("\nTOP 15 cuentas:")
    preview_cols = ["rank", "company_name", "vertical_hint", "total_score", "qubika_anchor"]
    print(final.head(15)[preview_cols].to_string(index=False))

    print("\nBOTTOM 5 (anti-fits validados):")
    print(final.tail(5)[["rank", "company_name", "vertical_hint", "total_score", "flags"]].to_string(index=False))

    return out_path


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--refresh", action="store_true",
                   help="Forzar re-enrichment con HTTP (consume creditos de ScrapingBee)")
    args = p.parse_args()
    run(refresh=args.refresh)