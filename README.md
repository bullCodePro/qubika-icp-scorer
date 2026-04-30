# Qubika ICP Scorer

Prototipo funcional que prioriza cuentas de outbound para el equipo comercial de Qubika.

Construido como ejercicio técnico para el rol de **GTM Engineer @ Qubika**.

## Qué hace

Toma una lista de 51 empresas candidatas, las enriquece con señales públicas, las puntúa contra un ICP explícito y emite un CSV ranqueado con líneas de personalización listas para outbound.

## Quick start

```bash
# 1. Crear entorno virtual e instalar dependencias
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 2. Setear API key de ScrapingBee (free tier, 1000 créditos/mes)
export SCRAPINGBEE_API_KEY="tu_api_key"

# 3. Correr el pipeline
python run_pipeline.py
```

Output principal: `data/output_ranked.csv`

Por default usa el cache de enrichment (`data/enriched_cache.csv`). Para regenerar desde HTTP:

```bash
python run_pipeline.py --refresh
```


## Pipeline

seed_companies.csv  →  enrich  →  score  →  personalize  →  output_ranked.csv
(51)          (señales)   (ICP)      (outbound)        (ordenado)

Cada etapa deja un snapshot en `data/intermediate/` para auditabilidad.

## Cómo leer el output

El archivo `data/output_ranked.csv` está ordenado por score descendente:

| Columna | Qué contiene |
|---------|-------------|
| `rank` | Posición en el ranking |
| `total_score` | Score 0-100 contra el ICP |
| `personalization_hook` | Opener listo para email |
| `qubika_anchor` | Case, partner o accelerator a citar |
| `suggested_angle` | Cómo armar el cuerpo |
| `flags` | Banderas anti-fit (ej: COMPETITOR) |

## Decisiones de diseño

**Stack**: Python 3.10+, pandas, requests, BeautifulSoup, ScrapingBee free tier.

**Por qué config en YAML**: pesos del ICP separados del código. Un AE puede tunear sin tocar Python.

**Por qué scraping híbrido**:
1. `requests` normal (~85% de los sitios)
2. ScrapingBee básico (1 crédito) para JS rendering
3. ScrapingBee con premium proxy (25 créditos) solo para Cloudflare

**Por qué no LLM en personalización**: templates parametrizados evitan alucinaciones y mantienen el output reproducible.

## Limitaciones conocidas

- **Scraping de SPAs**: webs JS-heavy (Lemonade, Hims & Hers) devuelven HTML inicial sin contenido. Mitigación parcial con ScrapingBee.
- **Headcount**: completado manualmente desde LinkedIn/Crunchbase, documentado en `src/manual_overrides.py`.
- **Manual overrides**: ~10 cuentas con señales completadas a mano por falsos negativos del scraping (ej: Affirm como Databricks customer, verificado por talk pública en Data + AI Summit). Cada override está justificado por una fuente pública en el código.

## Cómo usé IA en este proyecto

Usé Claude como copiloto durante todo el proceso, pero las decisiones clave fueron mías:

- **Lista de 51 empresas**: la curé combinando búsquedas en Crunchbase + mi conocimiento del mercado fintech/healthtech US. Descarté empresas con criterios consistentes (HQ fuera de US, anti-fits comerciales, tamaño fuera de rango).
- **Código**: Claude aceleró el scaffolding. La arquitectura (config separada del código, pipeline modular, snapshots intermedios) la decidí yo.
- **Decisiones contra Claude**: rechacé usar LLM en runtime para personalización (no reproducible). También rechacé pre-llenar el cache a mano cuando el scraping fallaba; preferí invertir tiempo en una solución híbrida real con ScrapingBee.
