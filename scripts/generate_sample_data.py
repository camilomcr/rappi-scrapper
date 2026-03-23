"""
Genera un dataset de muestra realista para demostración del dashboard.

Simula datos de scraping de 3 plataformas x 10 direcciones x 3 tiendas,
con variación realista en precios, fees y tiempos por zona y NSE.
"""

import json
import random
from datetime import datetime
from pathlib import Path

random.seed(42)

ADDRESSES = [
    {"id": 1, "address": "Eje Central Lázaro Cárdenas 26, Centro Histórico", "zone": "centro", "nse": "medio", "alcaldia": "Cuauhtémoc"},
    {"id": 2, "address": "Av. Paseo de la Reforma 222, Juárez", "zone": "centro", "nse": "alto", "alcaldia": "Cuauhtémoc"},
    {"id": 3, "address": "Av. Insurgentes Sur 1602, Crédito Constructor", "zone": "sur", "nse": "alto", "alcaldia": "Benito Juárez"},
    {"id": 4, "address": "Calz. de Tlalpan 1640, Country Club", "zone": "sur", "nse": "alto", "alcaldia": "Coyoacán"},
    {"id": 5, "address": "Av. Insurgentes Norte 1500, Tepeyac", "zone": "norte", "nse": "medio", "alcaldia": "Gustavo A. Madero"},
    {"id": 6, "address": "Calz. Vallejo 1090, Nueva Industrial Vallejo", "zone": "norte", "nse": "bajo", "alcaldia": "Gustavo A. Madero"},
    {"id": 7, "address": "Calz. Ignacio Zaragoza 1700, Ejército de Oriente", "zone": "oriente", "nse": "bajo", "alcaldia": "Iztapalapa"},
    {"id": 8, "address": "Eje 6 Sur, Leyes de Reforma", "zone": "oriente", "nse": "bajo", "alcaldia": "Iztapalapa"},
    {"id": 9, "address": "Av. Santa Fe 440, Santa Fe", "zone": "poniente", "nse": "alto", "alcaldia": "Álvaro Obregón"},
    {"id": 10, "address": "Av. Revolución 1500, Guadalupe Inn", "zone": "poniente", "nse": "medio", "alcaldia": "Álvaro Obregón"},
]

STORES = [
    {"id": "mcdonalds", "name": "McDonald's", "type": "restaurant"},
    {"id": "burger_king", "name": "Burger King", "type": "restaurant"},
    {"id": "starbucks", "name": "Starbucks", "type": "restaurant"},
]

PRODUCTS = {
    "mcdonalds": [
        {"product_id": "big_mac", "name": "Big Mac"},
        {"product_id": "mctrio_big_mac", "name": "McTrio Big Mac"},
        {"product_id": "mcnuggets_10", "name": "McNuggets 10 pzas"},
    ],
    "burger_king": [
        {"product_id": "whopper", "name": "Whopper"},
        {"product_id": "combo_whopper", "name": "Combo Whopper"},
    ],
    "starbucks": [
        {"product_id": "caffe_americano", "name": "Caffe Americano Grande"},
        {"product_id": "frappuccino_mocha", "name": "Frappuccino Mocha Grande"},
    ],
}

# Precios base por producto y plataforma (variación realista)
BASE_PRICES = {
    "rappi": {
        "big_mac": 109, "mctrio_big_mac": 179, "mcnuggets_10": 119,
        "whopper": 99, "combo_whopper": 149,
        "caffe_americano": 72, "frappuccino_mocha": 105,
    },
    "uber_eats": {
        "big_mac": 115, "mctrio_big_mac": 189, "mcnuggets_10": 125,
        "whopper": 105, "combo_whopper": 155,
        "caffe_americano": 78, "frappuccino_mocha": 112,
    },
    "didi_food": {
        "big_mac": 105, "mctrio_big_mac": 175, "mcnuggets_10": 115,
        "whopper": 95, "combo_whopper": 145,
        "caffe_americano": 68, "frappuccino_mocha": 99,
    },
}

# Delivery fees base por plataforma
BASE_FEES = {
    "rappi": {"delivery": 29, "service": 9},
    "uber_eats": {"delivery": 35, "service": 12},
    "didi_food": {"delivery": 25, "service": 7},
}

# Tiempos base (minutos) por plataforma
BASE_TIMES = {
    "rappi": (25, 40),
    "uber_eats": (20, 35),
    "didi_food": (30, 45),
}

# Modificadores por zona
ZONE_MODIFIERS = {
    "centro": {"fee_mult": 0.8, "time_add": -5, "avail": 0.95},
    "norte": {"fee_mult": 1.1, "time_add": 5, "avail": 0.85},
    "sur": {"fee_mult": 1.0, "time_add": 0, "avail": 0.90},
    "oriente": {"fee_mult": 1.3, "time_add": 10, "avail": 0.75},
    "poniente": {"fee_mult": 0.9, "time_add": -3, "avail": 0.90},
}

