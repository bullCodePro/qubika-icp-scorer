"""
enrich.py
---------
Enriquece cada cuenta del seed con señales publicas usando estrategia hibrida.

ESTRATEGIA
==========
1. requests normal -> 85% de los sitios responden bien (gratis)
2. ScrapingBee sin premium proxy -> fallback para JS rendering (1 credito)
3. ScrapingBee con premium proxy -> ultimo recurso para Cloudflare (25 creditos)
4. Greenhouse / Lever APIs -> hiring signals (gratis, sin scraping)
5. Manual overrides post-scraping -> headcount + falsos negativos verificables

CREDITOS DE SCRAPINGBEE
=======================
Plan free = 1000 creditos/mes. Estrategia conservadora:
- Premium proxy solo se usa en lista blanca conocida (Cloudflare-heavy)
- Reducimos paginas por dominio a 2 (/ y /about)
- Si requests anda, no llamamos a ScrapingBee
"""

from __future__ import annotations
import argparse
import os
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

import pandas as pd
import requests
from bs4 import BeautifulSoup

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CACHE_PATH = DATA_DIR / "enriched_cache.csv"

SCRAPINGBEE_API_KEY = os.environ.get("SCRAPINGBEE_API_KEY")
SCRAPINGBEE_URL = "https://app.scrapingbee.com/api/v1/"

# Lista blanca de dominios que sabemos tienen Cloudflare/anti-bot
# Solo para estos dominios disparamos premium_proxy (25 creditos)
PREMIUM_REQUIRED = {
    "chime.com",
    "robinhood.com",
    "stripe.com",
    "walmart.com",
    "jpmorgan.com",
    "globant.com",
    "epam.com",
}

# Solo 2 paths por dominio para minimizar consumo de creditos
HOMEPAGE_PATHS = ["", "about"]

# ============================================================================
# Keywords
# ============================================================================

DATA_AI_KEYWORDS = [
    "machine learning", "artificial intelligence", "generative ai", "gen ai",
    "llm", "large language model", "neural network", "deep learning",
    "data engineer", "data scientist", "ml engineer", "mlops", "ai engineer",
    "data platform", "lakehouse", "data lake", "analytics engineer",
    "ai-powered", "ai powered", "ai-driven", "ai driven", "ai-first",
    "ai/ml", "ml/ai", "ai-native", "powered by ai",
]

DATABRICKS_KEYWORDS = ["databricks", "delta lake", "unity catalog", "mlflow"]
SNOWFLAKE_KEYWORDS = ["snowflake"]

CLOUD_KEYWORDS = {
    "aws": ["aws", "amazon web services", "ec2", "redshift"],
    "gcp": ["google cloud", "bigquery"],
    "azure": ["azure", "synapse"],
}

HIRING_KEYWORDS = [
    "data engineer", "ml engineer", "machine learning engineer",
    "data scientist", "ai engineer", "analytics engineer",
    "staff data", "senior data", "principal data",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}


# ============================================================================
# Schema de la cuenta enriquecida
# ============================================================================

@dataclass
class EnrichedAccount:
    company_name: str
    domain: str
    vertical_hint: str
    country: str
    homepage_ok: bool = False
    pages_scraped: int = 0
    fetch_method: str = ""
    has_careers_page: bool = False
    hiring_data_ml: bool = False
    homepage_mentions_ai: bool = False
    mentions_databricks: bool = False
    mentions_snowflake: bool = False
    cloud_mentioned: str = ""
    employee_estimate: Optional[int] = None
    employee_band: str = ""
    founded_year: Optional[int] = None
    funding_stage: str = ""
    short_description: str = ""
    notes: str = ""


# ============================================================================
# Fetch hibrido
# ============================================================================

