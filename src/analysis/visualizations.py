"""
Modulo de visualizaciones con Plotly.

Genera graficos interactivos para el dashboard y el informe HTML.
"""

import plotly.express as px
import plotly.graph_objects as go
import pandas as pd

# Paleta consistente por plataforma
PLATFORM_COLORS = {
    "rappi": "#FF441F",
    "uber_eats": "#06C167",
    "didi_food": "#FF8C00",
}

PLATFORM_LABELS = {
    "rappi": "Rappi",
    "uber_eats": "Uber Eats",
    "didi_food": "DiDi Food",
}

ZONE_ORDER = ["centro", "norte", "sur", "oriente", "poniente"]

# Reverse lookup: label -> platform key
_LABEL_TO_KEY = {v: k for k, v in PLATFORM_LABELS.items()}


def _platform_label(platform: str) -> str:
    return PLATFORM_LABELS.get(platform, platform)


def price_comparison_chart(df_flat: pd.DataFrame) -> go.Figure:
    """
    Grafico de barras agrupadas comparando precios de productos por plataforma.
    """
    valid = df_flat[df_flat["product_price"].notna() & df_flat["product_id"].notna()].copy()
    if valid.empty:
        return _empty_figure("Sin datos de precios disponibles")

    valid["platform_label"] = valid["platform"].map(_platform_label)

    avg = valid.groupby(["product_id", "platform_label"])["product_price"].mean().reset_index()

    fig = px.bar(
        avg,
        x="product_id",
        y="product_price",
        color="platform_label",
        barmode="group",
        title="Comparación de Precios por Producto y Plataforma",
        labels={
            "product_price": "Precio Promedio (MXN)",
            "product_id": "Producto",
            "platform_label": "Plataforma",
        },
        color_discrete_map={_platform_label(k): v for k, v in PLATFORM_COLORS.items()},
    )
    fig.update_layout(
        xaxis_tickangle=-45,
        legend_title_text="Plataforma",
        template="plotly_white",
        height=450,
    )
    return fig


def delivery_fee_heatmap(df: pd.DataFrame) -> go.Figure:
    """
    Heatmap de delivery fees promedio por zona y plataforma.
    """
    valid = df[(df["store_available"] == True) & (df["delivery_fee"].notna())].copy()
    if valid.empty:
        return _empty_figure("Sin datos de delivery fee disponibles")

    pivot = valid.pivot_table(
        values="delivery_fee",
        index="zone",
        columns="platform",
        aggfunc="mean",
    ).round(2)

    # Reorder zones
    zone_order = [z for z in ZONE_ORDER if z in pivot.index]
    if zone_order:
        pivot = pivot.reindex(zone_order)

    # Rename columns
    pivot.columns = [_platform_label(c) for c in pivot.columns]

    fig = go.Figure(data=go.Heatmap(
        z=pivot.values,
        x=pivot.columns.tolist(),
        y=pivot.index.tolist(),
        colorscale="YlOrRd",
        text=pivot.values.round(1),
        texttemplate="$%{text}",
        textfont={"size": 14},
        hovertemplate="Zona: %{y}<br>Plataforma: %{x}<br>Delivery Fee: $%{z:.2f}<extra></extra>",
        colorbar_title="MXN",
    ))

    fig.update_layout(
        title="Delivery Fee Promedio por Zona y Plataforma",
        xaxis_title="Plataforma",
        yaxis_title="Zona",
        template="plotly_white",
        height=400,
    )
    return fig


def delivery_time_chart(df: pd.DataFrame) -> go.Figure:
    """
    Grafico de barras de tiempos de entrega promedio por plataforma y zona.
    """
    import re

    valid = df[df["estimated_delivery_time"].notna()].copy()
    if valid.empty:
        return _empty_figure("Sin datos de tiempos de entrega")

    def parse_time(t):
        if not t or not isinstance(t, str):
            return None
        m = re.search(r"(\d+)\s*[-–]\s*(\d+)", t)
        if m:
            return (int(m.group(1)) + int(m.group(2))) / 2
        m = re.search(r"(\d+)", t)
        return float(m.group(1)) if m else None

    valid["time_min"] = valid["estimated_delivery_time"].apply(parse_time)
    valid = valid[valid["time_min"].notna()]

    if valid.empty:
        return _empty_figure("Sin datos de tiempos de entrega")

    valid["platform_label"] = valid["platform"].map(_platform_label)

    avg = valid.groupby(["zone", "platform_label"])["time_min"].mean().reset_index()

    fig = px.bar(
        avg,
        x="zone",
        y="time_min",
        color="platform_label",
        barmode="group",
        title="Tiempo de Entrega Promedio por Zona y Plataforma",
        labels={
            "time_min": "Tiempo Promedio (min)",
            "zone": "Zona",
            "platform_label": "Plataforma",
        },
        color_discrete_map={_platform_label(k): v for k, v in PLATFORM_COLORS.items()},
        category_orders={"zone": ZONE_ORDER},
    )
    fig.update_layout(
        legend_title_text="Plataforma",
        template="plotly_white",
        height=450,
    )
    return fig


