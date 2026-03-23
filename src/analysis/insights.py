"""
Modulo de generacion de insights accionables.

Analiza los datos de scraping y genera Top 5 insights con formato:
Finding + Impacto + Recomendacion.
"""

import pandas as pd
import re
from typing import Optional


def generate_insights(df: pd.DataFrame) -> list[dict]:
    """
    Genera los Top 5+ insights accionables a partir de los datos.
    Cada insight tiene: title, finding, impact, recommendation, category.
    """
    insights = []

    # Preparar datos
    df_available = df[df["store_available"] == True].copy()
    if df_available.empty:
        return [_no_data_insight()]

    # Parse delivery times
    df_available["time_minutes"] = df_available["estimated_delivery_time"].apply(_parse_time)

    # 1. Pricing Position
    insight = _analyze_pricing_position(df_available)
    if insight:
        insights.append(insight)

    # 2. Fee Structure
    insight = _analyze_fee_structure(df_available)
    if insight:
        insights.append(insight)

    # 3. Delivery Speed
    insight = _analyze_delivery_speed(df_available)
    if insight:
        insights.append(insight)

    # 4. Geographic Coverage
    insight = _analyze_geographic_coverage(df)
    if insight:
        insights.append(insight)

    # 5. Promotional Strategy
    insight = _analyze_promotions(df_available)
    if insight:
        insights.append(insight)

    # 6. Total Cost Competitiveness
    insight = _analyze_total_cost(df_available)
    if insight:
        insights.append(insight)

    # 7. NSE Price Discrimination
    insight = _analyze_nse_pricing(df_available)
    if insight:
        insights.append(insight)

    return insights[:7]  # Top 7, showing at least 5


def _analyze_pricing_position(df: pd.DataFrame) -> Optional[dict]:
    """Analiza posicionamiento de precios por plataforma."""
    # Flatten products
    rows = []
    for _, row in df.iterrows():
        products = row.get("products", [])
        if not products:
            continue
        for p in products if isinstance(products, list) else []:
            if p.get("price") is not None:
                rows.append({
                    "platform": row["platform"],
                    "product_id": p["product_id"],
                    "price": p["price"],
                })

    if not rows:
        return None

    prices_df = pd.DataFrame(rows)
    avg_by_platform = prices_df.groupby("platform")["price"].mean()

    if len(avg_by_platform) < 2:
        return None

    cheapest = avg_by_platform.idxmin()
    most_expensive = avg_by_platform.idxmax()
    diff_pct = ((avg_by_platform[most_expensive] - avg_by_platform[cheapest]) / avg_by_platform[cheapest] * 100)

    rappi_rank = "la más barata" if cheapest == "rappi" else (
        "la más cara" if most_expensive == "rappi" else "precio intermedio"
    )

    return {
        "title": "Posicionamiento de Precios",
        "category": "pricing",
        "finding": (
            f"{_label(most_expensive)} tiene los precios promedio más altos "
            f"(${avg_by_platform[most_expensive]:.0f}), mientras que "
            f"{_label(cheapest)} es {diff_pct:.1f}% más barata "
            f"(${avg_by_platform[cheapest]:.0f}). Rappi tiene {rappi_rank}."
        ),
        "impact": (
            f"Una diferencia de {diff_pct:.1f}% en precios puede influir significativamente "
            f"en la decisión de compra del consumidor, especialmente en productos de "
            f"alta frecuencia como fast food."
        ),
        "recommendation": (
            "Revisar la política de markup por categoría. Considerar price matching "
            "selectivo en los productos de mayor volumen (Big Mac, combos) para "
            "cerrar la brecha con el competidor más barato."
        ),
    }


