"""
Scraper para Rappi Mexico (rappi.com.mx).

Estrategia de extraccion (en orden de prioridad):
1. __NEXT_DATA__ JSON embebido en el HTML (Next.js hydration) — datos mas completos
2. JSON-LD <script type="application/ld+json"> — datos estructurados de menu
3. Selectores CSS semanticos — fallback para fees y tiempos

Rappi usa:
- Next.js (React SSR) con styled-components (clases CSS dinamicas)
- Cloudflare como CDN/WAF
- Modal para seleccion de direccion
- URLs: /restaurantes/{store_id}-{slug} para paginas de tienda
"""

import asyncio
import json
import re
from typing import Optional

from config.settings import ACTION_TIMEOUT, PLATFORMS
from src.scrapers.base import BaseScraper, ScrapingResult


# Mapeo de tiendas conocidas a sus IDs/slugs en Rappi
STORE_BRAND_SLUGS = {
    "mcdonalds": {"brand_path": "706-mcdonalds", "search_name": "McDonald's"},
    "burger_king": {"brand_path": "720-burger-king", "search_name": "Burger King"},
    "starbucks": {"brand_path": "900060227-starbucks", "search_name": "Starbucks"},
}


class RappiScraper(BaseScraper):
    """Scraper concreto para Rappi Mexico."""

    platform_name = "rappi"
    base_url = PLATFORMS["rappi"]["base_url"]

    def __init__(self):
        super().__init__()
        self._location_set = False
        self._current_address_id = None
        self._current_lat = 19.4326
        self._current_lng = -99.1332

    # --- Implementacion de metodos abstractos ---

    async def set_location(self, address: dict) -> bool:
        """
        Configura la direccion de entrega en Rappi.
        Siempre navega al homepage y reconfirma la direccion para garantizar
        que la tienda devuelta sea la sucursal mas cercana a la ubicacion.
        """
        # Si ya estamos en esta direccion, no repetir
        if self._location_set and self._current_address_id == address["id"]:
            self.logger.debug(f"Direccion {address['id']} ya configurada, reutilizando")
            return True

        self.logger.info(f"Configurando direccion: {address['address'][:60]}...")

        # Guardar coordenadas para uso en busquedas
        self._current_lat = address["lat"]
        self._current_lng = address["lng"]

        # Actualizar geolocalizacion del contexto del browser
        await self._context.set_geolocation({
            "latitude": address["lat"],
            "longitude": address["lng"],
        })

        # Setear cookie de ubicacion para que Rappi la use al navegar
        try:
            loc_cookie = json.dumps({
                "lat": address["lat"],
                "lng": address["lng"],
                "address": address["address"],
            }, ensure_ascii=False)
            await self._context.add_cookies([
                {
                    "name": "rappi.address",
                    "value": loc_cookie,
                    "domain": ".rappi.com.mx",
                    "path": "/",
                },
                {
                    "name": "rappi.lat",
                    "value": str(address["lat"]),
                    "domain": ".rappi.com.mx",
                    "path": "/",
                },
                {
                    "name": "rappi.lng",
                    "value": str(address["lng"]),
                    "domain": ".rappi.com.mx",
                    "path": "/",
                },
            ])
        except Exception as e:
            self.logger.debug(f"No se pudieron setear cookies de ubicacion: {e}")

        # Si ya hay una sesion activa, limpiar cookies para forzar nueva ubicacion
        if self._location_set:
            try:
                await self._context.clear_cookies()
                # Re-setear solo la cookie de ubicacion nueva
                loc_cookie = json.dumps({
                    "lat": address["lat"],
                    "lng": address["lng"],
                })
                await self._context.add_cookies([{
                    "name": "address",
                    "value": loc_cookie,
                    "domain": ".rappi.com.mx",
                    "path": "/",
                }])
            except Exception:
                pass
            self._location_set = False

        # Navegar al homepage
        await self.page.goto(self.base_url, wait_until="domcontentloaded")
        await self._random_delay()

        # Intentar cerrar popups/banners iniciales
        await self._dismiss_popups()

        # Intentar configurar direccion via modal
        location_ok = await self._set_address_via_modal(address)

        if location_ok:
            self._location_set = True
            self._current_address_id = address["id"]
            self.logger.info(f"Direccion configurada exitosamente para address_id={address['id']}")
        else:
            # Fallback: usar geolocalizacion ya seteada en el context
            self.logger.warning(
                "No se pudo configurar direccion via modal, usando geolocalizacion del browser"
            )
            self._location_set = True
            self._current_address_id = address["id"]
            location_ok = True

        return location_ok

    async def search_store(self, store: dict) -> Optional[str]:
        """
        Busca un restaurante/tienda en Rappi.
        Prioriza busqueda por texto (location-aware) sobre la pagina de marca.
        Retorna la URL de la tienda especifica o None.
        """
        store_id = store["id"]
        brand_info = STORE_BRAND_SLUGS.get(store_id, {})
        search_name = brand_info.get("search_name", store["name"])

        # Estrategia 1: busqueda por texto (respeta la ubicacion de la sesion)
        store_url = await self._search_store_by_query(search_name)
        if store_url:
            return store_url

        # Estrategia 2: URL directa de la marca como fallback
        brand_path = brand_info.get("brand_path")
        if brand_path:
            store_url = await self._find_store_from_brand_page(brand_path)
            if store_url:
                return store_url

        self.logger.warning(f"Tienda '{store['name']}' no encontrada en Rappi")
        return None

    async def extract_store_data(self, store: dict, result: ScrapingResult) -> ScrapingResult:
        """
        Extrae datos de la pagina de una tienda en Rappi.
        Prioridad: __NEXT_DATA__ > JSON-LD > CSS selectors.
        """
        # Intentar extraer de __NEXT_DATA__ (Next.js hydration data)
        next_data = await self._extract_next_data()
        if next_data:
            self._parse_next_data(next_data, store, result)

        # Intentar extraer de JSON-LD
        if not result.products:
            json_ld = await self._extract_json_ld()
            if json_ld:
                self._parse_json_ld(json_ld, store, result)

        # Fallback: extraer productos directamente del DOM
        products_with_price = [p for p in result.products if p.get("price")]
        if len(products_with_price) < len(store.get("products", [])):
            self.logger.debug("Intentando extraccion de precios desde DOM...")
            await self._enrich_prices_from_dom(store, result)

        # Extraer fees y tiempo de entrega desde el DOM
        await self._extract_fees_and_time(result)

        # Extraer descuentos visibles
        await self._extract_discounts(result)

        return result

    # --- Location helpers ---

    async def _dismiss_popups(self):
        """Cierra popups, banners de cookies, y modales iniciales."""
        dismiss_selectors = [
            "button:has-text('Aceptar')",
            "button:has-text('Entendido')",
            "button:has-text('Cerrar')",
            "[aria-label='close']",
            "[aria-label='Cerrar']",
            "button:has-text('No, gracias')",
        ]
        for selector in dismiss_selectors:
            try:
                btn = self.page.locator(selector).first
                if await btn.is_visible(timeout=2000):
                    await btn.click()
                    await asyncio.sleep(0.5)
            except Exception:
                continue

    async def _set_address_via_modal(self, address: dict) -> bool:
        """Configura la direccion usando el modal de Rappi."""
        try:
            # Buscar el input/boton de direccion en el header
            address_trigger_selectors = [
                "input[placeholder*='recibir']",
                "input[placeholder*='direcci']",
                "input[placeholder*='Donde']",
                "[data-testid='address-input']",
                "button:has-text('direccion')",
                "[grid-area='address']",
            ]

            trigger = None
            for selector in address_trigger_selectors:
                try:
                    el = self.page.locator(selector).first
                    if await el.is_visible(timeout=3000):
                        trigger = el
                        break
                except Exception:
                    continue

            if not trigger:
                # Intentar click en el area del header donde esta la direccion
                header_address = self.page.locator(
                    "header >> text=/ubicaci|direcci|recibir/i"
                ).first
                if await header_address.is_visible(timeout=3000):
                    trigger = header_address

            if not trigger:
                self.logger.warning("No se encontro el trigger de direccion")
                return False

            await trigger.click()
            await asyncio.sleep(1)

            # Buscar el input de direccion en el modal
            address_input = None
            input_selectors = [
                "input[placeholder*='direcci']",
                "input[placeholder*='recibir']",
                "input[placeholder*='Busca']",
                "input[placeholder*='Donde']",
                "input[type='text']",
            ]
            for selector in input_selectors:
                try:
                    el = self.page.locator(selector).first
                    if await el.is_visible(timeout=3000):
                        address_input = el
                        break
                except Exception:
                    continue

            if not address_input:
                self.logger.warning("No se encontro input de direccion en modal")
                return False

            # Limpiar y escribir la direccion
            await address_input.click()
            await address_input.fill("")
            await asyncio.sleep(0.3)

            # Escribir la direccion simulando tipeo humano
            addr_text = address["address"].split(",")[0]  # Solo la calle principal
            await address_input.type(addr_text, delay=50)
            await asyncio.sleep(2)  # Esperar sugerencias de autocompletado

            # Seleccionar la primera sugerencia
            suggestion_selectors = [
                "[data-testid='address-suggestion']",
                "li:has-text('{}')",
                "div[role='option']",
                "ul > li",
                "[class*='suggestion']",
                "[class*='autocomplete'] li",
                "[class*='result'] >> nth=0",
            ]

            for selector in suggestion_selectors:
                try:
                    formatted = selector.format(addr_text[:20])
                    suggestion = self.page.locator(formatted).first
                    if await suggestion.is_visible(timeout=3000):
                        await suggestion.click()
                        await asyncio.sleep(1)

                        # Confirmar direccion si hay boton
                        confirm_btns = [
                            "button:has-text('Confirmar')",
                            "button:has-text('Guardar')",
                            "button:has-text('Continuar')",
                            "button:has-text('Listo')",
                        ]
                        for btn_sel in confirm_btns:
                            try:
                                btn = self.page.locator(btn_sel).first
                                if await btn.is_visible(timeout=2000):
                                    await btn.click()
                                    await asyncio.sleep(1)
                                    break
                            except Exception:
                                continue

                        self.logger.info("Direccion configurada via modal")
                        return True
                except Exception:
                    continue

            self.logger.warning("No se pudo seleccionar sugerencia de direccion")
            return False

        except Exception as e:
            self.logger.warning(f"Error configurando direccion via modal: {e}")
            return False

    # --- Store search helpers ---

    async def _search_store_by_query(self, search_name: str) -> Optional[str]:
        """Busca una tienda usando la barra de busqueda de Rappi."""
        try:
            # Incluir lat/lng en el query para forzar busqueda por ubicacion
            lat = self._current_lat
            lng = self._current_lng
            search_url = (
                f"{self.base_url}/search?store_type=all&query={search_name}"
                f"&lat={lat}&lng={lng}"
            )
            self.logger.debug(f"Buscando: {search_url}")
            await self.page.goto(search_url, wait_until="domcontentloaded")
            await asyncio.sleep(3)  # Esperar resultados SPA

            # Buscar links a restaurantes en los resultados
            # Collect multiple results to pick the closest (first is usually closest)
            # Escape single quotes in search name for CSS selector
            safe_name = search_name.replace("'", "\\'")
            store_links = self.page.locator(
                f"a[href*='/restaurantes/']:has-text('{safe_name}')"
            )

            try:
                count = await store_links.count()
                if count > 0:
                    href = await store_links.first.get_attribute("href")
                    if href:
                        full_url = href if href.startswith("http") else f"{self.base_url}{href}"
                        self.logger.info(
                            f"Tienda encontrada via busqueda ({count} resultados): {full_url}"
                        )
                        await self.page.goto(full_url, wait_until="domcontentloaded")
                        await asyncio.sleep(2)
                        return full_url
            except Exception:
                pass

            # Fallback: buscar cualquier link a restaurante con ID numerico
            all_store_links = self.page.locator(
                "a[href*='/restaurantes/']"
            )
            try:
                count = await all_store_links.count()
                for i in range(min(count, 10)):
                    href = await all_store_links.nth(i).get_attribute("href")
                    if href and re.search(r"/restaurantes/\d+", href):
                        # Verify the link text contains part of the store name
                        text = await all_store_links.nth(i).inner_text()
                        name_parts = search_name.lower().replace("'", "").split()
                        if any(part in text.lower() for part in name_parts):
                            full_url = href if href.startswith("http") else f"{self.base_url}{href}"
                            self.logger.info(f"Tienda encontrada (fallback #{i+1}): {full_url}")
                            await self.page.goto(full_url, wait_until="domcontentloaded")
                            await asyncio.sleep(2)
                            return full_url
            except Exception:
                pass

            # Fallback: buscar en tiendas (para Oxxo, etc.)
            store_link_tiendas = self.page.locator(
                f"a[href*='/tiendas/']:has-text('{search_name}')"
            ).first
            try:
                if await store_link_tiendas.is_visible(timeout=3000):
                    href = await store_link_tiendas.get_attribute("href")
                    if href:
                        full_url = href if href.startswith("http") else f"{self.base_url}{href}"
                        self.logger.info(f"Tienda encontrada en /tiendas/: {full_url}")
                        await self.page.goto(full_url, wait_until="domcontentloaded")
                        await asyncio.sleep(2)
                        return full_url
            except Exception:
                pass

        except Exception as e:
            self.logger.debug(f"Error en busqueda: {e}")

        return None

    async def _find_store_from_brand_page(self, brand_path: str) -> Optional[str]:
        """Navega a la pagina de marca y encuentra la sucursal mas cercana."""
        try:
            brand_url = f"{self.base_url}/restaurantes/delivery/{brand_path}"
            self.logger.debug(f"Navegando a pagina de marca: {brand_url}")
            await self.page.goto(brand_url, wait_until="domcontentloaded")
            await asyncio.sleep(3)

            # En la pagina de marca, buscar la primera sucursal disponible
            location_link = self.page.locator(
                "a[href*='/restaurantes/'][href*='-']"
            ).first

            try:
                if await location_link.is_visible(timeout=5000):
                    href = await location_link.get_attribute("href")
                    if href and re.search(r"/restaurantes/\d+", href):
                        full_url = href if href.startswith("http") else f"{self.base_url}{href}"
                        self.logger.info(f"Sucursal encontrada via marca: {full_url}")
                        await self.page.goto(full_url, wait_until="domcontentloaded")
                        await asyncio.sleep(2)
                        return full_url
            except Exception:
                pass

        except Exception as e:
            self.logger.debug(f"Error en pagina de marca: {e}")

        return None

    # --- Data extraction helpers ---

    async def _extract_next_data(self) -> Optional[dict]:
        """Extrae el JSON de __NEXT_DATA__ embebido por Next.js."""
        try:
            script = await self.page.evaluate("""
                () => {
                    const el = document.getElementById('__NEXT_DATA__');
                    return el ? el.textContent : null;
                }
            """)
            if script:
                data = json.loads(script)
                self.logger.debug("__NEXT_DATA__ extraido exitosamente")
                return data
        except Exception as e:
            self.logger.debug(f"No se pudo extraer __NEXT_DATA__: {e}")
        return None

    async def _extract_json_ld(self) -> Optional[list]:
        """Extrae todos los bloques JSON-LD de la pagina."""
        try:
            scripts = await self.page.evaluate("""
                () => {
                    const elements = document.querySelectorAll('script[type="application/ld+json"]');
                    return Array.from(elements).map(el => el.textContent);
                }
            """)
            if scripts:
                parsed = []
                for s in scripts:
                    try:
                        parsed.append(json.loads(s))
                    except json.JSONDecodeError:
                        continue
                if parsed:
                    self.logger.debug(f"JSON-LD extraido: {len(parsed)} bloques")
                    return parsed
        except Exception as e:
            self.logger.debug(f"No se pudo extraer JSON-LD: {e}")
        return None

    def _parse_next_data(self, next_data: dict, store: dict, result: ScrapingResult):
        """Parsea __NEXT_DATA__ para extraer productos, fees y tiempos."""
        try:
            props = next_data.get("props", {}).get("pageProps", {})

            # Buscar datos del store en diferentes ubicaciones del JSON
            store_data = props.get("store", props.get("storeData", {}))
            if isinstance(store_data, dict):
                # Delivery time
                delivery_time = store_data.get("delivery_time", store_data.get("eta"))
                if delivery_time:
                    result.estimated_delivery_time = self.parse_time(str(delivery_time))

                # Delivery fee
                fee = store_data.get("delivery_fee", store_data.get("shipping_charges"))
                if fee is not None:
                    result.delivery_fee = self.parse_price(str(fee))

                # Service fee
                service = store_data.get("service_fee", store_data.get("service_charge"))
                if service is not None:
                    result.service_fee = self.parse_price(str(service))

            # Buscar productos en el menu
            menu_data = self._find_menu_in_dict(props)
            if menu_data:
                self._extract_products_from_menu(menu_data, store, result)

        except Exception as e:
            self.logger.debug(f"Error parseando __NEXT_DATA__: {e}")

    def _find_menu_in_dict(self, data: dict, depth: int = 0) -> Optional[list]:
        """Busca recursivamente la lista de productos/menu en un dict anidado."""
        if depth > 5:
            return None

        if isinstance(data, dict):
            # Buscar claves que indiquen menu/productos
            for key in ("menu", "products", "items", "corridors", "aisles", "categories"):
                if key in data:
                    value = data[key]
                    if isinstance(value, list) and len(value) > 0:
                        return value
                    if isinstance(value, dict):
                        result = self._find_menu_in_dict(value, depth + 1)
                        if result:
                            return result

            # Buscar en todos los valores
            for value in data.values():
                if isinstance(value, (dict, list)):
                    result = self._find_menu_in_dict(
                        value if isinstance(value, dict) else {"_list": value},
                        depth + 1,
                    )
                    if result:
                        return result

        elif isinstance(data, list):
            # Si es una lista con items que parecen productos
            if len(data) > 0 and isinstance(data[0], dict):
                first = data[0]
                if any(k in first for k in ("name", "price", "product_name", "real_price")):
                    return data
            # Buscar dentro de sublistas/dicts
            for item in data[:5]:  # Limitar busqueda
                if isinstance(item, dict):
                    result = self._find_menu_in_dict(item, depth + 1)
                    if result:
                        return result

        return None

    def _extract_products_from_menu(
        self, menu_items: list, store: dict, result: ScrapingResult
    ):
        """
        Extrae productos del menu que matcheen con los productos buscados.
        Prefiere items con nombre mas corto (individual > combo) y respeta max_price.
        """
        target_products = store.get("products", [])
        if not target_products:
            return

        for target in target_products:
            search_terms = [t.lower() for t in target.get("search_terms", [target["name"]])]
            max_price = target.get("max_price")
            candidates = []

            for item in menu_items:
                item_name = ""
                item_price = None
                original_price = None

                for name_key in ("name", "product_name", "description", "title"):
                    if name_key in item and item[name_key]:
                        item_name = str(item[name_key])
                        break

                for price_key in ("price", "real_price", "unit_price", "sale_price"):
                    if price_key in item and item[price_key] is not None:
                        item_price = self.parse_price(str(item[price_key]))
                        if item_price:
                            break

                for orig_key in ("original_price", "master_price", "fake_price"):
                    if orig_key in item and item[orig_key] is not None:
                        original_price = self.parse_price(str(item[orig_key]))
                        break

                if item_name and any(term in item_name.lower() for term in search_terms):
                    if max_price and item_price and item_price > max_price:
                        continue
                    candidates.append({
                        "name": item_name,
                        "price": item_price,
                        "original_price": original_price,
                    })

                # Buscar en sub-items (categorias anidadas)
                sub_items = item.get("products", item.get("items", item.get("children", [])))
                if isinstance(sub_items, list):
                    for sub in sub_items:
                        sub_name = sub.get("name", sub.get("product_name", ""))
                        if sub_name and any(term in sub_name.lower() for term in search_terms):
                            sub_price = None
                            for pk in ("price", "real_price", "unit_price"):
                                if pk in sub and sub[pk] is not None:
                                    sub_price = self.parse_price(str(sub[pk]))
                                    if sub_price:
                                        break
                            if max_price and sub_price and sub_price > max_price:
                                continue
                            sub_orig = None
                            for ok in ("original_price", "master_price"):
                                if ok in sub and sub[ok] is not None:
                                    sub_orig = self.parse_price(str(sub[ok]))
                                    break
                            candidates.append({
                                "name": sub_name,
                                "price": sub_price,
                                "original_price": sub_orig,
                            })

            if candidates:
                best = min(candidates, key=lambda c: len(c["name"]))
                result.add_product(
                    product_id=target["id"],
                    name=best["name"],
                    price=best["price"],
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

    def _parse_json_ld(self, json_ld_list: list, store: dict, result: ScrapingResult):
        """Parsea JSON-LD para extraer datos del menu."""
        for data in json_ld_list:
            ld_type = data.get("@type", "")

            if ld_type == "Restaurant" or "hasMenu" in data:
                menu = data.get("hasMenu", {})
                sections = menu.get("hasMenuSection", [])
                if isinstance(sections, list):
                    all_items = []
                    for section in sections:
                        items = section.get("hasMenuItem", [])
                        if isinstance(items, list):
                            for item in items:
                                all_items.append({
                                    "name": item.get("name", ""),
                                    "price": (
                                        item.get("offers", {}).get("price")
                                        if isinstance(item.get("offers"), dict)
                                        else None
                                    ),
                                })
                    if all_items:
                        self._extract_products_from_menu(all_items, store, result)

    async def _extract_fees_and_time(self, result: ScrapingResult):
        """Extrae delivery fee, service fee y tiempo de entrega del DOM."""
        page_text = await self.page.content()

        # Delivery fee desde el DOM
        if result.delivery_fee is None:
            fee_patterns = [
                r"[Ee]nv[ií]o[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Dd]elivery\s*[Ff]ee[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Cc]osto de env[ií]o[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
            ]
            for pattern in fee_patterns:
                match = re.search(pattern, page_text)
                if match:
                    result.delivery_fee = self.parse_price(match.group(1))
                    break

            # Check for free delivery (puede haber newlines entre palabras)
            if result.delivery_fee is None:
                if re.search(r"[Ee]nv[ií]o[\s\n]*[Gg]ratis", page_text):
                    result.delivery_fee = 0.0
                elif re.search(r"[Gg]ratis", page_text) and re.search(r"[Ee]nv[ií]o", page_text):
                    result.delivery_fee = 0.0

        # Service fee — buscar en HTML y en texto visible
        if result.service_fee is None:
            service_patterns = [
                r"[Ss]ervicio[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Tt]arifa de servicio[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Ss]ervice\s*[Ff]ee[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Cc]omisi[oó]n[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
                r"[Cc]argo por servicio[:\s]*\$\s*([\d,]+(?:\.\d{2})?)",
            ]
            for pattern in service_patterns:
                match = re.search(pattern, page_text)
                if match:
                    result.service_fee = self.parse_price(match.group(1))
                    break

            # Buscar en texto visible del DOM (a veces no esta en el HTML raw)
            if result.service_fee is None:
                try:
                    visible_text = await self.page.evaluate("() => document.body.innerText")
                    for pattern in service_patterns:
                        match = re.search(pattern, visible_text)
                        if match:
                            result.service_fee = self.parse_price(match.group(1))
                            break
                except Exception:
                    pass

        # Tiempo estimado de entrega
        if result.estimated_delivery_time is None:
            time_patterns = [
                r"(\d+\s*[-–]\s*\d+)\s*min",
                r"(\d+)\s*min",
            ]
            # Buscar en elementos visibles del header/info del store
            time_text = await self.safe_text(
                ":is(span, div, p):has-text(/\\d+.*min/i)", ""
            )
            if time_text:
                result.estimated_delivery_time = self.parse_time(time_text)
            else:
                for pattern in time_patterns:
                    match = re.search(pattern, page_text)
                    if match:
                        result.estimated_delivery_time = self.parse_time(match.group(0))
                        break

    async def _extract_discounts(self, result: ScrapingResult):
        """Extrae descuentos y promociones visibles."""
        # Extraer solo texto visible, no HTML crudo
        try:
            visible_text = await self.page.evaluate("() => document.body.innerText")
        except Exception:
            visible_text = ""

        discount_patterns = [
            r"(\d+%\s*(?:de\s*)?(?:desc|off|descuento)[^\n]{0,40})",
            r"((?:2x1|3x2)[^\n]{0,40})",
            r"([Ee]ntrega\s*[Gg]ratis[^\n]{0,40})",
            r"(\$\d+\s*de\s*descuento[^\n]{0,40})",
            r"([Cc]upo[nó]n[:\s]*[^\n]{0,40})",
            r"([Ee]nv[ií]o\s*[Gg]ratis[^\n]{0,40})",
        ]

        for pattern in discount_patterns:
            matches = re.findall(pattern, visible_text)
            for match in matches:
                # Limpiar: quitar newlines multiples, espacios extra
                clean = re.sub(r"\s+", " ", match).strip()
                if clean and 5 < len(clean) < 80 and clean not in result.active_discounts:
                    result.active_discounts.append(clean)

        # Buscar banners de promo
        promo_selectors = [
            "[class*='promo']",
            "[class*='discount']",
            "[class*='banner'] >> text=/descuento|gratis|off|promo/i",
        ]
        for selector in promo_selectors:
            texts = await self.safe_texts(selector)
            for text in texts:
                clean = text.strip()[:100]
                if clean and clean not in result.active_discounts:
                    result.active_discounts.append(clean)

    async def _enrich_prices_from_dom(self, store: dict, result: ScrapingResult):
        """
        Busca precios faltantes directamente en el DOM.
        Para productos ya encontrados pero sin precio.
        Usa JavaScript para buscar en el DOM de forma mas robusta.
        """
        for product in result.products:
            if product["price"] is not None:
                continue

            name = product["name"]
            search_terms = [name]
            for target in store.get("products", []):
                if target["id"] == product["product_id"]:
                    search_terms.extend(target.get("search_terms", []))
                    break

            # Usar JavaScript para buscar el precio cerca del nombre del producto
            price = await self.page.evaluate("""
                (searchTerms) => {
                    const allElements = document.querySelectorAll('*');
                    for (const term of searchTerms) {
                        const lower = term.toLowerCase();
                        for (const el of allElements) {
                            const text = el.textContent || '';
                            if (text.toLowerCase().includes(lower) && el.children.length < 5) {
                                // Buscar precio en el mismo contenedor o padre cercano
                                let container = el;
                                for (let i = 0; i < 5; i++) {
                                    container = container.parentElement;
                                    if (!container) break;
                                    const priceMatch = container.textContent.match(
                                        /\\$\\s*([\\d,]+(?:\\.\\d{1,2})?)/
                                    );
                                    if (priceMatch) {
                                        const priceStr = priceMatch[1].replace(',', '');
                                        const price = parseFloat(priceStr);
                                        if (price > 0 && price < 10000) return price;
                                    }
                                }
                            }
                        }
                    }
                    return null;
                }
            """, search_terms)

            if price:
                product["price"] = round(price, 2)
                self.logger.info(f"Precio DOM para '{name}': ${price}")

