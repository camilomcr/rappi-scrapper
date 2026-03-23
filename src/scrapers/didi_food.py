"""
Scraper para DiDi Food Mexico (didi-food.com/es-MX).

Estrategia de extraccion (revisada):
1. HTTP directo a paginas SEO (web.didiglobal.com) — mas confiable, no requiere SPA
2. SPA (didi-food.com) con busqueda — para tiendas sin pagina SEO
3. DOM parsing — fallback

DiDi Food usa:
- Dos dominios: didi-food.com (SPA) y web.didiglobal.com (SEO/marketing)
- SEO URL: web.didiglobal.com/mx/food/{city}/{restaurant-slug}/{storeID}/
- Store URL: didi-food.com/es-MX/food/store/{STORE_ID}/{StoreName}/
- Location via browser geolocation API
"""
import asyncio
import json
import re
from typing import Optional

import httpx

from config.settings import PLATFORMS
from src.scrapers.base import BaseScraper, ScrapingResult
from src.utils.anti_detection import get_random_user_agent


STORE_SEARCH_NAMES = {
    "mcdonalds": "McDonald's",
    "burger_king": "Burger King",
    "starbucks": "Starbucks",
}

# Slugs conocidos para buscar en paginas SEO de DiDi Food
STORE_SEO_SLUGS = {
    "mcdonalds": ["mcdonalds", "mcdonald", "mc-donalds"],
    "burger_king": ["burger-king", "burgerking", "burger_king"],
    "starbucks": ["starbucks", "starbucks-coffee"],
}

# Categorias donde buscar cada tienda en SEO
STORE_SEO_CATEGORIES = {
    "mcdonalds": ["hamburguesas"],
    "burger_king": ["hamburguesas"],
    "starbucks": ["cafe", "bebidas"],
}

# Paginas SEO de ciudades en DiDi Food
SEO_CITY_SLUGS = [
    "ciudad-de-mexico-cdmx",
    "mexico-city-cdmx",
    "cdmx",
]


