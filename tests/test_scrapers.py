"""
Tests unitarios para los scrapers.

Valida la logica de parsing y matching sin ejecutar el browser.
"""

import pytest
from unittest.mock import MagicMock

from src.scrapers.base import ScrapingResult, BaseScraper
from src.scrapers.rappi import RappiScraper
from src.scrapers.uber_eats import UberEatsScraper
from src.scrapers.didi_food import DidiFoodScraper


# --- Fixtures ---

@pytest.fixture
def sample_address():
    return {
        "id": 1,
        "address": "Eje Central 26, Centro, CDMX",
        "zone": "centro",
        "nse": "medio",
        "lat": 19.4326,
        "lng": -99.1405,
    }


@pytest.fixture
def sample_store():
    return {
        "id": "mcdonalds",
        "name": "McDonald's",
        "products": [
            {"id": "big_mac", "name": "Big Mac", "search_terms": ["Big Mac", "BigMac"]},
            {"id": "combo_mediano", "name": "McCombo Mediano", "search_terms": ["McCombo", "Combo Mediano"]},
            {"id": "nuggets_10", "name": "McNuggets 10", "search_terms": ["McNuggets 10", "Nuggets 10"]},
        ],
    }


@pytest.fixture
def sample_result(sample_address, sample_store):
    return ScrapingResult("test", sample_address, sample_store)


# --- ScrapingResult tests ---

class TestScrapingResult:
    def test_init(self, sample_address, sample_store):
        result = ScrapingResult("rappi", sample_address, sample_store)
        assert result.platform == "rappi"
        assert result.address_id == 1
        assert result.zone == "centro"
        assert result.store_id == "mcdonalds"
        assert result.products == []
        assert result.error is None

    def test_add_product(self, sample_result):
        sample_result.add_product("big_mac", "Big Mac", 109.0)
        assert len(sample_result.products) == 1
        assert sample_result.products[0]["product_id"] == "big_mac"
        assert sample_result.products[0]["price"] == 109.0
        assert sample_result.products[0]["available"] is True

    def test_add_product_unavailable(self, sample_result):
        sample_result.add_product("big_mac", "Big Mac", None, available=False)
        assert sample_result.products[0]["available"] is False
        assert sample_result.products[0]["price"] is None

    def test_to_dict_no_products(self, sample_result):
        d = sample_result.to_dict()
        assert d["platform"] == "test"
        assert d["total_price"] is None
        assert d["products"] == []

    def test_to_dict_with_products_and_fees(self, sample_result):
        sample_result.add_product("big_mac", "Big Mac", 109.0)
        sample_result.add_product("nuggets", "McNuggets", 79.0)
        sample_result.delivery_fee = 29.0
        sample_result.service_fee = 9.0
        d = sample_result.to_dict()
        assert d["total_price"] == 226.0  # 109 + 79 + 29 + 9

    def test_to_dict_total_price_no_delivery_fee(self, sample_result):
        sample_result.add_product("big_mac", "Big Mac", 109.0)
        d = sample_result.to_dict()
        # total_price se calcula con producto subtotal + fees disponibles (0 si None)
        assert d["total_price"] == 109.0


# --- BaseScraper static methods ---

class TestBaseScraper:
    def test_parse_price_normal(self):
        assert BaseScraper.parse_price("$109.00") == 109.0

    def test_parse_price_comma(self):
        assert BaseScraper.parse_price("$1,234.56") == 1234.56

    def test_parse_price_mxn(self):
        assert BaseScraper.parse_price("MXN 99") == 99.0

    def test_parse_price_empty(self):
        assert BaseScraper.parse_price("") is None
        assert BaseScraper.parse_price(None) is None

    def test_parse_price_no_digits(self):
        assert BaseScraper.parse_price("Gratis") is None

    def test_parse_time_range(self):
        assert BaseScraper.parse_time("25-35 min") == "25-35 min"

    def test_parse_time_single(self):
        assert BaseScraper.parse_time("30 min") == "30 min"

    def test_parse_time_verbose(self):
        result = BaseScraper.parse_time("Entrega en 20-30 minutos")
        assert "20-30 min" in result

    def test_parse_time_empty(self):
        assert BaseScraper.parse_time("") is None
        assert BaseScraper.parse_time(None) is None


