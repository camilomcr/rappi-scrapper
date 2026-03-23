"""
BaseScraper: clase abstracta que define la interfaz comun para todos los scrapers.

Cada plataforma (Rappi, Uber Eats, DiDi Food) hereda de esta clase e implementa
los metodos abstractos con la logica especifica de cada sitio.
"""
import asyncio
import json
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Optional

from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from playwright_stealth import stealth_async

from config.settings import (
    HEADLESS,
    BROWSER_TYPE,
    LOCALE,
    TIMEZONE,
    GEOLOCATION,
    MIN_DELAY,
    MAX_DELAY,
    PAGE_LOAD_TIMEOUT,
    ACTION_TIMEOUT,
    MAX_RETRIES,
    RETRY_BACKOFF_BASE,
    RETRY_BACKOFF_MAX,
    SCREENSHOT_ON_ERROR,
    SCREENSHOT_ON_SUCCESS,
    SCREENSHOTS_DIR,
    RAW_DIR,
    TIMESTAMP_FORMAT,
)
from src.utils.anti_detection import (
    get_random_user_agent,
    get_randomized_viewport,
    get_random_delay,
)
from src.utils.logger import get_logger


class ScrapingResult:
    """Resultado estructurado de un scrape individual."""

    def __init__(self, platform: str, address: dict, store: dict):
        self.platform = platform
        self.address_id = address["id"]
        self.address = address["address"]
        self.zone = address["zone"]
        self.nse = address["nse"]
        self.store_id = store["id"]
        self.store_name = store["name"]
        self.timestamp = datetime.now().isoformat()
        self.products: list[dict] = []
        self.delivery_fee: Optional[float] = None
        self.service_fee: Optional[float] = None
        self.estimated_delivery_time: Optional[str] = None
        self.active_discounts: list[str] = []
        self.store_available: bool = True
        self.error: Optional[str] = None

    def add_product(
        self,
        product_id: str,
        name: str,
        price: Optional[float],
        available: bool = True,
        original_price: Optional[float] = None,
    ):
        """Agrega un producto encontrado al resultado."""
        self.products.append({
            "product_id": product_id,
            "name": name,
            "price": price,
            "original_price": original_price,
            "available": available,
        })

    def to_dict(self) -> dict:
        """Convierte el resultado a diccionario para serializacion."""
        total_price = None
        product_total = sum(p["price"] for p in self.products if p.get("price"))
        if product_total > 0:
            delivery = self.delivery_fee or 0
            service = self.service_fee or 0
            total_price = round(product_total + delivery + service, 2)

        return {
            "platform": self.platform,
            "address_id": self.address_id,
            "address": self.address,
            "zone": self.zone,
            "nse": self.nse,
            "store_id": self.store_id,
            "store_name": self.store_name,
            "timestamp": self.timestamp,
            "store_available": self.store_available,
            "products": self.products,
            "delivery_fee": self.delivery_fee,
            "service_fee": self.service_fee,
            "estimated_delivery_time": self.estimated_delivery_time,
            "active_discounts": self.active_discounts,
            "total_price": total_price,
            "error": self.error,
        }