def _analyze_fee_structure(df: pd.DataFrame) -> Optional[dict]:
    """Analiza estructura de delivery y service fees."""
    valid = df[df["delivery_fee"].notna()]
    if valid.empty or valid["platform"].nunique() < 2:
        return None

    fees = valid.groupby("platform").agg(
        avg_delivery=("delivery_fee", "mean"),
        avg_service=("service_fee", "mean"),
    ).fillna(0)

    fees["total_fees"] = fees["avg_delivery"] + fees["avg_service"]
    cheapest_fees = fees["total_fees"].idxmin()
    highest_fees = fees["total_fees"].idxmax()

    # Free delivery rate
    free_delivery = valid.groupby("platform")["delivery_fee"].apply(
        lambda g: (g == 0).mean() * 100
    )

    rappi_delivery = fees.loc["rappi", "avg_delivery"] if "rappi" in fees.index else None
    rappi_free_pct = free_delivery.get("rappi", 0)

    return {
        "title": "Estructura de Fees",
        "category": "fees",
        "finding": (
            f"{_label(cheapest_fees)} tiene los fees totales más bajos "
            f"(${fees.loc[cheapest_fees, 'total_fees']:.0f} promedio), "
            f"mientras que {_label(highest_fees)} cobra "
            f"${fees.loc[highest_fees, 'total_fees']:.0f}. "
            f"Tasa de envío gratis: " +
            ", ".join(f"{_label(p)}: {v:.0f}%" for p, v in free_delivery.items()) + "."
        ),
        "impact": (
            "Los fees son el segundo factor más importante en la decisión de compra "
            "después del precio del producto. Un delivery fee alto puede anular "
            "una ventaja en precios de productos."
        ),
        "recommendation": (
            "Optimizar la estructura de fees usando subsidios cruzados: "
            "ofrecer delivery fee bajo/gratis en zonas con alta competencia, "
            "compensando con service fee moderado. Analizar elasticidad de "
            "demanda por zona para ajustar dinámicamente."
        ),
    }


def _analyze_delivery_speed(df: pd.DataFrame) -> Optional[dict]:
    """Analiza tiempos de entrega comparativos."""
    valid = df[df["time_minutes"].notna()]
    if valid.empty or valid["platform"].nunique() < 2:
        return None

    avg_times = valid.groupby("platform")["time_minutes"].mean()
    fastest = avg_times.idxmin()
    slowest = avg_times.idxmax()
    diff = avg_times[slowest] - avg_times[fastest]

    # By zone
    zone_times = valid.groupby(["zone", "platform"])["time_minutes"].mean().unstack()
    worst_zone = None
    if "rappi" in zone_times.columns:
        rappi_times = zone_times["rappi"].dropna()
        if not rappi_times.empty:
            worst_zone = rappi_times.idxmax()

    rappi_position = "la más rápida" if fastest == "rappi" else (
        "la más lenta" if slowest == "rappi" else "velocidad intermedia"
    )

    finding = (
        f"{_label(fastest)} es la más rápida con {avg_times[fastest]:.0f} min promedio, "
        f"vs {_label(slowest)} con {avg_times[slowest]:.0f} min "
        f"(diferencia de {diff:.0f} min). Rappi tiene {rappi_position}."
    )
    if worst_zone:
        finding += f" La zona más lenta para Rappi es {worst_zone} ({rappi_times[worst_zone]:.0f} min)."

    return {
        "title": "Velocidad de Entrega",
        "category": "operations",
        "finding": finding,
        "impact": (
            f"Una diferencia de {diff:.0f} minutos en tiempo de entrega impacta "
            f"directamente la satisfacción del cliente y la tasa de reorden. "
            f"Estudios muestran que cada 5 min adicionales reducen NPS en ~3 puntos."
        ),
        "recommendation": (
            "Priorizar optimización logística en las zonas más lentas. "
            "Considerar pre-posicionamiento de repartidores en horas pico "
            "y partnerships con dark kitchens en zonas con alta demanda pero "
            "tiempos elevados."
        ),
    }