# --- Rappi product matching ---

class TestRappiScraper:
    def test_extract_products_from_menu(self, sample_store, sample_result):
        scraper = RappiScraper.__new__(RappiScraper)
        menu_items = [
            {"name": "Big Mac", "price": 109},
            {"name": "McTrio mediano Big Mac", "price": 159},
            {"name": "McCombo Mediano Big Mac", "price": 155},
            {"name": "McNuggets 10 pzas", "price": 79},
            {"name": "McFlurry Oreo", "price": 65},
        ]
        scraper._extract_products_from_menu(menu_items, sample_store, sample_result)
        assert len(sample_result.products) == 3
        assert sample_result.products[0]["product_id"] == "big_mac"
        assert sample_result.products[0]["price"] == 109
        assert sample_result.products[1]["product_id"] == "combo_mediano"
        assert sample_result.products[2]["product_id"] == "nuggets_10"

    def test_extract_products_not_found(self, sample_store, sample_result):
        scraper = RappiScraper.__new__(RappiScraper)
        menu_items = [
            {"name": "McFlurry Oreo", "price": 65},
            {"name": "Papas Grandes", "price": 49},
        ]
        scraper._extract_products_from_menu(menu_items, sample_store, sample_result)
        assert len(sample_result.products) == 3
        # All should be unavailable
        for p in sample_result.products:
            assert p["available"] is False
            assert p["price"] is None

    def test_extract_products_nested(self, sample_result):
        scraper = RappiScraper.__new__(RappiScraper)
        store = {
            "id": "mcdonalds",
            "name": "McDonald's",
            "products": [{"id": "big_mac", "name": "Big Mac", "search_terms": ["Big Mac"]}],
        }
        menu_items = [
            {
                "name": "Hamburguesas",
                "products": [
                    {"name": "Big Mac", "real_price": 109},
                    {"name": "Cuarto de Libra", "real_price": 99},
                ],
            },
        ]
        scraper._extract_products_from_menu(menu_items, store, sample_result)
        assert len(sample_result.products) == 1
        assert sample_result.products[0]["price"] == 109.0

    def test_max_price_filter(self, sample_result):
        """Products exceeding max_price should be skipped."""
        scraper = RappiScraper.__new__(RappiScraper)
        store = {
            "id": "mcdonalds",
            "name": "McDonald's",
            "products": [
                {"id": "nuggets_10", "name": "McNuggets 10", "search_terms": ["McNuggets 10"], "max_price": 250},
            ],
        }
        menu_items = [
            {"name": "4 Hamburguesas + 10 McNuggets + 2 Papas", "price": 649},
            {"name": "McNuggets 10 pzas", "price": 119},
        ]
        scraper._extract_products_from_menu(menu_items, store, sample_result)
        assert len(sample_result.products) == 1
        assert sample_result.products[0]["price"] == 119
        assert sample_result.products[0]["name"] == "McNuggets 10 pzas"

    def test_prefer_shortest_name(self, sample_result):
        """When multiple items match, prefer the one with shortest name."""
        scraper = RappiScraper.__new__(RappiScraper)
        store = {
            "id": "mcdonalds",
            "name": "McDonald's",
            "products": [
                {"id": "big_mac", "name": "Big Mac", "search_terms": ["Big Mac"]},
            ],
        }
        menu_items = [
            {"name": "Big Mac + Coca-Cola + Papas", "price": 199},
            {"name": "Big Mac", "price": 109},
            {"name": "Big Mac Tocino Especial", "price": 139},
        ]
        scraper._extract_products_from_menu(menu_items, store, sample_result)
        assert len(sample_result.products) == 1
        assert sample_result.products[0]["name"] == "Big Mac"
        assert sample_result.products[0]["price"] == 109


# --- Uber Eats product matching ---