class BaseScraper(ABC):
    """
    Clase abstracta base para scrapers de plataformas de delivery.

    Implementa:
    - Inicializacion de browser con stealth
    - Rate limiting con delays aleatorios
    - Retry logic con backoff exponencial
    - Screenshots en error/exito
    - Guardado de resultados en JSON
    - Logging estructurado

    Cada subclase debe implementar:
    - platform_name: nombre de la plataforma
    - base_url: URL base
    - set_location(): configurar direccion de entrega
    - search_store(): buscar restaurante/tienda
    - extract_store_data(): extraer datos de la tienda
    """

    platform_name: str = ""
    base_url: str = ""

    def __init__(self):
        self.logger = get_logger(f"scraper.{self.platform_name}")
        self._playwright = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.results: list[ScrapingResult] = []

    # --- Lifecycle ---

    async def setup(self):
        """Inicializa el browser con configuracion stealth."""
        self.logger.info(f"Iniciando browser para {self.platform_name}")
        self._playwright = await async_playwright().start()

        launcher = getattr(self._playwright, BROWSER_TYPE)
        self._browser = await launcher.launch(headless=HEADLESS)

        viewport = get_randomized_viewport()
        self._context = await self._browser.new_context(
            viewport=viewport,
            user_agent=get_random_user_agent(),
            locale=LOCALE,
            timezone_id=TIMEZONE,
            geolocation=GEOLOCATION,
            permissions=["geolocation"],
        )
        self._context.set_default_timeout(ACTION_TIMEOUT * 1000)
        self._context.set_default_navigation_timeout(PAGE_LOAD_TIMEOUT * 1000)

        self.page = await self._context.new_page()
        await stealth_async(self.page)

        self.logger.info(f"Browser listo (viewport: {viewport['width']}x{viewport['height']})")

    async def teardown(self):
        """Cierra el browser y limpia recursos."""
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self.logger.info(f"Browser cerrado para {self.platform_name}")

    # --- Abstract methods (cada plataforma implementa) ---

    @abstractmethod
    async def set_location(self, address: dict) -> bool:
        """
        Configura la direccion de entrega en la plataforma.
        Retorna True si la direccion fue aceptada.
        """
        ...

    @abstractmethod
    async def search_store(self, store: dict) -> Optional[str]:
        """
        Busca un restaurante/tienda en la plataforma.
        Retorna la URL de la tienda o None si no se encontro.
        """
        ...

    @abstractmethod
    async def extract_store_data(self, store: dict, result: ScrapingResult) -> ScrapingResult:
        """
        Extrae todos los datos de una tienda: productos, fees, tiempos, descuentos.
        Modifica y retorna el ScrapingResult con los datos recolectados.
        """
        ...

    # --- Core scraping flow ---

    async def scrape_store(self, address: dict, store: dict) -> ScrapingResult:
        """
        Flujo completo de scraping para un store en una direccion.
        Incluye retry logic con backoff exponencial.
        """
        result = ScrapingResult(self.platform_name, address, store)

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                self.logger.info(
                    f"[{address['id']}] {store['name']} - intento {attempt}/{MAX_RETRIES}"
                )

                # 1. Set location
                location_ok = await self.set_location(address)
                if not location_ok:
                    result.error = "No se pudo configurar la direccion"
                    result.store_available = False
                    if SCREENSHOT_ON_ERROR:
                        await self._take_screenshot(
                            f"error_location_{address['id']}_{store['id']}"
                        )
                    return result

                await self._random_delay()

                # 2. Search store
                store_url = await self.search_store(store)
                if not store_url:
                    result.error = f"Tienda '{store['name']}' no encontrada"
                    result.store_available = False
                    if SCREENSHOT_ON_ERROR:
                        await self._take_screenshot(
                            f"notfound_{address['id']}_{store['id']}"
                        )
                    return result

                await self._random_delay()

                # 3. Extract data
                result = await self.extract_store_data(store, result)

                if SCREENSHOT_ON_SUCCESS:
                    await self._take_screenshot(f"success_{address['id']}_{store['id']}")

                self.logger.info(
                    f"[{address['id']}] {store['name']} - OK "
                    f"({len(result.products)} productos, fee=${result.delivery_fee})"
                )
                return result

            except Exception as e:
                self.logger.warning(
                    f"[{address['id']}] {store['name']} - error intento {attempt}: {e}"
                )
                if SCREENSHOT_ON_ERROR:
                    await self._take_screenshot(
                        f"error_{address['id']}_{store['id']}_attempt{attempt}"
                    )

                if attempt < MAX_RETRIES:
                    backoff = min(
                        RETRY_BACKOFF_BASE ** attempt,
                        RETRY_BACKOFF_MAX,
                    )
                    self.logger.info(f"Esperando {backoff:.1f}s antes de reintentar...")
                    await asyncio.sleep(backoff)
                else:
                    result.error = f"Fallo despues de {MAX_RETRIES} intentos: {str(e)}"
                    result.store_available = False

        return result

    async def run(self, addresses: list[dict], stores: list[dict]) -> list[dict]:
        """
        Orquesta el scraping completo: todas las direcciones x todos los stores.
        Retorna lista de resultados como diccionarios.
        """
        self.logger.info(
            f"Iniciando scraping {self.platform_name}: "
            f"{len(addresses)} direcciones x {len(stores)} tiendas"
        )

        try:
            await self.setup()

            for address in addresses:
                for store in stores:
                    result = await self.scrape_store(address, store)
                    self.results.append(result)
                    await self._random_delay()

        finally:
            await self.teardown()

        results_dicts = [r.to_dict() for r in self.results]
        self._save_results(results_dicts)

        successful = sum(1 for r in self.results if r.error is None)
        self.logger.info(
            f"Scraping {self.platform_name} completado: "
            f"{successful}/{len(self.results)} exitosos"
        )

        return results_dicts

    # --- Helpers ---

    async def _random_delay(self):
        """Espera un tiempo aleatorio entre acciones (rate limiting)."""
        delay = get_random_delay(MIN_DELAY, MAX_DELAY)
        await asyncio.sleep(delay)

    async def _take_screenshot(self, name: str):
        """Captura screenshot de la pagina actual."""
        if not self.page:
            return
        try:
            SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime(TIMESTAMP_FORMAT)
            path = SCREENSHOTS_DIR / f"{self.platform_name}_{name}_{timestamp}.png"
            await self.page.screenshot(path=str(path), full_page=False)
            self.logger.debug(f"Screenshot guardado: {path.name}")
        except Exception as e:
            self.logger.debug(f"No se pudo tomar screenshot: {e}")

    def _save_results(self, results: list[dict]):
        """Guarda los resultados en JSON."""
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime(TIMESTAMP_FORMAT)
        filepath = RAW_DIR / f"{self.platform_name}_{timestamp}.json"

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)

        self.logger.info(f"Resultados guardados: {filepath.name} ({len(results)} registros)")

    async def safe_text(self, selector: str, default: str = "") -> str:
        """Extrae texto de un selector de forma segura."""
        try:
            el = self.page.locator(selector).first
            await el.wait_for(state="visible", timeout=ACTION_TIMEOUT * 1000)
            return (await el.text_content() or default).strip()
        except Exception:
            return default

    async def safe_texts(self, selector: str) -> list[str]:
        """Extrae texto de multiples elementos que matchean un selector."""
        try:
            elements = self.page.locator(selector)
            count = await elements.count()
            texts = []
            for i in range(count):
                text = await elements.nth(i).text_content()
                if text and text.strip():
                    texts.append(text.strip())
            return texts
        except Exception:
            return []

    @staticmethod
    def parse_price(text: str) -> Optional[float]:
        """
        Parsea un string de precio a float.
        Maneja formatos: $99.00, $1,234.56, MXN 99, etc.
        """
        if not text:
            return None
        import re
        cleaned = re.sub(r"[^\d.,]", "", text)
        cleaned = cleaned.replace(",", "")
        try:
            return round(float(cleaned), 2)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def parse_time(text: str) -> Optional[str]:
        """
        Normaliza un string de tiempo de entrega.
        Ej: '25-35 min', '30 min', '20-30 minutos' -> retorna el string limpio.
        """
        if not text:
            return None
        import re
        match = re.search(r"(\d+\s*[-–]\s*\d+|\d+)\s*min", text, re.IGNORECASE)
        if match:
            return match.group(0).strip()
        return text.strip()