def _analyze_geographic_coverage(df: pd.DataFrame) -> Optional[dict]:
    """Analiza cobertura geográfica y disponibilidad."""
    avail = df.groupby(["zone", "platform"])["store_available"].mean().unstack() * 100
    if avail.empty or avail.shape[1] < 2:
        return None

    overall = df.groupby("platform")["store_available"].mean() * 100

    best_coverage = overall.idxmax()
    worst_coverage = overall.idxmin()

    # Find weakest zone for each platform
    weakest_zones = avail.idxmin()

    rappi_avail = overall.get("rappi", 0)
    rappi_weak = weakest_zones.get("rappi", "N/A") if "rappi" in weakest_zones.index else None

    return {
        "title": "Cobertura Geográfica y Disponibilidad",
        "category": "operations",
        "finding": (
            f"{_label(best_coverage)} lidera en disponibilidad ({overall[best_coverage]:.0f}% de "
            f"búsquedas exitosas), mientras que {_label(worst_coverage)} "
            f"tiene la menor cobertura ({overall[worst_coverage]:.0f}%). "
            + (f"La zona más débil para Rappi es {rappi_weak} "
               f"({avail.loc[rappi_weak, 'rappi']:.0f}%)." if rappi_weak and "rappi" in avail.columns else "")
        ),
        "impact": (
            "Cada búsqueda sin resultados es un cliente potencialmente perdido. "
            "La disponibilidad es un factor clave en la retención, especialmente "
            "en zonas periféricas donde la competencia puede estar ganando market share."
        ),
        "recommendation": (
            "Expandir la red de restaurantes aliados en las zonas con menor cobertura. "
            "Implementar un programa de onboarding acelerado para restaurantes locales "
            "en zonas oriente y norte, donde hay demanda insatisfecha."
        ),
    }


def _analyze_promotions(df: pd.DataFrame) -> Optional[dict]:
    """Analiza estrategia promocional comparativa."""
    promo_counts = {}
    free_delivery_rate = {}

    for platform in df["platform"].unique():
        p_data = df[df["platform"] == platform]
        total_promos = 0
        total_records = len(p_data)
        free_del = 0

        for _, row in p_data.iterrows():
            discounts = row.get("active_discounts", [])
            if isinstance(discounts, list) and discounts:
                total_promos += 1
                for d in discounts:
                    if "gratis" in str(d).lower() or "free" in str(d).lower():
                        free_del += 1
                        break

        promo_counts[platform] = (total_promos / total_records * 100) if total_records > 0 else 0
        free_delivery_rate[platform] = (free_del / total_records * 100) if total_records > 0 else 0

    if not promo_counts or len(promo_counts) < 2:
        return None

    most_promos = max(promo_counts, key=promo_counts.get)
    least_promos = min(promo_counts, key=promo_counts.get)

    return {
        "title": "Estrategia Promocional",
        "category": "marketing",
        "finding": (
            f"{_label(most_promos)} es la plataforma más agresiva en promociones "
            f"({promo_counts[most_promos]:.0f}% de tiendas con descuento activo), "
            f"mientras que {_label(least_promos)} tiene menor actividad promocional "
            f"({promo_counts[least_promos]:.0f}%). "
            f"Envío gratis: " +
            ", ".join(f"{_label(p)}: {v:.0f}%" for p, v in free_delivery_rate.items()) + "."
        ),
        "impact": (
            "Las promociones impulsan la conversión a corto plazo y la adquisición "
            "de nuevos usuarios. Sin embargo, una dependencia excesiva puede erosionar "
            "márgenes sin generar lealtad real."
        ),
        "recommendation": (
            "Diseñar promociones segmentadas por zona y NSE en lugar de descuentos "
            "generalizados. Priorizar 'envío gratis' como palanca principal "
            "(mayor impacto percibido vs descuento equivalente en producto). "
            "Implementar loyalty program para retención post-promoción."
        ),
    }


