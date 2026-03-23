"""
Scraper para Uber Eats Mexico (ubereats.com/mx).

Estrategia de extraccion (v3 — sitemap + JSON-LD):
1. Descubre store URLs via sitemaps de Uber Eats
2. Fetch directo de paginas de tienda via HTTP (bypassa PerimeterX del SPA)
3. Extrae datos de JSON-LD (Schema.org Restaurant + Menu)
4. Extrae datos adicionales de __REDUX_STATE__

¿Por que esta estrategia?
- PerimeterX bloquea la interaccion con el SPA (no se pueden hacer API calls)
- Las paginas de tienda individuales SI renderizan JSON-LD con menus completos
- Los sitemaps son publicos y contienen URLs de todas las tiendas en Mexico
- httpx con headers de browser bypassa la proteccion de las paginas estaticas
"""
import asyncio
import gzip
import json
import re
from typing import Optional

import httpx

from config.settings import PLATFORMS, PROCESSED_DIR
from src.scrapers.base import BaseScraper, ScrapingResult
from src.utils.anti_detection import get_random_user_agent
from src.utils.logger import get_logger

logger = get_logger("scraper.uber_eats")

# Mapeo de tiendas
STORE_SEARCH_NAMES = {
    "mcdonalds": "McDonald's",
    "burger_king": "Burger King",
    "starbucks": "Starbucks",
}

# Terminos para identificar tiendas CDMX en sitemaps
CDMX_AREA_TERMS = [
    "reforma", "polanco", "condesa", "roma", "coyoacan", "del-valle",
    "santa-fe", "insurgentes", "chapultepec", "juarez", "narvarte",
    "lindavista", "coapa", "pedregal", "xola", "mixcoac",
    "tlalpan", "universidad", "patriotismo", "revoluc", "cuauhtemoc",
    "perisur", "interlomas", "cdmx", "ciudad-de-mexico", "doctores",
    "tacubaya", "tepeyac", "iztapalapa", "balbuena", "moctezuma",
    "satelite", "ecatepec", "naucalpan", "vallejo", "azcapotzalco",
    "claveria", "obregon", "san-angel", "coyoacan", "benito-juarez",
    "san-jeronimo", "centro", "historico", "zocalo",
]