def _fetch_requests(url: str, timeout: int = 5) -> Optional[str]:
    """Intento 1: requests normal (gratis)."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        if r.status_code == 200 and len(r.text) > 1500:
            text_lower = r.text.lower()[:2000]
            # Detectamos Cloudflare challenge para no devolver basura
            if "just a moment" in text_lower or "checking your browser" in text_lower:
                return None
            return r.text
    except Exception:
        pass
    return None


def _fetch_scrapingbee(url: str, premium: bool = False, timeout: int = 60) -> Optional[str]:
    """Intento 2/3: ScrapingBee con o sin premium proxy."""
    if not SCRAPINGBEE_API_KEY:
        return None
    params = {
        "api_key": SCRAPINGBEE_API_KEY,
        "url": url,
        "render_js": "true",
    }
    if premium:
        params["premium_proxy"] = "true"
        params["country_code"] = "us"
    try:
        r = requests.get(SCRAPINGBEE_URL, params=params, timeout=timeout)
        if r.status_code == 200 and len(r.text) > 1500:
            return r.text
    except Exception:
        pass
    return None


def _smart_fetch(url: str, domain: str) -> tuple[Optional[str], str]:
    """
    Fetch hibrido: prueba requests, despues ScrapingBee.
    Estrategia conservadora con creditos: premium solo para dominios conocidos.
    """
    # Intento 1: requests normal
    html = _fetch_requests(url)
    if html:
        return html, "requests"

    # Si el dominio requiere premium, vamos directo
    if domain in PREMIUM_REQUIRED:
        html = _fetch_scrapingbee(url, premium=True)
        if html:
            return html, "scrapingbee_premium"
        return None, "failed"

    # Si no, probamos scrapingbee basico
    html = _fetch_scrapingbee(url, premium=False)
    if html and "just a moment" not in html.lower()[:2000]:
        return html, "scrapingbee"

    return None, "failed"


# ============================================================================
# Helpers
# ============================================================================

def _extract_text(html: str) -> str:
    """Extrae texto plano del HTML."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return soup.get_text(" ", strip=True).lower()


def _detect_keywords(text: str, keywords: list[str]) -> bool:
    """True si el texto contiene cualquiera de los keywords."""
    return any(k in text for k in keywords)


def _band_from_employees(n: Optional[int]) -> str:
    """Convierte numero de empleados al band del ICP."""
    if n is None or pd.isna(n):
        return "unknown"
    n = int(n)
    if n < 300: return "<300"
    if n < 500: return "300-500"
    if n < 1000: return "500-1000"
    if n < 3000: return "1000-3000"
    if n < 5000: return "3000-5000"
    if n < 10000: return "5000-10000"
    return "10000+"


# ============================================================================
# Greenhouse / Lever APIs (hiring signals)
# ============================================================================

def _try_greenhouse(company_name: str, domain: str) -> Optional[list]:
    """Intenta varios slugs comunes en Greenhouse."""
    slugs = [
        company_name.lower().replace(" ", "").replace(".", ""),
        company_name.lower().replace(" ", "-"),
        domain.split(".")[0],
    ]
    for slug in set(slugs):
        try:
            r = requests.get(
                f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
                timeout=8,
            )
            if r.status_code == 200:
                data = r.json()
                if "jobs" in data:
                    return data["jobs"]
        except Exception:
            continue
    return None


def _try_lever(company_name: str, domain: str) -> Optional[list]:
    """Intenta varios slugs comunes en Lever."""
    slugs = [
        company_name.lower().replace(" ", ""),
        company_name.lower().replace(" ", "-"),
        domain.split(".")[0],
    ]
    for slug in set(slugs):
        try:
            r = requests.get(
                f"https://api.lever.co/v0/postings/{slug}",
                timeout=8,
            )
            if r.status_code == 200:
                return r.json()
        except Exception:
            continue
    return None


def _check_hiring(company_name: str, domain: str) -> bool:
    """Chequea Greenhouse + Lever para detectar hiring de data/ML."""
    jobs = _try_greenhouse(company_name, domain)
    if not jobs:
        jobs = _try_lever(company_name, domain)
    if not jobs:
        return False
    for job in jobs:
        title = job.get("title", "").lower() if isinstance(job, dict) else ""
        if any(k in title for k in HIRING_KEYWORDS):
            return True
    return False


# ============================================================================
# Enrichment de una cuenta
# ============================================================================

