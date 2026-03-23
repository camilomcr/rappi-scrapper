"""
Generador de informe HTML standalone con charts Plotly embebidos.

Genera un archivo HTML autocontenido que se puede abrir en cualquier browser
sin necesidad de servidor.
"""
import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.io as pio

from src.analysis.comparator import (
    load_data,
    flatten_products,
    get_summary_stats,
    compare_fees,
    compare_times,
)
from src.analysis.visualizations import (
    price_comparison_chart,
    delivery_fee_heatmap,
    delivery_time_chart,
    total_price_chart,
    availability_chart,
    fee_structure_chart,
    price_by_nse_chart,
)
from src.analysis.insights import generate_insights


def generate_report(
    filepath: str = None,
    output_path: str = None,
) -> str:
    """
    Genera un informe HTML completo con visualizaciones y insights.

    Args:
        filepath: Ruta al JSON de datos. Si es None, usa el ultimo dataset.
        output_path: Ruta de salida. Si es None, genera en data/processed/.

    Returns:
        Ruta al archivo HTML generado.
    """
    # Cargar datos
    df = load_data(filepath)
    df_flat = flatten_products(df)
    stats = get_summary_stats(df)
    insights = generate_insights(df)

    # Generar charts
    charts = {
        "prices": price_comparison_chart(df_flat),
        "fee_heatmap": delivery_fee_heatmap(df),
        "delivery_times": delivery_time_chart(df),
        "total_price": total_price_chart(df),
        "availability": availability_chart(df),
        "fee_structure": fee_structure_chart(df),
        "price_nse": price_by_nse_chart(df_flat),
    }

    # Convertir charts a HTML divs
    chart_divs = {}
    for name, fig in charts.items():
        chart_divs[name] = pio.to_html(fig, full_html=False, include_plotlyjs=False)

    # Generar HTML
    html = _build_html(stats, insights, chart_divs)

    # Guardar
    if output_path is None:
        from config.settings import PROCESSED_DIR
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        output_path = str(PROCESSED_DIR / f"informe_competitivo_{timestamp}.html")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    return output_path