def _analyze_total_cost(df: pd.DataFrame) -> Optional[dict]:
    """Analiza competitividad en costo total al consumidor."""
    valid = df[df["total_price"].notna()]
    if valid.empty or valid["platform"].nunique() < 2:
        return None

    avg_total = valid.groupby("platform")["total_price"].mean()
    cheapest = avg_total.idxmin()
    most_expensive = avg_total.idxmax()
    diff = avg_total[most_expensive] - avg_total[cheapest]
    diff_pct = (diff / avg_total[cheapest]) * 100

    # By store
    by_store = valid.groupby(["store_name", "platform"])["total_price"].mean().unstack()

    return {
        "title": "Costo Total al Consumidor",
        "category": "pricing",
        "finding": (
            f"El costo total promedio (productos + fees) es más bajo en "
            f"{_label(cheapest)} (${avg_total[cheapest]:.0f}) y más alto en "
            f"{_label(most_expensive)} (${avg_total[most_expensive]:.0f}), "
            f"una diferencia de ${diff:.0f} ({diff_pct:.1f}%)."
        ),
        "impact": (
            f"El consumidor final compara el total a pagar, no solo el precio del producto. "
            f"Una diferencia de ${diff:.0f} puede ser decisiva en pedidos de ticket bajo "
            f"(fast food, conveniencia), donde representa un % significativo del total."
        ),
        "recommendation": (
            "Comunicar transparentemente el precio total (sin sorpresas en checkout). "
            "Implementar price bundling: combos con delivery incluido a precio cerrado "
            "que sean competitivos con el total de la competencia."
        ),
    }


def _analyze_nse_pricing(df: pd.DataFrame) -> Optional[dict]:
    """Analiza diferenciación de precios por nivel socioeconómico."""
    rows = []
    for _, row in df.iterrows():
        products = row.get("products", [])
        if not isinstance(products, list):
            continue
        for p in products:
            if p.get("price") is not None:
                rows.append({
                    "platform": row["platform"],
                    "nse": row["nse"],
                    "price": p["price"],
                })

    if not rows:
        return None

    prices_df = pd.DataFrame(rows)
    by_nse = prices_df.groupby(["nse", "platform"])["price"].mean().unstack()

    if "alto" not in by_nse.index or "bajo" not in by_nse.index:
        return None

    # Calculate price premium in high vs low NSE
    premiums = {}
    for platform in by_nse.columns:
        alto = by_nse.loc["alto", platform]
        bajo = by_nse.loc["bajo", platform]
        premiums[platform] = ((alto - bajo) / bajo) * 100

    max_premium_platform = max(premiums, key=premiums.get)

    return {
        "title": "Variabilidad de Precios por NSE",
        "category": "strategy",
        "finding": (
            "Los precios varían según el nivel socioeconómico de la zona. "
            + ", ".join(
                f"{_label(p)}: +{v:.1f}% en zonas NSE alto vs bajo"
                for p, v in premiums.items()
            ) + f". {_label(max_premium_platform)} tiene la mayor diferenciación geográfica."
        ),
        "impact": (
            "La diferenciación de precios por zona refleja estrategias de "
            "dynamic pricing y willingness-to-pay. Las zonas de NSE alto "
            "toleran precios más altos, pero también esperan mejor servicio."
        ),
        "recommendation": (
            "Evaluar implementar pricing dinámico más granular por zona, "
            "ajustando no solo precios sino también la propuesta de valor "
            "(tiempos más rápidos en zonas premium, fees más bajos en zonas "
            "price-sensitive). Considerar programas de lealtad diferenciados."
        ),
    }


def _no_data_insight() -> dict:
    return {
        "title": "Datos Insuficientes",
        "category": "data",
        "finding": "No hay suficientes datos exitosos para generar insights significativos.",
        "impact": "Sin datos comparativos, no es posible evaluar el posicionamiento competitivo.",
        "recommendation": "Ejecutar el scraper con más direcciones y verificar la conectividad a las plataformas.",
    }


def _label(platform: str) -> str:
    labels = {"rappi": "Rappi", "uber_eats": "Uber Eats", "didi_food": "DiDi Food"}
    return labels.get(platform, platform)


def _parse_time(t) -> Optional[float]:
    if not t or not isinstance(t, str):
        return None
    m = re.search(r"(\d+)\s*[-–]\s*(\d+)", t)
    if m:
        return (int(m.group(1)) + int(m.group(2))) / 2
    m = re.search(r"(\d+)", t)
    return float(m.group(1)) if m else None
