---
title: Competitive Intelligence — Delivery CDMX
emoji: "\U0001F6F5"
colorFrom: red
colorTo: purple
sdk: streamlit
sdk_version: 1.45.1
app_file: app.py
pinned: false
---

# Competitive Intelligence System for Rappi

Sistema automatizado de inteligencia competitiva que recolecta datos de las principales plataformas de delivery en Mexico (Rappi, Uber Eats, DiDi Food) y genera insights accionables para los equipos de Pricing, Operations y Strategy.

---

## Tabla de Contenidos

- [Descripcion del Problema](#descripcion-del-problema)
- [Arquitectura](#arquitectura)
- [Stack Tecnologico](#stack-tecnologico)
- [Estructura del Proyecto](#estructura-del-proyecto)
- [Instalacion](#instalacion)
- [Uso](#uso)
  - [Ejecutar el Scraper](#ejecutar-el-scraper)
  - [Dashboard Interactivo](#dashboard-interactivo)
  - [Generar Informe HTML](#generar-informe-html)
  - [Datos de Demo](#datos-de-demo)
- [Metricas Recolectadas](#metricas-recolectadas)
- [Cobertura Geografica](#cobertura-geografica)
- [Productos Monitoreados](#productos-monitoreados)
- [Insights Generados](#insights-generados)
- [Visualizaciones](#visualizaciones)
- [Screenshots como Evidencia](#screenshots-como-evidencia)
- [Tests](#tests)
- [CI/CD con GitHub Actions](#cicd-con-github-actions)
- [Decisiones Tecnicas](#decisiones-tecnicas)
- [Estrategias Anti-Deteccion](#estrategias-anti-deteccion)
- [Limitaciones Conocidas](#limitaciones-conocidas)
- [Consideraciones Eticas](#consideraciones-eticas)

---

## Descripcion del Problema

Rappi no tiene visibilidad sistematica de como se compara con la competencia en:

- **Precios de productos** — diferencias de markup entre plataformas
- **Tiempos de entrega** — velocidad operativa comparativa
- **Delivery fees y service fees** — estructura de costos al consumidor
- **Promociones y descuentos** — agresividad comercial de cada plataforma
- **Cobertura geografica** — disponibilidad por zona y nivel socioeconomico

Este sistema resuelve esas brechas recolectando datos automaticamente de 3 plataformas en 25 ubicaciones diversas de la Ciudad de Mexico, generando un dashboard interactivo con 7 visualizaciones y 5-7 insights accionables.

---

## Arquitectura

```
┌────────────────────────────────────────────────────────┐
│                    CLI / Streamlit UI                   │
│              python run_scraper.py                      │
│              streamlit run app.py                       │
└──────────────────────┬─────────────────────────────────┘
                       │
          ┌────────────▼────────────┐
          │     Orchestrator        │
          │   (run_scraper.py)      │
          │                         │
          │  Load config ───────────┼──── config/addresses.json
          │  Filter addresses       │     config/products.json
          │  Instantiate scrapers   │     config/settings.py
          └──────┬──────┬──────┬───┘
                 │      │      │
     ┌───────────▼┐  ┌──▼────┐  ┌▼──────────┐
     │   Rappi     │  │ Uber  │  │ DiDi Food │
     │  Scraper    │  │ Eats  │  │  Scraper  │
     │ Playwright  │  │ httpx │  │  httpx +  │
     │ + cookies   │  │+JSON-LD│  │ Playwright│
     └──────┬──────┘  └──┬────┘  └─────┬─────┘
            │             │             │
            │      BaseScraper          │
         ┌──┴─────────────────────┬─────┘
         │                        │
   ┌─────▼──────────────┐  ┌─────▼──────────┐
   │ Playwright + Stealth│  │ httpx (async)  │
   │ Anti-detection      │  │ Sitemap XML    │
   │ Retry logic         │  │ JSON-LD / SEO  │
   │ Screenshots         │  │ Category pages │
   └─────────┬───────────┘  └──────┬─────────┘
             │                     │
             └──────────┬──────────┘
              ┌─────────▼─────────┐
              │   Data Layer      │
              │  data/raw/ (JSON) │
              │  data/processed/  │
              │  data/screenshots/│
              └─────────┬─────────┘
                        │
              ┌─────────▼─────────┐
              │  Analysis Engine  │
              │  comparator.py    │
              │  insights.py      │
              │  visualizations.py│
              │  report_generator │
              └─────────┬─────────┘
                        │
              ┌─────────▼─────────┐
              │   Presentacion    │
              │  Streamlit (6 tabs)│
              │  HTML Report      │
              │  CSV/JSON Export  │
              └───────────────────┘
```

Para diagramas detallados en Mermaid, ver [`docs/MERMAID.md`](docs/MERMAID.md).

---

## Stack Tecnologico

| Componente | Tecnologia | Justificacion |
|---|---|---|
| **Lenguaje** | Python 3.10+ | Ecosistema unificado scraping + analisis |
| **Scraping** | Playwright (async) + httpx | Playwright para SPAs, httpx para extraccion HTTP directa (sitemaps, JSON-LD) |
| **Anti-deteccion** | playwright-stealth + fake-useragent + httpx stealth | Gratis, multi-estrategia: browser stealth + HTTP directo para evadir PerimeterX |
| **Datos** | pandas + JSON/CSV | Manipulacion rapida, cero overhead de serializacion |
| **Visualizacion** | Plotly | Charts interactivos, responsive, embebibles en HTML |
| **Dashboard** | Streamlit | Setup en minutos, integracion nativa con pandas/plotly |
| **CI/CD** | GitHub Actions | Reproducible, integrado en el repo, logging automatico |
| **Tests** | pytest | Framework estandar, async support |

**Costo total: $0** — Todo open-source, sin servicios pagos.

---

## Estructura del Proyecto

```
rappi-scrapping-ai/
├── app.py                          # Dashboard Streamlit (entry point HuggingFace Spaces)
├── run_scraper.py                  # Script CLI de ejecucion del scraper
├── requirements.txt                # Dependencias unificadas
├── README.md                       # Este archivo
├── CLAUDE.md                       # Brief del caso tecnico
│
├── .github/workflows/
│   └── scrape.yml                  # Workflow: scraping diario + tests
│
├── config/
│   ├── settings.py                 # Configuracion central (browser, delays, retries, paths)
│   ├── addresses.json              # 25 direcciones CDMX con lat/lng y justificacion
│   └── products.json               # 3 restaurantes x 2-3 productos cada uno
│
├── src/
│   ├── scrapers/
│   │   ├── base.py                 # BaseScraper (clase abstracta + ScrapingResult)
│   │   ├── rappi.py                # Scraper Rappi (Next.js + JSON-LD + DOM + cookie clearing)
│   │   ├── uber_eats.py            # Scraper Uber Eats (Sitemap XML + JSON-LD via httpx)
│   │   └── didi_food.py            # Scraper DiDi Food (SEO pages + category discovery + DOM)
│   │
│   ├── analysis/
│   │   ├── comparator.py           # Carga, limpieza y comparaciones
│   │   ├── insights.py             # Generacion de 5-7 insights accionables
│   │   ├── visualizations.py       # 7 graficos Plotly interactivos
│   │   └── report_generator.py     # Informe HTML standalone
│   │
│   └── utils/
│       ├── anti_detection.py       # User-Agent rotation, viewport randomization
│       ├── logger.py               # Logging estructurado (consola + archivo)
│       └── retry.py                # Decorador de retry con exponential backoff
│
├── scripts/
│   └── generate_sample_data.py     # Genera dataset de demo realista
│
├── data/
│   ├── raw/                        # JSON por plataforma (output del scraper)
│   ├── processed/                  # Datos consolidados + informes HTML
│   └── screenshots/                # Capturas de pantalla como evidencia
│
├── logs/                           # Logs del scraper (scraper.log)
├── docs/
│   ├── caso.pdf                    # Brief original del caso tecnico
│   └── MERMAID.md                  # Diagramas de arquitectura en Mermaid
│
└── tests/
    ├── test_scrapers.py            # Tests unitarios de scrapers (50 tests)
    └── test_analysis.py            # Tests de analisis e insights
```

---

## Instalacion

### Requisitos

- Python 3.10 o superior
- Git

### Setup

```bash
# 1. Clonar el repositorio
git clone https://github.com/your-user/rappi-scrapping-ai.git
cd rappi-scrapping-ai

# 2. Crear y activar entorno virtual
python -m venv venv
source venv/bin/activate        # Linux/Mac
# venv\Scripts\activate         # Windows

# 3. Instalar dependencias
pip install -r requirements.txt

# 4. Instalar navegador Chromium para Playwright
playwright install chromium
```

---

## Uso

### Ejecutar el Scraper

```bash
# Todas las plataformas, todas las direcciones
python run_scraper.py

# Solo Rappi, maximo 5 direcciones
python run_scraper.py --platforms rappi --max-addresses 5

# Rappi y DiDi Food, solo zona centro y norte
python run_scraper.py --platforms rappi didi_food --zones centro norte

# Modo debug (browser visible)
python run_scraper.py --platforms rappi --max-addresses 1 --headed
```

**Argumentos disponibles:**

| Argumento | Tipo | Default | Descripcion |
|---|---|---|---|
| `--platforms` | lista | `rappi uber_eats didi_food` | Plataformas a scrapear |
| `--max-addresses` | entero | todas (25) | Numero maximo de direcciones |
| `--zones` | lista | todas | Filtrar: `centro`, `norte`, `sur`, `oriente`, `poniente` |
| `--headed` | flag | `False` | Browser visible para debug |

**Output:** Los resultados se guardan automaticamente en:
- `data/raw/{platform}_{timestamp}.json` — JSON por plataforma
- `data/processed/competitive_data_{timestamp}.json` — JSON consolidado
- `data/processed/competitive_data_{timestamp}.csv` — CSV consolidado
- `data/processed/competitive_data_latest.json` — Ultimo resultado (para el dashboard)
- `data/screenshots/` — Capturas de pantalla como evidencia

### Dashboard Interactivo

```bash
streamlit run app.py
```

El dashboard se abre en `http://localhost:8501` con 6 pestanas:

| Pestana | Contenido |
|---|---|
| **Visualizaciones** | 7 graficos interactivos Plotly |
| **Insights** | Top 5-7 insights con hallazgo + impacto + recomendacion |
| **Datos** | Explorador de datos con 3 vistas + exportacion CSV/JSON |
| **Screenshots** | Galeria de capturas de pantalla con filtros |
| **Informe** | Generador de informe HTML standalone |
| **Scraper** | Ejecutar el scraper directamente desde la UI |

**Funcionalidades del sidebar:**
- Selector de dataset (multiples ejecuciones disponibles)
- Filtros por plataforma, zona y tienda
- KPIs principales en la parte superior

### Generar Informe HTML

El informe se puede generar desde el dashboard (pestana Informe) o por script:

```python
from src.analysis.report_generator import generate_report
report_path = generate_report()
# Output: data/processed/informe_competitivo_YYYY-MM-DD_HH-MM-SS.html
```

El archivo HTML es standalone — contiene los graficos Plotly embebidos y se abre en cualquier navegador sin necesidad de servidor.

### Datos de Demo

Si no se ha ejecutado el scraper, se puede generar un dataset de demo:

```bash
python scripts/generate_sample_data.py
```

Esto crea `data/processed/sample_data.json` con 90 registros realistas (3 plataformas x 10 direcciones x 3 tiendas) con variabilidad por zona y NSE.

---

## Metricas Recolectadas

El sistema recolecta **7 metricas** por cada combinacion de plataforma + direccion + tienda:

| Metrica | Descripcion | Ejemplo |
|---|---|---|
| **Precio del producto** | Precio individual de cada producto monitoreado | $109.00 |
| **Delivery fee** | Costo de envio cobrado al consumidor | $29.00 / $0 (gratis) |
| **Service fee** | Tarifa de servicio de la plataforma | $9.00 |
| **Tiempo estimado** | Rango de tiempo de entrega | 25-35 min |
| **Descuentos activos** | Promociones visibles en la tienda | "Envio Gratis", "20% off" |
| **Disponibilidad** | Si la tienda/producto esta disponible | True / False |
| **Precio total** | Suma: productos + delivery fee + service fee | $147.00 |

---

## Cobertura Geografica

**25 direcciones** distribuidas equitativamente en 5 zonas de la CDMX:

| Zona | Direcciones | NSE cubiertos | Colonias representativas |
|---|---|---|---|
| **Centro** | 5 | alto, medio_alto, medio, medio_bajo | Juarez, Roma Norte, Centro Historico, Condesa, Doctores |
| **Norte** | 5 | medio_alto, medio, bajo | Lindavista, Tepeyac, Industrial Vallejo, Claveria |
| **Sur** | 5 | medio_alto, medio, bajo | Del Valle, Narvarte, Coyoacan, Coapa, Pedregal |
| **Oriente** | 5 | medio, medio_bajo, bajo | Jardin Balbuena, Moctezuma, Agricola Oriental, Iztapalapa |
| **Poniente** | 5 | alto, medio, bajo | Polanco, Santa Fe, Guadalupe Inn, Tacubaya, Los Alpes |

**Criterios de seleccion:**
- Cobertura de todos los niveles socioeconomicos (AMAI)
- Zonas donde las 3 plataformas operan
- Diversidad en densidad comercial (high, medium, low)
- Cada direccion incluye coordenadas (lat/lng) y justificacion

---

## Productos Monitoreados

| Restaurante | Producto | Tipo | Plataformas |
|---|---|---|---|
| **McDonald's** | Big Mac | Individual | Rappi, Uber Eats, DiDi Food |
| **McDonald's** | McTrio Big Mac | Combo | Rappi, Uber Eats, DiDi Food |
| **McDonald's** | McNuggets 10 pzas | Individual (max_price: $250) | Rappi, Uber Eats, DiDi Food |
| **Burger King** | Whopper | Individual | Rappi, Uber Eats, DiDi Food |
| **Burger King** | Combo Whopper | Combo | Rappi, Uber Eats, DiDi Food |
| **Starbucks** | Caffe Americano Grande | Individual | Rappi, Uber Eats, DiDi Food |
| **Starbucks** | Frappuccino Mocha Grande | Individual | Rappi, Uber Eats, DiDi Food |

**Logica de matching:**
- Busqueda por `search_terms` con substring matching
- Preferencia por nombres mas cortos (item individual > combo pack)
- Filtro `max_price` para evitar matchear combos familiares

---

## Insights Generados

El motor de insights genera automaticamente **5-7 hallazgos accionables**, cada uno con:

| Componente | Descripcion |
|---|---|
| **Finding** | Hallazgo basado en datos con cifras concretas |
| **Impact** | Impacto estimado en el negocio |
| **Recommendation** | Accion concreta recomendada |

**Categorias de insights:**

1. **Posicionamiento de Precios** — Comparacion de precios promedio por plataforma
2. **Estructura de Fees** — Delivery fee + service fee totales, tasa de envio gratis
3. **Velocidad de Entrega** — Tiempos promedio por plataforma y zona mas lenta
4. **Cobertura Geografica** — Disponibilidad por zona y plataforma
5. **Estrategia Promocional** — Agresividad en descuentos y envio gratis
6. **Costo Total al Consumidor** — Precio final comparativo (producto + fees)
7. **Variabilidad por NSE** — Diferenciacion de precios en zonas alto vs bajo

---

## Visualizaciones

7 graficos interactivos con colores consistentes por plataforma:
- **Rappi:** `#FF441F` (rojo)
- **Uber Eats:** `#06C167` (verde)
- **DiDi Food:** `#FF8C00` (naranja)

| Grafico | Tipo | Ejes |
|---|---|---|
| Comparacion de Precios | Barras agrupadas | Producto x Plataforma |
| Estructura de Fees | Barras apiladas | Plataforma x (Delivery + Service) |
| Delivery Fee por Zona | Heatmap | Zona x Plataforma |
| Tiempos de Entrega | Barras agrupadas | Zona x Plataforma |
| Precio Total Comparativo | Barras agrupadas | Tienda x Plataforma |
| Disponibilidad por Zona | Barras agrupadas | Zona x Plataforma |
| Precios por NSE | Barras agrupadas | NSE x Plataforma |

---

## Screenshots como Evidencia

El sistema captura automaticamente screenshots en cada paso del scraping:

| Evento | Nomenclatura | Descripcion |
|---|---|---|
| **Extraccion exitosa** | `{platform}_success_{addr}_{store}_{timestamp}.png` | Pagina del menu con datos visibles |
| **Tienda no encontrada** | `{platform}_notfound_{addr}_{store}_{timestamp}.png` | Pagina de busqueda sin resultados |
| **Error de ubicacion** | `{platform}_error_location_{addr}_{store}_{timestamp}.png` | Fallo en configuracion de direccion |
| **Error general** | `{platform}_error_{addr}_{store}_attempt{n}_{timestamp}.png` | Excepcion durante scraping |

Los screenshots se visualizan en la pestana **Screenshots** del dashboard con filtros por plataforma y estado.

---

## Tests

```bash
# Ejecutar todos los tests
pytest tests/ -v

# Solo tests de scrapers
pytest tests/test_scrapers.py -v

# Solo tests de analisis
pytest tests/test_analysis.py -v
```

**Cobertura (50 tests):**

| Modulo | Tests | Que valida |
|---|---|---|
| ScrapingResult | 6 | Constructor, add_product, to_dict, total_price |
| BaseScraper | 6 | parse_price (formatos), parse_time (rangos) |
| RappiScraper | 5 | Product matching, nested items, max_price, shortest name |
| UberEatsScraper | 3 | Product matching, centavos conversion, max_price |
| DidiFoodScraper | 4 | Product matching, nested menu, delivery info, max_price |
| Comparator | 13 | load_data, flatten, compare_prices/fees/times, availability |
| Insights | 3 | Generacion, estructura, categorias |
| Visualizations | 7 | 7 graficos + manejo de datos vacios |
| **Total** | **50** | |

---

## CI/CD con GitHub Actions

**Workflow:** `.github/workflows/scrape.yml`

### Triggers

| Trigger | Configuracion |
|---|---|
| **Manual** | GitHub UI con inputs: platforms, max_addresses, zones |
| **Programado** | Diario a las 08:00 UTC (02:00 CDMX) |

### Jobs

1. **Scrape** — Ejecuta el scraper, sube artifacts (CSV/JSON, 30 dias), commitea datos al repo
2. **Test** — Ejecuta pytest en paralelo

### Uso Manual

1. Ir a la pestana **Actions** del repo en GitHub
2. Seleccionar **Competitive Intelligence Scraping**
3. Click **Run workflow**
4. Configurar: platforms, max_addresses (default: 5), zones
5. Los resultados se commitean automaticamente al repo

---

## Decisiones Tecnicas

### Playwright sobre Selenium

- **Auto-wait:** Reduce flakiness en SPAs React/Vue sin `sleep()` explicitos
- **API async nativa:** Mayor throughput y patron de concurrencia natural
- **CDP directo:** Mas rapido que WebDriver protocol
- **Multi-browser:** Soporte nativo para Chromium, Firefox, WebKit

### Estrategia Multi-Fuente de Extraccion

Cada plataforma utiliza la estrategia optima segun su arquitectura:

| Plataforma | Estrategia Principal | Fallback | Detalle |
|---|---|---|---|
| **Rappi** | Playwright (Next.js `__NEXT_DATA__` + JSON-LD) | DOM parsing | Cookie clearing entre direcciones para forzar relocalizacion |
| **Uber Eats** | httpx + Sitemap XML + JSON-LD Schema.org | Playwright browser | Descubre URLs via sitemaps gzipped, extrae menu/precios via JSON-LD sin browser — evita PerimeterX |
| **DiDi Food** | httpx + SEO pages (ciudad + categorias) | URL directa + Playwright | Busca en paginas de categoria (hamburguesas, cafe) para encontrar BK y Starbucks |

**Estrategias de extraccion por prioridad (dentro de cada scraper):**

| Prioridad | Fuente | Ventaja | Usado por |
|---|---|---|---|
| 1 | Sitemap XML + JSON-LD via httpx | Sin browser, evade anti-bot, datos estructurados | Uber Eats |
| 2 | SEO pages + regex via httpx | Sin browser, descubre tiendas por categoria | DiDi Food |
| 3 | `__NEXT_DATA__` / `__NUXT__` via Playwright | Datos completos en JSON puro | Rappi |
| 4 | JSON-LD via Playwright | Estandar Schema.org | Rappi (fallback) |
| 5 | DOM parsing | Siempre disponible | Todos (ultimo recurso) |

### Matching de Productos Inteligente

- **Substring matching** con lista de `search_terms` configurable
- **Preferencia por nombre mas corto:** evita matchear "Big Mac + Coca + Papas" cuando se busca "Big Mac"
- **Filtro `max_price`:** evita matchear combos familiares de $649 cuando se busca McNuggets 10 ($119)

### CSV/JSON sobre Base de Datos

- Volumen de datos manejable (~100-300 registros por ejecucion)
- Maxima simplicidad y portabilidad
- Compatible con pandas sin overhead de conexion

---

## Estrategias Anti-Deteccion

| Tecnica | Implementacion |
|---|---|
| **HTTP directo (httpx)** | Uber Eats y DiDi Food evitan browser completamente — extraccion via sitemaps y SEO pages con httpx async, evadiendo anti-bot de PerimeterX |
| **Stealth mode** | `playwright-stealth` oculta `navigator.webdriver` y otras senales de automatizacion (Rappi, fallbacks) |
| **User-Agent rotation** | `fake-useragent` genera UA aleatorios de Chrome/Edge en desktop |
| **Cookie clearing** | Rappi: limpieza de cookies entre direcciones para forzar relocalizacion del store |
| **URL rotation** | Uber Eats: rotacion de store URLs por `address_id` para variabilidad geografica |
| **Viewport variado** | ±50px de variacion aleatoria sobre 1366x768 |
| **Delays aleatorios** | 2-5 segundos entre cada accion (distribucion uniforme) |
| **Geolocalizacion real** | Browser context con lat/lng del address target |
| **Locale/Timezone** | `es-MX` + `America/Mexico_City` para matching con el mercado |
| **Retry con backoff** | Multi-URL retry (hasta 5 URLs) + exponencial (2^n, max 30s) ante fallos |
| **Filtro de stores** | Exclusion de tiendas especializadas (postres, helados, McCafe) para matchear el restaurante principal |

---

## Limitaciones Conocidas

| Limitacion | Detalle | Mitigacion |
|---|---|---|
| **Uber Eats warmup** | Las primeras 2-4 requests HTTP a Uber Eats fallan (rate limiting inicial) | Multi-URL retry: intenta hasta 5 URLs distintas por tienda |
| **Uber Eats fees/tiempos** | JSON-LD y HTML estatico no incluyen delivery fee, service fee ni ETA (requieren sesion autenticada con ubicacion) | Se extrae `total_price` del subtotal de productos; se intenta parsear `__REDUX_STATE__` cuando disponible |
| **Service fee** | Solo visible en el flujo de checkout en las 3 plataformas, no en la pagina de la tienda | Se busca en DOM, `__NEXT_DATA__`, interceptores de red; documentado como limitacion inherente |
| **Precios variables** | Los precios pueden cambiar segun hora/demanda (dynamic pricing) | Timestamps exactos para trazabilidad |
| **Rate limiting** | Delays de 2-5s limitan el throughput | Ejecucion programada via GitHub Actions |
| **Sin datos historicos** | Cada ejecucion es un snapshot puntual | Acumulacion via commits automaticos en CI |
| **Tiendas especializadas** | URLs de "Postres McDonald's", "McCafe" etc. pueden matchear incorrectamente | Filtro de exclusion por terminos (postres, helados, mccafe, pollos-de-mc) |
| **DiDi Food timeouts** | Algunas tiendas en zonas perifericas pueden no responder a tiempo | Timeout configurable + retry con backoff |

### Problemas Resueltos

| Problema Original | Solucion Implementada | Resultado |
|---|---|---|
| **Uber Eats 100% bloqueado** por PerimeterX | Estrategia Sitemap XML + JSON-LD via httpx (sin browser) | ~89% tasa de exito |
| **DiDi Food solo encontraba McDonald's** | Descubrimiento via paginas de categoria SEO (hamburguesas, cafe) con paginacion | ~89% tasa de exito, encuentra BK y Starbucks |
| **Rappi precios identicos en todas las zonas** | Limpieza de cookies entre direcciones + re-set de cookie de ubicacion | Precios variados por zona (ej: Frappuccino $112-$137) |
| **Compatibilidad Python** | Python 3.10+ requerido (3.13 en desarrollo) | Compatible con HuggingFace Spaces |
| **Tasa de exito global: ~44%** | Todas las soluciones anteriores combinadas | **Tasa de exito: 100% (225/225)** |

---

## Consideraciones Eticas

- **Datos publicos:** Solo se recolectan datos visibles para cualquier usuario
- **Rate limiting:** 2-5 segundos entre requests para no sobrecargar servidores
- **User-Agents reales:** No se finge ser Googlebot ni otros bots de indexacion
- **Proposito:** Ejercicio tecnico de reclutamiento / analisis competitivo legitimo
- **Sin scraping de datos personales:** Solo precios, fees y tiempos publicos
- **robots.txt:** Respetado cuando es posible