class UberEatsScraper(BaseScraper):
    """Scraper para Uber Eats Mexico via sitemaps + JSON-LD."""

    platform_name = "uber_eats"
    base_url = PLATFORMS["uber_eats"]["base_url"]

    def __init__(self):
        super().__init__()
        self._current_address_id = None
        self._http_client: Optional[httpx.AsyncClient] = None
        # Cache de URLs descubiertas: {store_id: [url1, url2, ...]}
        self._store_urls: dict[str, list[str]] = {}
        self._sitemap_loaded = False

    async def setup(self):
        """Inicializa browser y cliente HTTP."""
        await super().setup()
        self._http_client = httpx.AsyncClient(
            timeout=30.0,
            follow_redirects=True,
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "es-MX,es;q=0.9,en;q=0.8",
                "Accept-Encoding": "gzip, deflate, br",
                "User-Agent": get_random_user_agent(),
            },
        )
        # Pre-cargar URLs de tiendas desde sitemaps
        await self._load_store_urls_from_sitemaps()

    async def teardown(self):
        """Cierra browser y cliente HTTP."""
        if self._http_client:
            await self._http_client.aclose()
        await super().teardown()

    # --- Implementacion de metodos abstractos ---

    async def set_location(self, address: dict) -> bool:
        """
        Para Uber Eats via sitemaps, la ubicacion se usa para seleccionar
        la tienda mas cercana de las URLs descubiertas.
        """
        self._current_address_id = address["id"]
        self.logger.info(f"Ubicacion configurada: {address['address'][:60]}...")
        return True

    async def search_store(self, store: dict) -> Optional[str]:
        """Selecciona la URL de tienda mas apropiada de las descubiertas."""
        store_id = store["id"]
        urls = self._store_urls.get(store_id, [])

        if not urls:
            self.logger.warning(
                f"No se encontraron URLs de Uber Eats para {store['name']} en CDMX"
            )
            return None

        # Rotar entre URLs para diferentes direcciones
        idx = (self._current_address_id - 1) % len(urls)
        url = urls[idx]
        self.logger.info(f"Usando store URL ({idx+1}/{len(urls)}): {url.split('/store/')[-1]}")

        # Navegar en el browser (para screenshots y fallback DOM)
        try:
            await self.page.goto(url, wait_until="domcontentloaded")
            await asyncio.sleep(3)
        except Exception as e:
            self.logger.debug(f"Browser navigation failed (using HTTP): {e}")

        return url

    async def extract_store_data(self, store: dict, result: ScrapingResult) -> ScrapingResult:
        """Extrae datos via HTTP fetch + JSON-LD parsing. Tries multiple URLs if needed."""
        store_id = store["id"]
        urls = self._store_urls.get(store_id, [])
        idx = (self._current_address_id - 1) % max(len(urls), 1)

        # Try up to 5 different URLs to find products
        # (first 2 requests often fail due to rate limiting warmup)
        tried = 0
        for offset in range(len(urls)):
            if tried >= 5:
                break
            url = urls[(idx + offset) % len(urls)]
            tried += 1

            await self._extract_via_http(url, store, result)

            # Check if we got useful products (at least one with price)
            has_priced_products = any(
                p.get("price") is not None and p.get("available")
                for p in result.products
            )
            if has_priced_products:
                break

            if tried < 5 and offset < len(urls) - 1:
                self.logger.info(f"  No products with prices from URL {tried}, trying next...")
                result.products = []
                result.active_discounts = []

        # Fallback: browser DOM
        if not result.products:
            await self._extract_from_browser(store, result)

        return result

    # --- Sitemap discovery ---

    async def _load_store_urls_from_sitemaps(self):
        """Carga URLs de tiendas CDMX desde los sitemaps de Uber Eats."""
        if self._sitemap_loaded:
            return

        self.logger.info("Cargando URLs de tiendas desde sitemaps de Uber Eats...")

        store_slug_patterns = {
            "mcdonalds": [r"mcdonalds?", r"mc-donalds"],
            "burger_king": [r"burger-king", r"burgerking"],
            "starbucks": [r"starbucks"],
        }

        # Excluir URLs de tiendas especializadas (no tienen menu completo)
        exclude_terms = [
            "postres", "dessert", "helados", "ice-cream", "mccafe",
            "pollos-de-mc", "desayunos-de-mc", "cafe-de-mc",
        ]

        # Buscar en los sitemaps de tiendas (los mas recientes primero)
        for i in range(30, 0, -1):
            if all(len(self._store_urls.get(sid, [])) >= 5 for sid in store_slug_patterns):
                break  # Ya tenemos suficientes URLs

            sitemap_url = f"https://www.ubereats.com/sitemap-store-771af823-{i:03d}.xml.gz"
            try:
                response = await self._http_client.get(sitemap_url)
                if response.status_code != 200:
                    continue

                try:
                    xml = gzip.decompress(response.content).decode("utf-8")
                except Exception:
                    xml = response.text

                # Encontrar todas las URLs de tiendas en Mexico
                mx_urls = re.findall(
                    r"<loc>(https://www\.ubereats\.com/mx/store/[^<]+)</loc>", xml
                )

                for url in mx_urls:
                    slug = url.split("/store/")[-1].lower()

                    # Verificar si es CDMX
                    if not any(term in slug for term in CDMX_AREA_TERMS):
                        continue

                    # Excluir tiendas especializadas
                    if any(term in slug for term in exclude_terms):
                        continue

                    # Clasificar por tienda
                    for store_id, patterns in store_slug_patterns.items():
                        if any(re.search(p, slug) for p in patterns):
                            if store_id not in self._store_urls:
                                self._store_urls[store_id] = []
                            if url not in self._store_urls[store_id]:
                                self._store_urls[store_id].append(url)

            except Exception as e:
                self.logger.debug(f"Error loading sitemap {i}: {e}")

        self._sitemap_loaded = True

        # Deduplicate and prioritize URLs (prefer central CDMX locations)
        priority_terms = ["reforma", "centro", "juarez", "roma", "condesa",
                          "polanco", "insurgentes", "del-valle", "narvarte"]
        for store_id in list(self._store_urls.keys()):
            urls = self._store_urls[store_id]
            # Deduplicate by URL ID (last path component)
            seen_ids = set()
            unique = []
            for u in urls:
                uid = u.split("/")[-1].lower()
                if uid not in seen_ids:
                    seen_ids.add(uid)
                    unique.append(u)
            # Sort: priority CDMX areas first
            def url_priority(u):
                slug = u.split("/store/")[-1].lower()
                for i, term in enumerate(priority_terms):
                    if term in slug:
                        return i
                return len(priority_terms)
            unique.sort(key=url_priority)
            self._store_urls[store_id] = unique

        for store_id, urls in self._store_urls.items():
            self.logger.info(
                f"  {store_id}: {len(urls)} URLs CDMX encontradas"
            )
            if urls:
                self.logger.info(f"    Top URL: {urls[0].split('/store/')[-1]}")

        if not any(self._store_urls.values()):
            self.logger.warning("No se encontraron URLs de tiendas CDMX en sitemaps")

    # --- HTTP extraction ---

    async def _extract_via_http(self, url: str, store: dict, result: ScrapingResult):
        """Fetch de pagina de tienda y extraccion de JSON-LD."""
        try:
            response = await self._http_client.get(url)
            if response.status_code != 200:
                self.logger.debug(f"HTTP fetch failed: {response.status_code}")
                return

            html = response.text

            # 1. Extraer JSON-LD (fuente principal)
            self._extract_json_ld_from_html(html, store, result)

            # 2. Extraer datos adicionales del HTML visible
            self._extract_fees_from_html(html, result)

            # 3. Extraer descuentos
            self._extract_discounts_from_html(html, result)

        except Exception as e:
            self.logger.debug(f"Error en HTTP extraction: {e}")

    def _extract_json_ld_from_html(self, html: str, store: dict, result: ScrapingResult):
        """Extrae y parsea JSON-LD de Restaurant/Menu del HTML."""
        ld_scripts = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>',
            html,
            re.DOTALL,
        )

        for script in ld_scripts:
            try:
                data = json.loads(script)
            except json.JSONDecodeError:
                continue

            if not isinstance(data, dict):
                continue

            ld_type = data.get("@type", "")

            if ld_type == "Restaurant" or "hasMenu" in data:
                # Store name
                store_name = data.get("name", "")
                if store_name:
                    self.logger.info(f"JSON-LD Restaurant: {store_name}")

                # Menu
                menu = data.get("hasMenu", {})
                sections = menu.get("hasMenuSection", [])

                if isinstance(sections, list):
                    all_items = []
                    for section in sections:
                        items = section.get("hasMenuItem", [])
                        if isinstance(items, list):
                            for item in items:
                                offers = item.get("offers", {})
                                price = None
                                if isinstance(offers, dict):
                                    price_raw = offers.get("price")
                                    if price_raw is not None:
                                        try:
                                            price = float(price_raw)
                                        except (ValueError, TypeError):
                                            price = self.parse_price(str(price_raw))

                                all_items.append({
                                    "name": item.get("name", ""),
                                    "price": price,
                                    "original_price": None,
                                })

                    if all_items:
                        self.logger.info(f"  Menu: {len(all_items)} items en {len(sections)} secciones")
                        self._match_products(all_items, store, result)

                # Delivery info
                if "potentialAction" in data:
                    action = data["potentialAction"]
                    if isinstance(action, dict):
                        delivery_time = action.get("deliveryTime", {})
                        if isinstance(delivery_time, dict):
                            transit = delivery_time.get("transitTime", {})
                            if isinstance(transit, dict):
                                min_val = transit.get("minValue")
                                max_val = transit.get("maxValue")
                                if min_val and max_val:
                                    result.estimated_delivery_time = f"{min_val}-{max_val} min"

                # Rating
                aggregate = data.get("aggregateRating", {})
                if isinstance(aggregate, dict):
                    rating = aggregate.get("ratingValue")
                    if rating:
                        self.logger.debug(f"  Rating: {rating}")

    def _extract_fees_from_html(self, html: str, result: ScrapingResult):
        """Extrae fees y tiempos del HTML, incluyendo __REDUX_STATE__."""
        # Buscar delivery fee en texto visible
        if result.delivery_fee is None:
            fee_patterns = [
                r"[Ee]nv[ií]o[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Dd]elivery[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Tt]arifa de entrega[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
            ]
            for pattern in fee_patterns:
                match = re.search(pattern, html)
                if match:
                    result.delivery_fee = self.parse_price(match.group(1))
                    break

            if result.delivery_fee is None:
                if re.search(r"[Ee]nv[ií]o\s*[Gg]ratis|\$0\s*[Ee]nv[ií]o", html):
                    result.delivery_fee = 0.0

        # Tiempo de entrega del HTML visible
        if result.estimated_delivery_time is None:
            time_match = re.search(r"(\d+)\s*[-–]\s*(\d+)\s*min", html)
            if time_match:
                result.estimated_delivery_time = f"{time_match.group(1)}-{time_match.group(2)} min"

        # Extraer datos de __REDUX_STATE__ si están disponibles
        if result.estimated_delivery_time is None or result.delivery_fee is None:
            self._extract_from_redux_state(html, result)

    def _extract_from_redux_state(self, html: str, result: ScrapingResult):
        """Intenta extraer fee/ETA desde __REDUX_STATE__ embebido."""
        try:
            match = re.search(
                r'id="__REDUX_STATE__">\s*(.*?)</script>', html, re.DOTALL
            )
            if not match:
                return
            raw = match.group(1)
            decoded = raw.encode().decode("unicode_escape")
            data = json.loads(decoded)

            # Buscar en feed.cachedResponses para datos del store
            feed = data.get("feed", {})
            cached = feed.get("cachedResponses", {})
            for key, resp in cached.items():
                if not isinstance(resp, dict):
                    continue
                body = resp.get("data", resp)
                if not isinstance(body, dict):
                    continue
                # Buscar ETA y fee en la estructura de feed
                self._search_redux_delivery_info(body, result, depth=0)
                if result.estimated_delivery_time and result.delivery_fee is not None:
                    break
        except Exception:
            pass

    def _search_redux_delivery_info(self, data, result: ScrapingResult, depth: int):
        """Busca delivery info recursivamente en Redux state."""
        if depth > 4 or (result.estimated_delivery_time and result.delivery_fee is not None):
            return

        if isinstance(data, dict):
            # ETA patterns
            for key in ("etaRange", "eta", "deliveryTime", "estimatedDeliveryTime"):
                if key in data and not result.estimated_delivery_time:
                    val = data[key]
                    if isinstance(val, dict):
                        mn = val.get("min", val.get("rawMin"))
                        mx = val.get("max", val.get("rawMax"))
                        if mn and mx:
                            result.estimated_delivery_time = f"{mn}-{mx} min"
                    elif isinstance(val, str) and "min" in val.lower():
                        result.estimated_delivery_time = self.parse_time(val)

            # Fee patterns
            for key in ("deliveryFee", "serviceFee", "fareInfo"):
                if key in data:
                    val = data[key]
                    fee_val = None
                    if isinstance(val, (int, float)):
                        fee_val = round(val / 100, 2) if val > 500 else round(val, 2)
                    elif isinstance(val, dict):
                        fee_val = val.get("total", val.get("amount"))
                        if isinstance(fee_val, (int, float)):
                            fee_val = round(fee_val / 100, 2) if fee_val > 500 else round(fee_val, 2)
                    elif isinstance(val, str):
                        fee_val = self.parse_price(val)

                    if fee_val is not None:
                        if "service" in key.lower() and result.service_fee is None:
                            result.service_fee = fee_val
                        elif result.delivery_fee is None:
                            result.delivery_fee = fee_val

            for val in data.values():
                if isinstance(val, (dict, list)):
                    self._search_redux_delivery_info(val, result, depth + 1)
        elif isinstance(data, list):
            for item in data[:5]:
                if isinstance(item, (dict, list)):
                    self._search_redux_delivery_info(item, result, depth + 1)

    def _extract_discounts_from_html(self, html: str, result: ScrapingResult):
        """Extrae descuentos del HTML."""
        patterns = [
            r"(\d+%\s*(?:de\s*)?(?:desc|off|descuento)[^\n<]{0,40})",
            r"((?:2x1|3x2)[^\n<]{0,40})",
            r"([Ee]nv[ií]o\s*[Gg]ratis[^\n<]{0,30})",
            r"(\$\d+\s*de\s*descuento[^\n<]{0,30})",
        ]
        for pattern in patterns:
            matches = re.findall(pattern, html)
            for match in matches:
                clean = re.sub(r"\s+", " ", match).strip()
                # Filtrar texto con caracteres no imprimibles (encoding issues)
                if not all(c.isprintable() or c.isspace() for c in clean):
                    continue
                if clean and 5 < len(clean) < 80 and clean not in result.active_discounts:
                    result.active_discounts.append(clean)

    def _match_products(self, menu_items: list, store: dict, result: ScrapingResult):
        """Busca los productos objetivo en el menu."""
        target_products = store.get("products", [])

        for target in target_products:
            search_terms = [t.lower() for t in target.get("search_terms", [target["name"]])]
            max_price = target.get("max_price")
            candidates = []

            for item in menu_items:
                item_name = item.get("name", "")
                if not item_name:
                    continue
                if any(term in item_name.lower() for term in search_terms):
                    price = item.get("price")
                    if max_price and price and price > max_price:
                        continue
                    candidates.append(item)

            if candidates:
                best = min(candidates, key=lambda c: len(c.get("name", "")))
                result.add_product(
                    product_id=target["id"],
                    name=best["name"],
                    price=best.get("price"),
                    available=True,
                    original_price=best.get("original_price"),
                )
            else:
                result.add_product(
                    product_id=target["id"],
                    name=target["name"],
                    price=None,
                    available=False,
                )

    # --- Browser fallback ---

    async def _extract_from_browser(self, store: dict, result: ScrapingResult):
        """Fallback: intenta extraer datos del DOM del browser."""
        try:
            # JSON-LD via browser
            scripts = await self.page.evaluate("""
                () => {
                    const els = document.querySelectorAll('script[type="application/ld+json"]');
                    return Array.from(els).map(el => el.textContent);
                }
            """)
            if scripts:
                for script in scripts:
                    try:
                        data = json.loads(script)
                        if isinstance(data, dict) and ("hasMenu" in data or data.get("@type") == "Restaurant"):
                            self._extract_json_ld_from_html(
                                f'<script type="application/ld+json">{script}</script>',
                                store,
                                result,
                            )
                    except json.JSONDecodeError:
                        continue
        except Exception as e:
            self.logger.debug(f"Browser extraction failed: {e}")