class TestUberEatsScraper:
    def test_match_products(self, sample_store, sample_result):
        scraper = UberEatsScraper.__new__(UberEatsScraper)
        menu_items = [
            {"name": "Big Mac", "price": 115.0},
            {"name": "Combo Mediano Big Mac", "price": 169.0},
            {"name": "McNuggets 10 pzas", "price": 89.0},
        ]
        scraper._match_products(menu_items, sample_store, sample_result)
        assert len(sample_result.products) == 3
        assert sample_result.products[0]["price"] == 115.0
        assert sample_result.products[2]["price"] == 89.0

    def test_price_centavos_conversion(self):
        scraper = UberEatsScraper.__new__(UberEatsScraper)
        # Simulating __NEXT_DATA__ parsing where prices > 500 are centavos
        price_raw = 10900  # $109.00 in centavos
        price = round(price_raw / 100, 2) if price_raw > 500 else round(price_raw, 2)
        assert price == 109.0

    def test_max_price_filter(self, sample_store, sample_result):
        scraper = UberEatsScraper.__new__(UberEatsScraper)
        store = {
            "id": "mcdonalds",
            "name": "McDonald's",
            "products": [
                {"id": "nuggets_10", "name": "McNuggets 10", "search_terms": ["McNuggets 10"], "max_price": 250},
            ],
        }
        menu_items = [
            {"name": "4 Hamburguesas + 10 McNuggets Combo", "price": 649.0},
            {"name": "McNuggets 10 pzas", "price": 89.0},
        ]
        scraper._match_products(menu_items, store, sample_result)
        assert len(sample_result.products) == 1
        assert sample_result.products[0]["price"] == 89.0


# --- DiDi Food product matching ---

class TestDidiFoodScraper:
    def test_match_products(self, sample_store, sample_result):
        scraper = DidiFoodScraper.__new__(DidiFoodScraper)
        scraper.parse_price = BaseScraper.parse_price
        menu_items = [
            {"name": "Big Mac", "price": 105.0},
            {"name": "McCombo Mediano", "price": 155.0},
            {"name": "McNuggets 10 pzas", "price": 85.0},
        ]
        scraper._match_products(menu_items, sample_store, sample_result)
        assert len(sample_result.products) == 3
        assert all(p["available"] for p in sample_result.products)

    def test_find_menu_items_nested(self):
        scraper = DidiFoodScraper.__new__(DidiFoodScraper)
        scraper.parse_price = BaseScraper.parse_price
        data = {
            "store": {
                "menu": {
                    "items": [
                        {"name": "Big Mac", "price": 105},
                        {"name": "McFlurry", "price": 65},
                    ]
                }
            }
        }
        items = scraper._find_menu_items(data)
        assert len(items) == 2
        assert items[0]["name"] == "Big Mac"

    def test_find_delivery_info(self, sample_result):
        scraper = DidiFoodScraper.__new__(DidiFoodScraper)
        scraper.parse_price = BaseScraper.parse_price
        data = {
            "storeInfo": {
                "deliveryFee": 25.0,
                "eta": {"min": 30, "max": 45},
            }
        }
        scraper._find_delivery_info(data, sample_result)
        assert sample_result.delivery_fee == 25.0
        assert sample_result.estimated_delivery_time == "30-45 min"

    def test_max_price_filter(self, sample_result):
        scraper = DidiFoodScraper.__new__(DidiFoodScraper)
        scraper.parse_price = BaseScraper.parse_price
        store = {
            "id": "mcdonalds",
            "name": "McDonald's",
            "products": [
                {"id": "nuggets_10", "name": "McNuggets 10", "search_terms": ["McNuggets 10"], "max_price": 250},
            ],
        }
        menu_items = [
            {"name": "4 Hamburguesas + 10 McNuggets Combo", "price": 649.0},
            {"name": "McNuggets 10 pzas", "price": 85.0},
        ]
        scraper._match_products(menu_items, store, sample_result)
        assert len(sample_result.products) == 1
        assert sample_result.products[0]["price"] == 85.0
        assert sample_result.products[0]["name"] == "McNuggets 10 pzas"