class DidiFoodScraper(BaseScraper):
    """Scraper concreto para DiDi Food Mexico."""

    platform_name = "didi_food"
    base_url = PLATFORMS["didi_food"]["base_url"]

    def __init__(self):
        super().__init__()
        self._current_address_id = None
        self._intercepted_data: list[dict] = []
        self._http_client: Optional[httpx.AsyncClient] = None

    async def setup(self):
        """Inicializa el browser y el cliente HTTP."""
        await super().setup()
        self._http_client = httpx.AsyncClient(
            timeout=30.0,
            follow_redirects=True,
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "es-MX,es;q=0.9,en;q=0.8",
                "User-Agent": get_random_user_agent(),
            },
        )

    async def teardown(self):
        """Cierra browser y cliente HTTP."""
        if self._http_client:
            await self._http_client.aclose()
        await super().teardown()

    # --- Implementacion de metodos abstractos ---

    async def set_location(self, address: dict) -> bool:
        """Configura ubicacion en DiDi Food usando geolocation del browser."""
        if self._current_address_id == address["id"]:
            return True

        self.logger.info(f"Configurando ubicacion: {address['address'][:60]}...")

        # Actualizar geolocalizacion del browser context
        await self._context.set_geolocation({
            "latitude": address["lat"],
            "longitude": address["lng"],
        })

        # Configurar interceptor de respuestas de red
        self._intercepted_data = []
        await self._setup_network_interceptor()

        # Navegar a la pagina de food
        food_url = f"{self.base_url}/food/"
        try:
            await self.page.goto(food_url, wait_until="domcontentloaded")
            await asyncio.sleep(3)
            await self._dismiss_popups()
            await self._try_set_location_in_page(address)

            self._current_address_id = address["id"]
            self.logger.info(f"Ubicacion configurada para address_id={address['id']}")
            return True
        except Exception as e:
            self.logger.warning(f"Error configurando ubicacion: {e}")
            # Aun asi marcar como configurada para intentar con SEO pages
            self._current_address_id = address["id"]
            return True

    async def search_store(self, store: dict) -> Optional[str]:
        """
        Busca una tienda en DiDi Food.
        Intenta multiples estrategias en orden de confiabilidad.
        """
        store_id = store["id"]
        search_name = STORE_SEARCH_NAMES.get(store_id, store["name"])

        # Estrategia 1: HTTP directo a paginas SEO (mas confiable)
        store_url = await self._search_via_seo_http(store_id, search_name)
        if store_url:
            return store_url

        # Estrategia 2: buscar via pagina SEO con browser
        store_url = await self._search_via_seo_page(search_name)
        if store_url:
            return store_url

        # Estrategia 3: buscar en la SPA
        store_url = await self._search_in_spa(search_name)
        if store_url:
            return store_url

        self.logger.warning(f"Tienda '{store['name']}' no encontrada en DiDi Food")
        return None

    async def extract_store_data(self, store: dict, result: ScrapingResult) -> ScrapingResult:
        """Extrae datos de la pagina de una tienda en DiDi Food."""
        current_url = self.page.url

        # 1. Intentar HTTP directo para la pagina actual (si es SEO)
        if "didiglobal.com" in current_url:
            http_data = await self._extract_seo_page_data_http(current_url)
            if http_data:
                self._parse_seo_html_data(http_data, store, result)

        # 2. Intentar hydration data (Nuxt/Vue)
        if not result.products:
            hydration = await self._extract_hydration_data()
            if hydration:
                self._parse_hydration_data(hydration, store, result)

        # 3. Intentar datos interceptados de red
        if not result.products and self._intercepted_data:
            self._parse_intercepted_data(store, result)

        # 4. Fallback: DOM
        if not result.products:
            await self._extract_from_dom(store, result)

        # 5. Fees y tiempo
        await self._extract_fees_and_time(result)

        # 6. Descuentos
        await self._extract_discounts(result)

        return result

    # --- HTTP directo a SEO pages ---

    async def _search_via_seo_http(self, store_id: str, search_name: str) -> Optional[str]:
        """
        Busca una tienda via HTTP directo a paginas SEO de DiDi Food.
        Busca en: 1) pagina de ciudad, 2) paginas de categoria, 3) URLs directas.
        """
        seo_slugs = STORE_SEO_SLUGS.get(store_id, [search_name.lower().replace("'", "").replace(" ", "-")])

        for city_slug in SEO_CITY_SLUGS:
            # 1. Buscar en la pagina de la ciudad
            result = await self._search_seo_page_for_store(
                f"https://web.didiglobal.com/mx/food/{city_slug}/",
                seo_slugs, search_name,
            )
            if result:
                return result

            # 2. Buscar en paginas de categoria (multiple pages for more stores)
            categories = STORE_SEO_CATEGORIES.get(store_id, [])
            for category in categories:
                # Search pages 1-3 to find more store locations
                all_category_links = []
                for page_num in range(1, 4):
                    suffix = f"?page={page_num}" if page_num > 1 else ""
                    cat_url = f"https://web.didiglobal.com/mx/food/{city_slug}/categoria/{category}/{suffix}"
                    links = await self._collect_seo_store_links(cat_url, seo_slugs)
                    all_category_links.extend(links)
                    if not links:
                        break  # No more pages

                if all_category_links:
                    # Deduplicate by store ID
                    seen_ids = set()
                    unique = []
                    for url in all_category_links:
                        sid = url.rstrip('/').split('/')[-1]
                        if sid not in seen_ids:
                            seen_ids.add(sid)
                            unique.append(url)

                    idx = ((self._current_address_id or 1) - 1) % len(unique)
                    url = unique[idx]
                    self.logger.info(f"Store SEO encontrado ({idx+1}/{len(unique)}): {url.split('/')[-3]}")
                    await self.page.goto(url, wait_until="domcontentloaded")
                    await asyncio.sleep(3)
                    return url

            # 3. Probar URLs directas construidas
            for slug in seo_slugs:
                direct_urls = [
                    f"https://web.didiglobal.com/mx/food/{city_slug}/{slug}/",
                    f"https://web.didiglobal.com/mx/food/{city_slug}/{slug}-cdmx/",
                ]
                for url in direct_urls:
                    try:
                        response = await self._http_client.get(url)
                        if response.status_code == 200 and len(response.text) > 5000:
                            if search_name.lower() in response.text.lower() or slug in response.text.lower():
                                self.logger.info(f"Store SEO directo: {url}")
                                await self.page.goto(url, wait_until="domcontentloaded")
                                await asyncio.sleep(3)
                                return url
                    except Exception:
                        continue

        return None

    async def _collect_seo_store_links(self, page_url: str, seo_slugs: list) -> list:
        """Collect all matching store links from a single SEO page."""
        links = []
        try:
            response = await self._http_client.get(page_url)
            if response.status_code != 200:
                return links
            html = response.text
            for slug in seo_slugs:
                pattern = rf'href="([^"]*/{re.escape(slug)}[^"]*)"'
                matches = re.findall(pattern, html, re.IGNORECASE)
                for link in matches:
                    if not re.search(r'/\d+/?$', link):
                        continue
                    full_url = link if link.startswith("http") else f"https://web.didiglobal.com{link}"
                    if full_url not in links:
                        links.append(full_url)
        except Exception:
            pass
        return links

    async def _search_seo_page_for_store(self, page_url: str, seo_slugs: list, search_name: str) -> Optional[str]:
        """Busca links de tienda en una pagina SEO de DiDi Food."""
        try:
            response = await self._http_client.get(page_url)
            if response.status_code != 200:
                return None

            html = response.text
            # Collect all matching store links
            all_store_links = []
            seen_ids = set()
            for slug in seo_slugs:
                pattern = rf'href="([^"]*/{re.escape(slug)}[^"]*)"'
                links = re.findall(pattern, html, re.IGNORECASE)
                for link in links:
                    if not re.search(r'/\d+/?$', link):
                        continue
                    store_id = link.rstrip('/').split('/')[-1]
                    if store_id in seen_ids:
                        continue
                    seen_ids.add(store_id)
                    full_url = link if link.startswith("http") else f"https://web.didiglobal.com{link}"
                    all_store_links.append(full_url)

            if all_store_links:
                # Rotate stores based on address_id for geographic variation
                idx = ((self._current_address_id or 1) - 1) % len(all_store_links)
                url = all_store_links[idx]
                self.logger.info(f"Store SEO encontrado ({idx+1}/{len(all_store_links)}): {url.split('/')[-3]}")
                await self.page.goto(url, wait_until="domcontentloaded")
                await asyncio.sleep(3)
                return url

        except Exception as e:
            self.logger.debug(f"Error HTTP SEO: {e}")

        return None

    async def _extract_seo_page_data_http(self, url: str) -> Optional[str]:
        """Fetch de una pagina SEO y retorna el HTML para parsing."""
        try:
            response = await self._http_client.get(url)
            if response.status_code == 200:
                return response.text
        except Exception as e:
            self.logger.debug(f"Error fetch SEO page: {e}")
        return None

    @staticmethod
    def _clean_html(text):
        """Remove HTML tags and clean up text."""
        clean = re.sub(r'<[^>]+>', ' ', text)
        clean = re.sub(r'\s+', ' ', clean).strip()
        return clean

    def _parse_seo_html_data(self, html: str, store: dict, result: ScrapingResult):
        """Parsea datos directamente del HTML de una pagina SEO de DiDi Food."""
        target_products = store.get("products", [])

        # Strip HTML to get clean text for price matching
        clean_text = self._clean_html(html)

        for target in target_products:
            search_terms = [t.lower() for t in target.get("search_terms", [target["name"]])]
            max_price = target.get("max_price")

            candidates = []
            for term in search_terms:
                # Search in clean text: name followed by price
                pattern = rf'({re.escape(term)}[^$]{{0,80}})\$\s*([\d,]+(?:\.\d{{1,2}})?)'
                matches = re.findall(pattern, clean_text, re.IGNORECASE)
                for context, price_str in matches:
                    price = self.parse_price(price_str)
                    if price and (not max_price or price <= max_price):
                        name = context.strip()[:80]
                        candidates.append({"name": name, "price": price})

                # Also search: price before name
                pattern2 = rf'\$\s*([\d,]+(?:\.\d{{1,2}})?)([^$]{{0,80}}{re.escape(term)})'
                matches2 = re.findall(pattern2, clean_text, re.IGNORECASE)
                for price_str, context in matches2:
                    price = self.parse_price(price_str)
                    if price and (not max_price or price <= max_price):
                        candidates.append({"name": context.strip()[:80], "price": price})

            if candidates:
                best = min(candidates, key=lambda c: len(c["name"]))
                result.add_product(
                    product_id=target["id"],
                    name=best["name"],
                    price=best["price"],
                    available=True,
                )
            else:
                result.add_product(
                    product_id=target["id"],
                    name=target["name"],
                    price=None,
                    available=False,
                )

        # Extraer fees y tiempo del HTML
        if result.delivery_fee is None:
            fee_match = re.search(r'[Ee]nv[ií]o[:\s]*\$\s*([\d,]+(?:\.\d{2})?)', html)
            if fee_match:
                result.delivery_fee = self.parse_price(fee_match.group(1))
            elif re.search(r'[Ee]nv[ií]o\s*[Gg]ratis|[Ee]ntrega\s*[Gg]ratis', html):
                result.delivery_fee = 0.0

        if result.estimated_delivery_time is None:
            time_match = re.search(r'(\d+\s*[-–]\s*\d+)\s*min', html)
            if time_match:
                result.estimated_delivery_time = self.parse_time(time_match.group(0))
            else:
                time_match2 = re.search(r'(\d+)\s*min', html)
                if time_match2:
                    result.estimated_delivery_time = self.parse_time(time_match2.group(0))

    # --- Location helpers ---

    async def _dismiss_popups(self):
        """Cierra popups y modales iniciales."""
        selectors = [
            "button:has-text('Aceptar')",
            "button:has-text('Entendido')",
            "button:has-text('Cerrar')",
            "button:has-text('OK')",
            "button:has-text('Permitir')",
            "[aria-label='close']",
            "[aria-label='Cerrar']",
        ]
        for sel in selectors:
            try:
                btn = self.page.locator(sel).first
                if await btn.is_visible(timeout=1500):
                    await btn.click()
                    await asyncio.sleep(0.5)
            except Exception:
                continue

    async def _try_set_location_in_page(self, address: dict):
        """Intenta configurar la ubicacion dentro de la pagina."""
        input_selectors = [
            "input[placeholder*='direcci']",
            "input[placeholder*='ubicaci']",
            "input[placeholder*='address']",
            "input[placeholder*='buscar']",
            "input[type='text']",
        ]

        for sel in input_selectors:
            try:
                inp = self.page.locator(sel).first
                if await inp.is_visible(timeout=3000):
                    await inp.click()
                    await inp.fill("")
                    await asyncio.sleep(0.3)

                    addr_text = address["address"].split(",")[0]
                    await inp.type(addr_text, delay=60)
                    await asyncio.sleep(2)

                    suggestion = self.page.locator(
                        "ul li, [role='option'], [class*='suggestion']"
                    ).first
                    if await suggestion.is_visible(timeout=3000):
                        await suggestion.click()
                        await asyncio.sleep(1)

                        for btn_text in ["Confirmar", "Listo", "Continuar", "Aceptar"]:
                            try:
                                btn = self.page.locator(f"button:has-text('{btn_text}')").first
                                if await btn.is_visible(timeout=2000):
                                    await btn.click()
                                    await asyncio.sleep(1)
                                    return
                            except Exception:
                                continue
                    return
            except Exception:
                continue

        self.logger.debug("No se encontro input de direccion, usando geolocation")

    async def _setup_network_interceptor(self):
        """Intercepta respuestas de red para capturar datos de la API."""
        async def handle_response(response):
            try:
                url = response.url
                content_type = response.headers.get("content-type", "")
                if "json" in content_type and response.status == 200:
                    if any(kw in url.lower() for kw in (
                        "store", "menu", "shop", "food", "product", "item",
                    )):
                        body = await response.json()
                        self._intercepted_data.append({
                            "url": url,
                            "data": body,
                        })
            except Exception:
                pass

        self.page.on("response", handle_response)

    # --- Store search ---

    async def _search_in_spa(self, search_name: str) -> Optional[str]:
        """Busca dentro de la SPA de DiDi Food."""
        try:
            search_selectors = [
                "input[placeholder*='buscar']",
                "input[placeholder*='Buscar']",
                "input[placeholder*='search']",
                "input[type='search']",
                "[data-testid='search-input']",
            ]

            for sel in search_selectors:
                try:
                    inp = self.page.locator(sel).first
                    if await inp.is_visible(timeout=3000):
                        await inp.click()
                        await inp.fill(search_name)
                        await asyncio.sleep(2)

                        result_link = self.page.locator(
                            f"a:has-text('{search_name}')"
                        ).first
                        if await result_link.is_visible(timeout=5000):
                            href = await result_link.get_attribute("href")
                            if href:
                                full_url = href if href.startswith("http") else f"{self.base_url}{href}"
                                await self.page.goto(full_url, wait_until="domcontentloaded")
                                await asyncio.sleep(3)
                                self.logger.info(f"Tienda encontrada via SPA: {full_url[:80]}")
                                return full_url
                except Exception:
                    continue

            # Fallback: buscar links de tienda en la pagina actual
            store_link = self.page.locator(
                f"a[href*='/store/']:has-text('{search_name}')"
            ).first
            try:
                if await store_link.is_visible(timeout=3000):
                    href = await store_link.get_attribute("href")
                    if href:
                        full_url = href if href.startswith("http") else f"{self.base_url}{href}"
                        await self.page.goto(full_url, wait_until="domcontentloaded")
                        await asyncio.sleep(3)
                        self.logger.info(f"Tienda en pagina: {full_url[:80]}")
                        return full_url
            except Exception:
                pass

        except Exception as e:
            self.logger.debug(f"Error buscando en SPA: {e}")

        return None

    async def _search_via_seo_page(self, search_name: str) -> Optional[str]:
        """Busca via paginas SEO en web.didiglobal.com usando el browser."""
        for city_slug in SEO_CITY_SLUGS:
            try:
                seo_url = f"https://web.didiglobal.com/mx/food/{city_slug}/"
                self.logger.debug(f"Probando SEO: {seo_url}")
                await self.page.goto(seo_url, wait_until="domcontentloaded")
                await asyncio.sleep(3)

                # Buscar link con el nombre del restaurante
                link = self.page.locator(
                    f"a:has-text('{search_name}')"
                ).first
                try:
                    if await link.is_visible(timeout=5000):
                        href = await link.get_attribute("href")
                        if href:
                            full_url = href if href.startswith("http") else f"https://web.didiglobal.com{href}"
                            self.logger.info(f"Tienda via SEO: {full_url[:80]}")
                            await self.page.goto(full_url, wait_until="domcontentloaded")
                            await asyncio.sleep(3)
                            return full_url
                except Exception:
                    pass

                # Fallback: link por href slug
                name_slug = search_name.lower().replace("'", "").replace(" ", "-")
                link_by_href = self.page.locator(f"a[href*='{name_slug}']").first
                try:
                    if await link_by_href.is_visible(timeout=3000):
                        href = await link_by_href.get_attribute("href")
                        if href:
                            full_url = href if href.startswith("http") else f"https://web.didiglobal.com{href}"
                            self.logger.info(f"Tienda via SEO href: {full_url[:80]}")
                            await self.page.goto(full_url, wait_until="domcontentloaded")
                            await asyncio.sleep(3)
                            return full_url
                except Exception:
                    pass

            except Exception as e:
                self.logger.debug(f"Error con SEO {city_slug}: {e}")

        return None

    # --- Data extraction ---

    async def _extract_hydration_data(self) -> Optional[dict]:
        """Extrae datos de hydration (Nuxt, Vue, Next)."""
        try:
            data = await self.page.evaluate("""
                () => {
                    if (window.__NUXT__) return { source: 'nuxt', data: window.__NUXT__ };
                    if (window.__INITIAL_STATE__) return { source: 'vuex', data: window.__INITIAL_STATE__ };
                    const nextEl = document.getElementById('__NEXT_DATA__');
                    if (nextEl) return { source: 'next', data: JSON.parse(nextEl.textContent) };
                    if (window.__APP_DATA__) return { source: 'app', data: window.__APP_DATA__ };
                    if (window.__DATA__) return { source: 'data', data: window.__DATA__ };
                    return null;
                }
            """)
            if data:
                self.logger.debug(f"Hydration data: {data['source']}")
                return data
        except Exception as e:
            self.logger.debug(f"No hydration data: {e}")
        return None

    def _parse_hydration_data(self, hydration: dict, store: dict, result: ScrapingResult):
        """Parsea datos de hydration."""
        try:
            data = hydration.get("data", {})
            menu_items = self._find_menu_items(data)
            if menu_items:
                self._match_products(menu_items, store, result)
            self._find_delivery_info(data, result)
        except Exception as e:
            self.logger.debug(f"Error parseando hydration: {e}")

    def _find_menu_items(self, data, depth: int = 0) -> list:
        """Busca items de menu recursivamente."""
        if depth > 6:
            return []

        items = []

        if isinstance(data, dict):
            for key in ("items", "products", "menu", "menuItems", "foodItems", "dishes"):
                if key in data and isinstance(data[key], list):
                    for item in data[key]:
                        if isinstance(item, dict) and ("name" in item or "title" in item):
                            name = item.get("name", item.get("title", ""))
                            price = None
                            for pk in ("price", "realPrice", "salePrice", "unitPrice", "amount"):
                                if pk in item and item[pk] is not None:
                                    val = item[pk]
                                    if isinstance(val, (int, float)):
                                        price = round(val / 100, 2) if val > 500 else round(val, 2)
                                    else:
                                        price = self.parse_price(str(val))
                                    if price:
                                        break
                            if name:
                                items.append({"name": name, "price": price})

            if not items:
                for val in data.values():
                    if isinstance(val, (dict, list)):
                        sub = self._find_menu_items(val, depth + 1)
                        if sub:
                            return sub

        elif isinstance(data, list):
            for item in data[:20]:
                if isinstance(item, (dict, list)):
                    sub = self._find_menu_items(item, depth + 1)
                    if sub:
                        return sub

        return items

    def _find_delivery_info(self, data, result: ScrapingResult, depth: int = 0):
        """Busca info de delivery recursivamente."""
        if depth > 4 or (result.delivery_fee is not None and result.estimated_delivery_time):
            return

        if isinstance(data, dict):
            for key in ("deliveryFee", "delivery_fee", "shippingFee", "shipping_fee"):
                if key in data and result.delivery_fee is None:
                    val = data[key]
                    if isinstance(val, (int, float)):
                        result.delivery_fee = round(val / 100, 2) if val > 500 else round(val, 2)
                    elif isinstance(val, str):
                        if "gratis" in val.lower() or "free" in val.lower():
                            result.delivery_fee = 0.0
                        else:
                            result.delivery_fee = self.parse_price(val)

            for key in ("eta", "deliveryTime", "delivery_time", "etaRange", "estimatedTime"):
                if key in data and not result.estimated_delivery_time:
                    val = data[key]
                    if isinstance(val, dict):
                        mn = val.get("min", val.get("minTime"))
                        mx = val.get("max", val.get("maxTime"))
                        if mn and mx:
                            result.estimated_delivery_time = f"{mn}-{mx} min"
                    elif isinstance(val, (int, float)):
                        result.estimated_delivery_time = f"{int(val)} min"
                    elif isinstance(val, str):
                        result.estimated_delivery_time = self.parse_time(val)

            for val in data.values():
                if isinstance(val, (dict, list)):
                    self._find_delivery_info(val, result, depth + 1)

    def _parse_intercepted_data(self, store: dict, result: ScrapingResult):
        """Parsea datos capturados de las respuestas de red."""
        for intercepted in self._intercepted_data:
            data = intercepted.get("data", {})
            menu_items = self._find_menu_items(data)
            if menu_items:
                self._match_products(menu_items, store, result)
                self._find_delivery_info(data, result)
                break

    def _match_products(self, menu_items: list, store: dict, result: ScrapingResult):
        """Matchea productos del menu con los productos objetivo."""
        target_products = store.get("products", [])

        for target in target_products:
            search_terms = [t.lower() for t in target.get("search_terms", [target["name"]])]
            max_price = target.get("max_price")
            candidates = []

            for item in menu_items:
                name = item.get("name", "")
                if name and any(term in name.lower() for term in search_terms):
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
                )
            else:
                result.add_product(
                    product_id=target["id"],
                    name=target["name"],
                    price=None,
                    available=False,
                )

    async def _extract_from_dom(self, store: dict, result: ScrapingResult):
        """Extrae datos del DOM como ultimo recurso."""
        target_products = store.get("products", [])

        for target in target_products:
            search_terms = [target["name"]] + target.get("search_terms", [])
            max_price = target.get("max_price")

            match = await self.page.evaluate("""
                (args) => {
                    const searchTerms = args.searchTerms;
                    const maxPrice = args.maxPrice;
                    const candidates = [];

                    for (const term of searchTerms) {
                        const lower = term.toLowerCase();
                        const allEls = document.querySelectorAll('h1,h2,h3,h4,h5,span,p,div,li,a');
                        for (const el of allEls) {
                            if (el.children.length > 2) continue;
                            const text = (el.innerText || '').trim();
                            if (!text || text.length > 120) continue;
                            if (text.toLowerCase().includes(lower)) {
                                let container = el;
                                let price = null;
                                for (let i = 0; i < 5; i++) {
                                    container = container.parentElement;
                                    if (!container) break;
                                    const priceMatch = container.innerText.match(
                                        /(?:MX)?\\$\\s*([\\d,]+(?:\\.\\d{1,2})?)/
                                    );
                                    if (priceMatch) {
                                        const p = parseFloat(priceMatch[1].replace(',', ''));
                                        if (p > 0 && p < 10000) { price = p; break; }
                                    }
                                }
                                if (maxPrice && price && price > maxPrice) continue;
                                candidates.push({ name: text.substring(0, 80), price: price });
                            }
                        }
                    }

                    if (candidates.length === 0) return null;
                    candidates.sort((a, b) => a.name.length - b.name.length);
                    return candidates[0];
                }
            """, {"searchTerms": search_terms, "maxPrice": max_price})

            if match:
                result.add_product(
                    product_id=target["id"],
                    name=match["name"],
                    price=round(match["price"], 2) if match["price"] else None,
                    available=match["price"] is not None,
                )
            else:
                if not any(p["product_id"] == target["id"] for p in result.products):
                    result.add_product(
                        product_id=target["id"],
                        name=target["name"],
                        price=None,
                        available=False,
                    )

    async def _extract_fees_and_time(self, result: ScrapingResult):
        """Extrae fees y tiempo de entrega del texto visible y datos interceptados."""
        # 1. Buscar en datos interceptados de red (API responses)
        if self._intercepted_data:
            for intercepted in self._intercepted_data:
                data = intercepted.get("data", {})
                self._find_delivery_info(data, result)
                if result.delivery_fee is not None and result.estimated_delivery_time:
                    break

        # 2. Buscar en texto visible del DOM
        try:
            visible_text = await self.page.evaluate("() => document.body.innerText")
        except Exception:
            return

        if result.delivery_fee is None:
            fee_patterns = [
                r"[Ee]nv[ií]o[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Dd]elivery[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Cc]osto de entrega[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Tt]arifa de env[ií]o[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
            ]
            for p in fee_patterns:
                match = re.search(p, visible_text)
                if match:
                    result.delivery_fee = self.parse_price(match.group(1))
                    break
            if result.delivery_fee is None:
                if re.search(r"[Ee]nv[ií]o[\s\n]*[Gg]ratis|[Ee]ntrega[\s\n]*[Gg]ratis", visible_text):
                    result.delivery_fee = 0.0

        # Service fee
        if result.service_fee is None:
            svc_patterns = [
                r"[Ss]ervicio[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Cc]omisi[oó]n[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Cc]argo por servicio[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
            ]
            for p in svc_patterns:
                match = re.search(p, visible_text)
                if match:
                    result.service_fee = self.parse_price(match.group(1))
                    break

        if result.estimated_delivery_time is None:
            match = re.search(r"(\d+\s*[-–]\s*\d+)\s*min", visible_text)
            if match:
                result.estimated_delivery_time = self.parse_time(match.group(0))
            else:
                match = re.search(r"(\d+)\s*min", visible_text)
                if match:
                    result.estimated_delivery_time = self.parse_time(match.group(0))

    async def _extract_discounts(self, result: ScrapingResult):
        """Extrae descuentos y promociones."""
        try:
            visible_text = await self.page.evaluate("() => document.body.innerText")
        except Exception:
            return

        patterns = [
            r"(\d+%\s*(?:de\s*)?(?:desc|off|descuento)[^\n]{0,40})",
            r"((?:2x1|3x2)[^\n]{0,40})",
            r"([Ee]nv[ií]o\s*[Gg]ratis[^\n]{0,30})",
            r"(\$\d+\s*de\s*descuento[^\n]{0,30})",
            r"([Cc]up[oó]n[^\n]{0,30})",
        ]

        for pattern in patterns:
            matches = re.findall(pattern, visible_text)
            for match in matches:
                clean = re.sub(r"\s+", " ", match).strip()
                if clean and 5 < len(clean) < 80 and clean not in result.active_discounts:
                    result.active_discounts.append(clean)