def total_price_chart(df: pd.DataFrame) -> go.Figure:
    """
    Comparacion de precio total promedio (productos + fees) por plataforma y tienda.
    """
    valid = df[(df["total_price"].notna()) & (df["store_available"] == True)].copy()
    if valid.empty:
        return _empty_figure("Sin datos de precio total")

    valid["platform_label"] = valid["platform"].map(_platform_label)

    avg = valid.groupby(["store_name", "platform_label"])["total_price"].mean().reset_index()

    fig = px.bar(
        avg,
        x="store_name",
        y="total_price",
        color="platform_label",
        barmode="group",
        title="Precio Total Promedio (Productos + Fees) por Tienda y Plataforma",
        labels={
            "total_price": "Precio Total Promedio (MXN)",
            "store_name": "Tienda",
            "platform_label": "Plataforma",
        },
        color_discrete_map={_platform_label(k): v for k, v in PLATFORM_COLORS.items()},
    )
    fig.update_layout(
        legend_title_text="Plataforma",
        template="plotly_white",
        height=450,
    )
    return fig


def availability_chart(df: pd.DataFrame) -> go.Figure:
    """
    Grafico de disponibilidad (%) por plataforma y zona.
    """
    pivot = df.pivot_table(
        values="store_available",
        index="zone",
        columns="platform",
        aggfunc="mean",
    ) * 100

    if pivot.empty:
        return _empty_figure("Sin datos de disponibilidad")

    zone_order = [z for z in ZONE_ORDER if z in pivot.index]
    if zone_order:
        pivot = pivot.reindex(zone_order)

    pivot.columns = [_platform_label(c) for c in pivot.columns]

    fig = go.Figure()
    for col in pivot.columns:
        fig.add_trace(go.Bar(
            name=col,
            x=pivot.index,
            y=pivot[col].round(1),
            marker_color=PLATFORM_COLORS.get(_LABEL_TO_KEY.get(col, ""), "#888"),
            text=pivot[col].round(1).astype(str) + "%",
            textposition="auto",
        ))

    fig.update_layout(
        barmode="group",
        title="Disponibilidad de Tiendas por Zona y Plataforma",
        xaxis_title="Zona",
        yaxis_title="Disponibilidad (%)",
        yaxis_range=[0, 105],
        legend_title_text="Plataforma",
        template="plotly_white",
        height=450,
    )
    return fig


def fee_structure_chart(df: pd.DataFrame) -> go.Figure:
    """
    Grafico de barras apiladas con delivery fee + service fee por plataforma.
    """
    valid = df[(df["store_available"] == True) & (df["delivery_fee"].notna())].copy()
    if valid.empty:
        return _empty_figure("Sin datos de fees")

    fees = valid.groupby("platform").agg(
        delivery_fee=("delivery_fee", "mean"),
        service_fee=("service_fee", "mean"),
    ).round(2)

    fees.index = [_platform_label(i) for i in fees.index]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Delivery Fee",
        x=fees.index,
        y=fees["delivery_fee"],
        marker_color="#FF6B6B",
        text=fees["delivery_fee"].apply(lambda x: f"${x:.0f}"),
        textposition="auto",
    ))
    fig.add_trace(go.Bar(
        name="Service Fee",
        x=fees.index,
        y=fees["service_fee"],
        marker_color="#4ECDC4",
        text=fees["service_fee"].apply(lambda x: f"${x:.0f}"),
        textposition="auto",
    ))

    fig.update_layout(
        barmode="stack",
        title="Estructura de Fees Promedio por Plataforma",
        xaxis_title="Plataforma",
        yaxis_title="Fee Promedio (MXN)",
        legend_title_text="Tipo de Fee",
        template="plotly_white",
        height=400,
    )
    return fig


def price_by_nse_chart(df_flat: pd.DataFrame) -> go.Figure:
    """
    Precios promedio de productos por nivel socioeconomico y plataforma.
    """
    valid = df_flat[df_flat["product_price"].notna()].copy()
    if valid.empty:
        return _empty_figure("Sin datos de precios por NSE")

    valid["platform_label"] = valid["platform"].map(_platform_label)
    nse_order = ["bajo", "medio", "alto"]

    avg = valid.groupby(["nse", "platform_label"])["product_price"].mean().reset_index()

    fig = px.bar(
        avg,
        x="nse",
        y="product_price",
        color="platform_label",
        barmode="group",
        title="Precio Promedio por Nivel Socioeconómico y Plataforma",
        labels={
            "product_price": "Precio Promedio (MXN)",
            "nse": "Nivel Socioeconómico",
            "platform_label": "Plataforma",
        },
        color_discrete_map={_platform_label(k): v for k, v in PLATFORM_COLORS.items()},
        category_orders={"nse": nse_order},
    )
    fig.update_layout(
        legend_title_text="Plataforma",
        template="plotly_white",
        height=400,
    )
    return fig


def _empty_figure(message: str) -> go.Figure:
    """Crea una figura vacia con un mensaje."""
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        xref="paper", yref="paper",
        x=0.5, y=0.5,
        showarrow=False,
        font=dict(size=16, color="gray"),
    )
    fig.update_layout(
        template="plotly_white",
        height=300,
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
    )
    return fig