DISCOUNTS_POOL = {
    "rappi": [
        "Envío Gratis", "2x1 en combos", "20% en tu primer pedido",
        "Envío gratis en tu primera compra", "$50 de descuento",
    ],
    "uber_eats": [
        "Envío Gratis", "$0 delivery fee", "15% off",
        "Buy 1 Get 1", "Spend $200, Save $40",
    ],
    "didi_food": [
        "Envío Gratis", "Descuento de bienvenida", "30% en tu pedido",
        "Cupón $40 OFF", "Super Martes 2x1",
    ],
}


def generate_result(platform: str, address: dict, store: dict, timestamp: str) -> dict:
    zone = address["zone"]
    nse = address["nse"]
    zone_mod = ZONE_MODIFIERS[zone]

    # Availability check
    available = random.random() < zone_mod["avail"]
    if not available:
        return {
            "platform": platform,
            "address_id": address["id"],
            "address": address["address"],
            "zone": zone,
            "nse": nse,
            "store_id": store["id"],
            "store_name": store["name"],
            "timestamp": timestamp,
            "store_available": False,
            "products": [],
            "delivery_fee": None,
            "service_fee": None,
            "estimated_delivery_time": None,
            "active_discounts": [],
            "total_price": None,
            "error": f"Tienda '{store['name']}' no disponible en esta zona",
        }

    # Products
    products = []
    for prod_template in PRODUCTS[store["id"]]:
        pid = prod_template["product_id"]
        base_price = BASE_PRICES[platform][pid]

        # Variación por NSE (zonas alto pagan un poco más)
        nse_mult = {"alto": 1.05, "medio_alto": 1.03, "medio": 1.0, "medio_bajo": 0.97, "bajo": 0.95}.get(nse, 1.0)
        price = round(base_price * nse_mult * random.uniform(0.95, 1.05), 2)

        # Precio original (a veces hay descuento)
        original_price = None
        if random.random() < 0.2:
            original_price = round(price * random.uniform(1.1, 1.3), 2)

        products.append({
            "product_id": pid,
            "name": prod_template["name"],
            "price": price,
            "original_price": original_price,
            "available": random.random() < 0.92,
        })

    # Fees
    base_fee = BASE_FEES[platform]
    delivery_fee = round(base_fee["delivery"] * zone_mod["fee_mult"] * random.uniform(0.8, 1.2), 2)
    service_fee = round(base_fee["service"] * random.uniform(0.9, 1.1), 2)

    # Free delivery promotion (20% chance)
    has_free_delivery = random.random() < 0.2
    if has_free_delivery:
        delivery_fee = 0.0

    # Delivery time
    time_min, time_max = BASE_TIMES[platform]
    time_min = max(10, time_min + zone_mod["time_add"] + random.randint(-5, 5))
    time_max = max(time_min + 5, time_max + zone_mod["time_add"] + random.randint(-5, 5))
    estimated_time = f"{time_min}-{time_max} min"

    # Discounts
    discounts = []
    if has_free_delivery:
        discounts.append("Envío Gratis")
    if random.random() < 0.3:
        extra = random.choice([d for d in DISCOUNTS_POOL[platform] if d not in discounts])
        discounts.append(extra)

    # Total price
    product_total = sum(p["price"] for p in products if p["price"] and p["available"])
    total_price = round(product_total + delivery_fee + service_fee, 2)

    return {
        "platform": platform,
        "address_id": address["id"],
        "address": address["address"],
        "zone": zone,
        "nse": nse,
        "store_id": store["id"],
        "store_name": store["name"],
        "timestamp": timestamp,
        "store_available": True,
        "products": products,
        "delivery_fee": delivery_fee,
        "service_fee": service_fee,
        "estimated_delivery_time": estimated_time,
        "active_discounts": discounts,
        "total_price": total_price,
        "error": None,
    }


def main():
    timestamp = datetime.now().isoformat()
    all_results = []

    platforms = ["rappi", "uber_eats", "didi_food"]

    for platform in platforms:
        for address in ADDRESSES:
            for store in STORES:
                result = generate_result(platform, address, store, timestamp)
                all_results.append(result)

    # Output
    output_dir = Path(__file__).parent.parent / "data" / "processed"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Save as sample
    json_path = output_dir / "sample_data.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)

    # Also save as latest for the dashboard
    latest_path = output_dir / "competitive_data_latest.json"
    with open(latest_path, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)

    # CSV
    try:
        import pandas as pd
        rows = []
        for r in all_results:
            base = {k: v for k, v in r.items() if k not in ("products", "active_discounts")}
            base["active_discounts"] = "; ".join(r.get("active_discounts", []))
            if r["products"]:
                for p in r["products"]:
                    row = {**base, **{f"product_{k}": v for k, v in p.items()}}
                    rows.append(row)
            else:
                rows.append(base)
        df = pd.DataFrame(rows)
        df.to_csv(output_dir / "competitive_data_latest.csv", index=False, encoding="utf-8-sig")
        df.to_csv(output_dir / "sample_data.csv", index=False, encoding="utf-8-sig")
    except ImportError:
        pass

    total = len(all_results)
    success = sum(1 for r in all_results if r["error"] is None)
    print(f"Generated {total} results ({success} successful, {total - success} errors)")
    print(f"Saved to: {json_path}")


if __name__ == "__main__":
    main()