def enrich_one(row: pd.Series) -> EnrichedAccount:
    """Enriquece una cuenta consultando homepage + Greenhouse/Lever."""
    acc = EnrichedAccount(
        company_name=row["company_name"],
        domain=row["domain"],
        vertical_hint=row["vertical_hint"],
        country=row["country"],
    )

    # 1) Homepage + paginas asociadas con fetch hibrido
    combined_text = []
    methods_used = []
    pages_ok = 0
    for path in HOMEPAGE_PATHS:
        url = f"https://{acc.domain}/{path}".rstrip("/")
        html, method = _smart_fetch(url, acc.domain)
        if html:
            combined_text.append(_extract_text(html))
            methods_used.append(method)
            pages_ok += 1
            time.sleep(0.3)

    acc.pages_scraped = pages_ok
    if pages_ok > 0:
        acc.homepage_ok = True
        acc.fetch_method = "|".join(set(methods_used))
        text = " ".join(combined_text)
        acc.homepage_mentions_ai = _detect_keywords(text, DATA_AI_KEYWORDS)
        acc.mentions_databricks = _detect_keywords(text, DATABRICKS_KEYWORDS)
        acc.mentions_snowflake = _detect_keywords(text, SNOWFLAKE_KEYWORDS)
        clouds = [c for c, kws in CLOUD_KEYWORDS.items() if _detect_keywords(text, kws)]
        acc.cloud_mentioned = "|".join(clouds)

    # 2) Hiring via Greenhouse / Lever APIs
    acc.hiring_data_ml = _check_hiring(acc.company_name, acc.domain)
    acc.has_careers_page = acc.hiring_data_ml

    # 3) Headcount se completa via manual override post-scraping
    # (ver script de manual overrides; usamos LinkedIn / Crunchbase verificable)
    acc.employee_band = _band_from_employees(acc.employee_estimate)

    return acc


# ============================================================================
# Enrichment masivo
# ============================================================================

def enrich_all(seed: pd.DataFrame, refresh: bool = False) -> pd.DataFrame:
    """Enriquece todas las cuentas. Usa cache si existe y no se pide refresh."""
    if not refresh and CACHE_PATH.exists():
        print(f"[enrich] usando cache: {CACHE_PATH}")
        return pd.read_csv(CACHE_PATH)

    if not SCRAPINGBEE_API_KEY:
        print("[enrich] WARNING: SCRAPINGBEE_API_KEY no esta seteada")

    print(f"[enrich] enriqueciendo {len(seed)} cuentas (refresh={refresh})...")
    rows = []
    for i, r in seed.iterrows():
        acc = enrich_one(r)
        flags = []
        if acc.homepage_ok:
            flags.append(f"home:{acc.pages_scraped}p[{acc.fetch_method}]")
        if acc.homepage_mentions_ai: flags.append("AI")
        if acc.mentions_databricks: flags.append("DBX")
        if acc.mentions_snowflake: flags.append("SNW")
        if acc.hiring_data_ml: flags.append("HIRE")
        flag_str = " ".join(flags) if flags else "no signals"
        print(f"  [{i+1:2d}/{len(seed)}] {acc.company_name:25s} -> {flag_str}")
        rows.append(asdict(acc))

    out = pd.DataFrame(rows)
    out.to_csv(CACHE_PATH, index=False)

    # Snapshot intermedio para auditabilidad
    intermediate = DATA_DIR / "intermediate" / "02_enriched.csv"
    intermediate.parent.mkdir(exist_ok=True)
    out.to_csv(intermediate, index=False)

    print(f"\n[enrich] cache guardado: {CACHE_PATH}")
    print(f"[enrich] snapshot guardado: {intermediate}")
    print(f"[enrich] homepage_ok: {out['homepage_ok'].sum()}/{len(out)}")
    print(f"[enrich] mentions_ai: {out['homepage_mentions_ai'].sum()}/{len(out)}")
    print(f"[enrich] mentions_databricks: {out['mentions_databricks'].sum()}/{len(out)}")
    print(f"[enrich] hiring_data_ml: {out['hiring_data_ml'].sum()}/{len(out)}")
    return out


# ============================================================================
# Entry point
# ============================================================================

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--refresh", action="store_true",
                   help="Forzar HTTP, ignorar cache")
    p.add_argument("--limit", type=int, default=None,
                   help="Solo procesar N cuentas (test)")
    args = p.parse_args()

    seed = pd.read_csv(DATA_DIR / "seed_companies.csv")
    if args.limit:
        seed = seed.head(args.limit)
        print(f"[enrich] modo test: solo {len(seed)} cuentas")

    enrich_all(seed, refresh=args.refresh)