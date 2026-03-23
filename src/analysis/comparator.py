"""
Modulo de comparacion competitiva.

Carga, limpia y transforma los datos de scraping para analisis comparativo
entre plataformas de delivery.
"""

import json
from pathlib import Path
from typing import Optional

import pandas as pd

from config.settings import PROCESSED_DIR


def load_data(filepath: Optional[str] = None) -> pd.DataFrame:
    """
    Carga datos de scraping desde JSON y retorna un DataFrame.
    Si no se especifica filepath, carga el ultimo dataset disponible.
    """
    if filepath:
        path = Path(filepath)
    else:
        # Intentar sample_data primero, luego latest
        sample = PROCESSED_DIR / "sample_data.json"
        latest = PROCESSED_DIR / "competitive_data_latest.json"
        path = sample if sample.exists() else latest

    if not path.exists():
        raise FileNotFoundError(f"No se encontro archivo de datos: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    return pd.DataFrame(data)


def flatten_products(df: pd.DataFrame) -> pd.DataFrame:
    """
    Expande la columna 'products' (lista de dicts) en filas individuales.
    Retorna un DataFrame con una fila por producto.
    """
    rows = []
    for _, row in df.iterrows():
        base = row.drop("products").to_dict()
        products = row["products"]
        if products and len(products) > 0:
            for p in products:
                r = {**base}
                r["product_id"] = p.get("product_id")
                r["product_name"] = p.get("name")
                r["product_price"] = p.get("price")
                r["product_original_price"] = p.get("original_price")
                r["product_available"] = p.get("available", True)
                rows.append(r)
        else:
            r = {**base}
            r["product_id"] = None
            r["product_name"] = None
            r["product_price"] = None
            r["product_original_price"] = None
            r["product_available"] = None
            rows.append(r)

    result = pd.DataFrame(rows)

    # Convertir tipos
    for col in ["delivery_fee", "service_fee", "product_price", "product_original_price", "total_price"]:
        if col in result.columns:
            result[col] = pd.to_numeric(result[col], errors="coerce")

    return result


def compare_prices(df_flat: pd.DataFrame) -> pd.DataFrame:
    """
    Compara precios de productos entre plataformas.
    Retorna tabla pivote: producto x plataforma con precio promedio.
    """
    valid = df_flat[df_flat["product_price"].notna() & df_flat["product_id"].notna()]
    if valid.empty:
        return pd.DataFrame()

    pivot = valid.pivot_table(
        values="product_price",
        index="product_id",
        columns="platform",
        aggfunc="mean",
    ).round(2)

    return pivot


def compare_prices_by_zone(df_flat: pd.DataFrame) -> pd.DataFrame:
    """
    Compara precios promedio por plataforma y zona.
    """
    valid = df_flat[df_flat["product_price"].notna()]
    if valid.empty:
        return pd.DataFrame()

    pivot = valid.pivot_table(
        values="product_price",
        index="zone",
        columns="platform",
        aggfunc="mean",
    ).round(2)

    return pivot


def compare_fees(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compara delivery fees y service fees entre plataformas.
    """
    valid = df[df["store_available"] == True]
    if valid.empty:
        return pd.DataFrame()

    fees = valid.groupby("platform").agg(
        delivery_fee_avg=("delivery_fee", "mean"),
        delivery_fee_min=("delivery_fee", "min"),
        delivery_fee_max=("delivery_fee", "max"),
        service_fee_avg=("service_fee", "mean"),
        service_fee_min=("service_fee", "min"),
        service_fee_max=("service_fee", "max"),
    ).round(2)

    return fees


def compare_fees_by_zone(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compara delivery fees promedio por plataforma y zona.
    """
    valid = df[(df["store_available"] == True) & (df["delivery_fee"].notna())]
    if valid.empty:
        return pd.DataFrame()

    pivot = valid.pivot_table(
        values="delivery_fee",
        index="zone",
        columns="platform",
        aggfunc="mean",
    ).round(2)

    return pivot


def compare_times(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compara tiempos de entrega entre plataformas.
    Extrae el valor numerico medio del rango (ej: '25-35 min' -> 30).
    """
    valid = df[df["estimated_delivery_time"].notna()].copy()
    if valid.empty:
        return pd.DataFrame()

    valid["time_minutes"] = valid["estimated_delivery_time"].apply(_parse_time_to_minutes)
    valid = valid[valid["time_minutes"].notna()]

    times = valid.groupby("platform").agg(
        time_avg=("time_minutes", "mean"),
        time_min=("time_minutes", "min"),
        time_max=("time_minutes", "max"),
    ).round(1)

    return times


def compare_times_by_zone(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compara tiempos promedio por plataforma y zona.
    """
    valid = df[df["estimated_delivery_time"].notna()].copy()
    if valid.empty:
        return pd.DataFrame()

    valid["time_minutes"] = valid["estimated_delivery_time"].apply(_parse_time_to_minutes)
    valid = valid[valid["time_minutes"].notna()]

    pivot = valid.pivot_table(
        values="time_minutes",
        index="zone",
        columns="platform",
        aggfunc="mean",
    ).round(1)

    return pivot


def get_availability(df: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula disponibilidad (% de tiendas encontradas) por plataforma.
    """
    avail = df.groupby("platform").agg(
        total=("store_available", "count"),
        available=("store_available", "sum"),
    )
    avail["availability_pct"] = (avail["available"] / avail["total"] * 100).round(1)
    return avail


def get_availability_by_zone(df: pd.DataFrame) -> pd.DataFrame:
    """
    Disponibilidad por plataforma y zona.
    """
    pivot = df.pivot_table(
        values="store_available",
        index="zone",
        columns="platform",
        aggfunc="mean",
    ).round(3) * 100

    return pivot.round(1)


def get_discount_summary(df: pd.DataFrame) -> pd.DataFrame:
    """
    Resume las promociones activas por plataforma.
    """
    valid = df[df["store_available"] == True].copy()
    if valid.empty:
        return pd.DataFrame()

    # Expandir active_discounts
    rows = []
    for _, row in valid.iterrows():
        discounts = row.get("active_discounts", [])
        if isinstance(discounts, str):
            discounts = [d.strip() for d in discounts.split(";") if d.strip()]
        if discounts:
            for d in discounts:
                rows.append({"platform": row["platform"], "discount": d})

    if not rows:
        return pd.DataFrame(columns=["platform", "discount", "count"])

    disc_df = pd.DataFrame(rows)
    summary = disc_df.groupby(["platform", "discount"]).size().reset_index(name="count")
    summary = summary.sort_values(["platform", "count"], ascending=[True, False])

    return summary


def get_summary_stats(df: pd.DataFrame) -> dict:
    """
    Retorna estadisticas resumen del dataset.
    """
    return {
        "total_records": len(df),
        "platforms": df["platform"].nunique(),
        "platform_list": sorted(df["platform"].unique().tolist()),
        "addresses": df["address_id"].nunique(),
        "stores": df["store_id"].nunique(),
        "zones": sorted(df["zone"].unique().tolist()),
        "successful": int((df["error"].isna()).sum()),
        "errors": int((df["error"].notna()).sum()),
        "success_rate": round((df["error"].isna()).mean() * 100, 1),
    }


def _parse_time_to_minutes(time_str: str) -> Optional[float]:
    """Convierte '25-35 min' a 30.0 (promedio del rango)."""
    import re
    if not time_str or not isinstance(time_str, str):
        return None
    match = re.search(r"(\d+)\s*[-–]\s*(\d+)", time_str)
    if match:
        return (int(match.group(1)) + int(match.group(2))) / 2
    match = re.search(r"(\d+)", time_str)
    if match:
        return float(match.group(1))
    return None