def _build_html(stats: dict, insights: list[dict], chart_divs: dict) -> str:
    """Construye el HTML completo del informe."""
    timestamp = datetime.now().strftime("%d/%m/%Y %H:%M")

    insights_html = ""
    category_icons = {
        "pricing": "💰", "fees": "🏷️", "operations": "🚚",
        "marketing": "📢", "strategy": "🎯", "data": "📊",
    }
    for i, insight in enumerate(insights, 1):
        icon = category_icons.get(insight.get("category", ""), "📌")
        insights_html += f"""
        <div class="insight-card">
            <h3>{icon} Insight #{i}: {insight['title']}</h3>
            <div class="insight-section">
                <strong>📋 Hallazgo:</strong>
                <p>{insight['finding']}</p>
            </div>
            <div class="insight-section">
                <strong>⚡ Impacto:</strong>
                <p>{insight['impact']}</p>
            </div>
            <div class="insight-section">
                <strong>✅ Recomendación:</strong>
                <p>{insight['recommendation']}</p>
            </div>
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Informe de Inteligencia Competitiva - Delivery CDMX</title>
    <script src="https://cdn.plot.ly/plotly-latest.min.js"></script>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #f5f7fa;
            color: #333;
            line-height: 1.6;
        }}
        .container {{ max-width: 1200px; margin: 0 auto; padding: 20px; }}
        header {{
            background: linear-gradient(135deg, #FF441F 0%, #FF6B4A 100%);
            color: white;
            padding: 40px 20px;
            text-align: center;
        }}
        header h1 {{ font-size: 2em; margin-bottom: 10px; }}
        header p {{ font-size: 1.1em; opacity: 0.9; }}
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
            margin: 30px 0;
        }}
        .stat-card {{
            background: white;
            border-radius: 10px;
            padding: 20px;
            text-align: center;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
        }}
        .stat-card .number {{ font-size: 2em; font-weight: bold; color: #FF441F; }}
        .stat-card .label {{ color: #666; font-size: 0.9em; margin-top: 5px; }}
        section {{ margin: 40px 0; }}
        section h2 {{
            font-size: 1.5em;
            color: #222;
            margin-bottom: 20px;
            padding-bottom: 10px;
            border-bottom: 3px solid #FF441F;
        }}
        .chart-container {{
            background: white;
            border-radius: 10px;
            padding: 20px;
            margin: 20px 0;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
        }}
        .chart-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(550px, 1fr));
            gap: 20px;
        }}
        .insight-card {{
            background: white;
            border-radius: 10px;
            padding: 25px;
            margin: 15px 0;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
            border-left: 4px solid #FF441F;
        }}
        .insight-card h3 {{ color: #222; margin-bottom: 15px; font-size: 1.2em; }}
        .insight-section {{ margin: 10px 0; }}
        .insight-section p {{ margin-top: 5px; color: #555; }}
        footer {{
            text-align: center;
            padding: 30px;
            color: #999;
            font-size: 0.85em;
            border-top: 1px solid #eee;
            margin-top: 40px;
        }}
        @media (max-width: 768px) {{
            .chart-grid {{ grid-template-columns: 1fr; }}
            header h1 {{ font-size: 1.5em; }}
        }}
    </style>
</head>
<body>
    <header>
        <h1>Informe de Inteligencia Competitiva</h1>
        <p>Análisis comparativo: Rappi vs Uber Eats vs DiDi Food — CDMX</p>
        <p style="font-size: 0.9em; margin-top: 10px;">Generado: {timestamp}</p>
    </header>

    <div class="container">
        <!-- Stats Summary -->
        <div class="stats-grid">
            <div class="stat-card">
                <div class="number">{stats['platforms']}</div>
                <div class="label">Plataformas</div>
            </div>
            <div class="stat-card">
                <div class="number">{stats['addresses']}</div>
                <div class="label">Direcciones</div>
            </div>
            <div class="stat-card">
                <div class="number">{stats['stores']}</div>
                <div class="label">Tiendas</div>
            </div>
            <div class="stat-card">
                <div class="number">{stats['total_records']}</div>
                <div class="label">Registros Totales</div>
            </div>
            <div class="stat-card">
                <div class="number">{stats['success_rate']}%</div>
                <div class="label">Tasa de Éxito</div>
            </div>
        </div>

        <!-- Charts -->
        <section>
            <h2>Análisis Comparativo</h2>

            <div class="chart-container">
                {chart_divs.get('prices', '')}
            </div>

            <div class="chart-grid">
                <div class="chart-container">
                    {chart_divs.get('fee_heatmap', '')}
                </div>
                <div class="chart-container">
                    {chart_divs.get('fee_structure', '')}
                </div>
            </div>

            <div class="chart-container">
                {chart_divs.get('delivery_times', '')}
            </div>

            <div class="chart-grid">
                <div class="chart-container">
                    {chart_divs.get('total_price', '')}
                </div>
                <div class="chart-container">
                    {chart_divs.get('availability', '')}
                </div>
            </div>

            <div class="chart-container">
                {chart_divs.get('price_nse', '')}
            </div>
        </section>

        <!-- Insights -->
        <section>
            <h2>Top Insights Accionables</h2>
            {insights_html}
        </section>

        <!-- Methodology -->
        <section>
            <h2>Metodología</h2>
            <div class="chart-container">
                <p><strong>Fuente de datos:</strong> Scraping automatizado con Playwright (Python)</p>
                <p><strong>Plataformas:</strong> {', '.join(stats['platform_list'])}</p>
                <p><strong>Cobertura geográfica:</strong> {stats['addresses']} direcciones en CDMX ({', '.join(stats['zones'])})</p>
                <p><strong>Tiendas analizadas:</strong> {stats['stores']} (McDonald's, Burger King, Starbucks)</p>
                <p><strong>Métricas recolectadas:</strong> Precios de productos, delivery fee, service fee, tiempo de entrega, descuentos activos, disponibilidad</p>
                <p><strong>Nota:</strong> Los datos reflejan un snapshot puntual. Los precios y disponibilidad pueden variar por hora del día, día de la semana y demanda.</p>
            </div>
        </section>
    </div>

    <footer>
        <p>Competitive Intelligence System — Rappi AI Engineer Case</p>
        <p>Datos recolectados mediante scraping ético de información pública.</p>
    </footer>
</body>
</html>"""


if __name__ == "__main__":
    path = generate_report()
    print(f"Informe generado: {path}")
