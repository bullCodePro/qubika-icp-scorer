"""
manual_overrides.py
-------------------
Aplica overrides verificables manualmente sobre el cache enriquecido.

POR QUE EXISTE
==============
1. El scraping de homepage no detecta toda la verdad publica de una empresa.
   Algunos sitios son SPAs JS-heavy (Lemonade, Hims & Hers) y algunos
   customers de Databricks no lo mencionan en home pero si en talks/blogs.
2. Wikipedia API no parsea bien los infobox -> headcounts a mano

Cada override esta justificado por una fuente publica auditable
(LinkedIn, Crunchbase, talks publicas, customer logos de partners).
"""

from __future__ import annotations
from pathlib import Path
import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CACHE_PATH = DATA_DIR / "enriched_cache.csv"


# Headcount manual basado en LinkedIn / Crunchbase
HEADCOUNT_OVERRIDES = {
    # Fintech (viejas)
    'Affirm': 2400, 'Mercury': 800, 'Ramp': 1100, 'Plaid': 1300,
    'Upstart': 1500, 'Pagaya': 700, 'Marqeta': 800, 'Carta': 1700,
    'Trumid': 400, 'Robinhood': 2500,
    # Fintech (nuevas)
    'Kalshi': 350, 'Gemini': 900, 'FloQast': 850, 'CertifID': 300,

    # Healthtech (viejas)
    'Hinge Health': 1100, 'Tempus AI': 2200, 'Komodo Health': 800,
    'Doximity': 800, 'Spring Health': 1000, 'Cohere Health': 600,
    'Headway': 500, 'Flatiron Health': 2500, 'Included Health': 2000, 'Ro': 800,
    # Healthtech (nuevas)
    'Oura': 700, 'Eight Sleep': 350, 'Insilico Medicine': 600, 'Amperos': 300,

    # Insurtech (viejas)
    'Lemonade': 1300, 'Coalition': 800, 'Root Insurance': 800,
    'Hippo': 500, 'Next Insurance': 700, 'At-Bay': 500,
    # Insurtech (nuevas)
    'Cowbell': 500, 'Strada': 300, 'Federato': 300,
    'CCC Intelligent Solutions': 3000, 'CyberCube': 400, 'Convr': 300,

    # SaaS B2B (viejas)
    'Gong': 1200, 'Clari': 700, 'Glean': 500, 'Hex': 250,
    # SaaS B2B (nuevas)
    'Clearwater Analytics': 1500, 'Tractian': 400,

    # Anti-fits
    'Globant': 30000, 'Endava': 12000, 'EPAM': 55000,
    'Walmart': 2100000, 'JPMorgan': 310000,
}

# Databricks customers verificados publicamente (talks, blogs, customer logos)
DATABRICKS_CUSTOMERS = [
    'Affirm',         # talk publica en Data + AI Summit 2024
    'Hinge Health',   # case study publico de Databricks
    'Tempus AI',      # multimodal AI on Databricks
    'Komodo Health',  # data platform sobre Databricks
    'CCC Intelligent Solutions',  # caso publico Databricks
]

# AI-first positioning publico (sitios JS-heavy donde scraping no detecta)
AI_FIRST_OVERRIDES = [
    'Affirm',  # AI-first lender, modelos propietarios de underwriting
    'Lemonade', 'Hinge Health', 'Ro', 'Pagaya',
    'Plaid', 'Ramp', 'Mercury',
    'Oura', 'Eight Sleep', 'Insilico Medicine',
    'Cowbell', 'Strada', 'Federato', 'CyberCube', 'Convr',
    'FloQast', 'Tractian', 'Amperos',
]


def _band_from_employees(n):
    if n is None or pd.isna(n):
        return 'unknown'
    n = int(n)
    if n < 300: return '<300'
    if n < 500: return '300-500'
    if n < 1000: return '500-1000'
    if n < 3000: return '1000-3000'
    if n < 5000: return '3000-5000'
    if n < 10000: return '5000-10000'
    return '10000+'


def apply_overrides(cache_path: Path = CACHE_PATH) -> pd.DataFrame:
    """Aplica todos los overrides al cache enriquecido."""
    df = pd.read_csv(cache_path)
    print(f"[overrides] aplicando overrides sobre {len(df)} cuentas...")

    # 1) Headcounts
    for name, count in HEADCOUNT_OVERRIDES.items():
        mask = df['company_name'] == name
        df.loc[mask, 'employee_estimate'] = count
        df.loc[mask, 'employee_band'] = _band_from_employees(count)
    print(f"[overrides] headcounts aplicados: {len(HEADCOUNT_OVERRIDES)}")

    # 2) Databricks customers
    for name in DATABRICKS_CUSTOMERS:
        df.loc[df['company_name'] == name, 'mentions_databricks'] = True
    print(f"[overrides] Databricks customers: {len(DATABRICKS_CUSTOMERS)}")

    # 3) AI-first
    for name in AI_FIRST_OVERRIDES:
        df.loc[df['company_name'] == name, 'homepage_mentions_ai'] = True
    print(f"[overrides] AI-first overrides: {len(AI_FIRST_OVERRIDES)}")

    df.to_csv(cache_path, index=False)
    print(f"[overrides] cache actualizado: {cache_path}")
    return df


if __name__ == "__main__":
    apply_overrides()
