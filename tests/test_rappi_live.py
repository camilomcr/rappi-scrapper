"""
Test live del scraper de Rappi.
Ejecuta un scrape real con 1 direccion y 1 restaurante para validar el flujo.

Uso: python -m tests.test_rappi_live
"""

import asyncio
import json

from src.scrapers.rappi import RappiScraper


async def main():
    # Una direccion de prueba (Roma Norte - centro de CDMX)
    test_address = {
        "id": 3,
        "address": "Av. Insurgentes Sur 253, Col. Roma Norte, Cuauhtemoc, CDMX, 06700",
        "colonia": "Roma Norte",
        "alcaldia": "Cuauhtemoc",
        "lat": 19.4170,
        "lng": -99.1630,
        "zone": "centro",
        "nse": "medio_alto",
    }

    # Un restaurante con productos a buscar
    test_store = {
        "id": "mcdonalds",
        "name": "McDonald's",
        "search_terms": ["McDonald's", "McDonalds", "Mc Donald's"],
        "products": [
            {
                "id": "big_mac",
                "name": "Big Mac",
                "search_terms": ["Big Mac", "BigMac"],
            },
            {
                "id": "combo_mediano",
                "name": "McCombo Mediano Big Mac",
                "search_terms": ["McCombo", "Combo Mediano", "Big Mac Combo"],
            },
            {
                "id": "nuggets_10",
                "name": "McNuggets 10 piezas",
                "search_terms": ["McNuggets 10", "Nuggets 10", "10 McNuggets"],
            },
        ],
    }

    scraper = RappiScraper()

    print("=" * 60)
    print("TEST LIVE: Rappi Scraper")
    print(f"Direccion: {test_address['address'][:50]}...")
    print(f"Tienda: {test_store['name']}")
    print("=" * 60)

    try:
        results = await scraper.run([test_address], [test_store])

        print("\n--- RESULTADOS ---")
        print(json.dumps(results, indent=2, ensure_ascii=False))

        # Resumen
        for r in results:
            print(f"\nPlataforma: {r['platform']}")
            print(f"Tienda disponible: {r['store_available']}")
            print(f"Productos encontrados: {len(r['products'])}")
            for p in r["products"]:
                status = f"${p['price']}" if p["price"] else "NO DISPONIBLE"
                print(f"  - {p['name']}: {status}")
            print(f"Delivery fee: ${r['delivery_fee']}")
            print(f"Service fee: ${r['service_fee']}")
            print(f"Tiempo entrega: {r['estimated_delivery_time']}")
            print(f"Descuentos: {r['active_discounts']}")
            print(f"Precio total: ${r['total_price']}")
            if r["error"]:
                print(f"ERROR: {r['error']}")

    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
