"""
Script principal para ejecutar el scraping competitivo.

Uso:
    python run_scraper.py                          # Todas las plataformas, todas las direcciones
    python run_scraper.py --platforms rappi         # Solo Rappi
    python run_scraper.py --platforms rappi uber    # Rappi y Uber Eats
    python run_scraper.py --max-addresses 5         # Limitar a 5 direcciones
    python run_scraper.py --headed                  # Modo visible (no headless)
"""
import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

import config.settings as settings
from config.settings import RAW_DIR, PROCESSED_DIR, CONFIG_DIR, TIMESTAMP_FORMAT
from src.utils.logger import get_logger

logger = get_logger("run_scraper")


def load_config():
    """Carga direcciones y productos desde los archivos de configuracion."""
    with open(CONFIG_DIR / "addresses.json", "r", encoding="utf-8") as f:
        addresses_data = json.load(f)

    with open(CONFIG_DIR / "products.json", "r", encoding="utf-8") as f:
        products_data = json.load(f)

    addresses = addresses_data["addresses"]
    stores = products_data["restaurants"] + products_data["stores"]

    return addresses, stores


def get_scraper(platform: str):
    """Retorna la instancia del scraper para una plataforma."""
    if platform == "rappi":
        from src.scrapers.rappi import RappiScraper
        return RappiScraper()
    elif platform == "uber_eats":
        from src.scrapers.uber_eats import UberEatsScraper
        return UberEatsScraper()
    elif platform == "didi_food":
        from src.scrapers.didi_food import DidiFoodScraper
        return DidiFoodScraper()
    else:
        raise ValueError(f"Plataforma desconocida: {platform}")


def merge_results(all_results: list[dict], timestamp: str):
    """Combina todos los resultados en un solo archivo JSON y CSV."""
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    # JSON consolidado
    json_path = PROCESSED_DIR / f"competitive_data_{timestamp}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)
    logger.info(f"Datos consolidados JSON: {json_path.name}")

    # CSV consolidado
    try:
        import pandas as pd

        rows = []
        for r in all_results:
            base = {
                "platform": r["platform"],
                "address_id": r["address_id"],
                "address": r["address"],
                "zone": r["zone"],
                "nse": r["nse"],
                "store_id": r["store_id"],
                "store_name": r["store_name"],
                "timestamp": r["timestamp"],
                "store_available": r["store_available"],
                "delivery_fee": r["delivery_fee"],
                "service_fee": r["service_fee"],
                "estimated_delivery_time": r["estimated_delivery_time"],
                "active_discounts": "; ".join(r.get("active_discounts", [])),
                "total_price": r["total_price"],
                "error": r["error"],
            }
            if r["products"]:
                for p in r["products"]:
                    row = {**base, **{f"product_{k}": v for k, v in p.items()}}
                    rows.append(row)
            else:
                rows.append(base)

        df = pd.DataFrame(rows)
        csv_path = PROCESSED_DIR / f"competitive_data_{timestamp}.csv"
        df.to_csv(csv_path, index=False, encoding="utf-8-sig")
        logger.info(f"Datos consolidados CSV: {csv_path.name}")
    except Exception as e:
        logger.warning(f"No se pudo generar CSV: {e}")

    # Ultimo resultado siempre disponible como latest
    latest_json = PROCESSED_DIR / "competitive_data_latest.json"
    with open(latest_json, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)

    latest_csv = PROCESSED_DIR / "competitive_data_latest.csv"
    try:
        df.to_csv(latest_csv, index=False, encoding="utf-8-sig")
    except Exception:
        pass


def print_summary(all_results: list[dict]):
    """Imprime un resumen de los resultados del scraping."""
    print("\n" + "=" * 70)
    print("RESUMEN DE SCRAPING COMPETITIVO")
    print("=" * 70)

    platforms = set(r["platform"] for r in all_results)
    for platform in sorted(platforms):
        platform_results = [r for r in all_results if r["platform"] == platform]
        successful = sum(1 for r in platform_results if r["error"] is None)
        total = len(platform_results)

        print(f"\n--- {platform.upper()} ({successful}/{total} exitosos) ---")

        for r in platform_results:
            status = "OK" if r["error"] is None else f"ERROR: {r['error'][:50]}"
            products_found = sum(
                1 for p in r.get("products", []) if p.get("price") is not None
            )
            total_products = len(r.get("products", []))
            fee = f"${r['delivery_fee']}" if r["delivery_fee"] is not None else "N/A"
            time = r["estimated_delivery_time"] or "N/A"

            print(
                f"  [{r['address_id']:2d}] {r['store_name']:<15} "
                f"| productos: {products_found}/{total_products} "
                f"| fee: {fee:<8} "
                f"| tiempo: {time:<10} "
                f"| {status}"
            )

    total = len(all_results)
    success = sum(1 for r in all_results if r["error"] is None)
    print(f"\nTotal: {success}/{total} exitosos")
    print("=" * 70)


async def run(platforms: list[str], addresses: list[dict], stores: list[dict]):
    """Ejecuta el scraping para las plataformas seleccionadas."""
    all_results = []
    timestamp = datetime.now().strftime(TIMESTAMP_FORMAT)

    for platform in platforms:
        if not settings.PLATFORMS.get(platform, {}).get("enabled", False):
            logger.warning(f"Plataforma '{platform}' no esta habilitada, saltando")
            continue

        logger.info(f"{'='*50}")
        logger.info(f"Iniciando scraping: {platform.upper()}")
        logger.info(f"{'='*50}")

        try:
            scraper = get_scraper(platform)
            results = await scraper.run(addresses, stores)
            all_results.extend(results)
        except Exception as e:
            logger.error(f"Error fatal en {platform}: {e}")
            import traceback
            traceback.print_exc()

    if all_results:
        merge_results(all_results, timestamp)
        print_summary(all_results)
    else:
        logger.warning("No se obtuvieron resultados")

    return all_results


def main():
    parser = argparse.ArgumentParser(
        description="Scraping competitivo: Rappi vs Uber Eats vs DiDi Food"
    )
    parser.add_argument(
        "--platforms",
        nargs="+",
        choices=["rappi", "uber_eats", "didi_food"],
        default=["rappi", "uber_eats", "didi_food"],
        help="Plataformas a scrapear (default: todas)",
    )
    parser.add_argument(
        "--max-addresses",
        type=int,
        default=None,
        help="Numero maximo de direcciones a scrapear",
    )
    parser.add_argument(
        "--zones",
        nargs="+",
        choices=["centro", "norte", "sur", "oriente", "poniente"],
        default=None,
        help="Filtrar por zonas especificas",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Ejecutar browser en modo visible (no headless)",
    )
    args = parser.parse_args()

    # Aplicar configuracion de CLI
    if args.headed:
        settings.HEADLESS = False

    # Cargar configuracion
    addresses, stores = load_config()

    # Filtrar por zona
    if args.zones:
        addresses = [a for a in addresses if a["zone"] in args.zones]
        logger.info(f"Filtrado por zonas {args.zones}: {len(addresses)} direcciones")

    # Limitar direcciones
    if args.max_addresses:
        addresses = addresses[: args.max_addresses]
        logger.info(f"Limitado a {len(addresses)} direcciones")

    logger.info(
        f"Configuracion: {len(args.platforms)} plataformas, "
        f"{len(addresses)} direcciones, {len(stores)} tiendas"
    )

    # Windows: ProactorEventLoop es el default en 3.10+, pero lo forzamos por seguridad
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    # Ejecutar
    asyncio.run(run(args.platforms, addresses, stores))


if __name__ == "__main__":
    main()
