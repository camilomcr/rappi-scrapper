"""
Dashboard de Inteligencia Competitiva — Streamlit.

Visualiza datos de scraping de plataformas de delivery en CDMX.
Entry point para HuggingFace Spaces.

Uso local:
    streamlit run app.py
"""

import json
import subprocess
import sys
import threading
from pathlib import Path

import pandas as pd
import streamlit as st

# Importar modulos de analisis
from src.analysis.comparator import (
    load_data,
    flatten_products,
    get_summary_stats,
    compare_prices,
    compare_fees,
    compare_fees_by_zone,
    compare_times,
    compare_times_by_zone,
    get_availability,
    get_availability_by_zone,
    get_discount_summary,
)
from src.analysis.visualizations import (
    price_comparison_chart,
    delivery_fee_heatmap,
    delivery_time_chart,
    total_price_chart,
    availability_chart,
    fee_structure_chart,
    price_by_nse_chart,
    PLATFORM_LABELS,
)
from src.analysis.insights import generate_insights

# --- Page Config ---
st.set_page_config(
    page_title="Competitive Intelligence — Delivery CDMX",
    page_icon="🛵",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- Data Loading ---
DATA_DIR = Path("data/processed")


@st.cache_data(ttl=300)
def load_all_data():
    """Carga datos con cache de 5 min."""
    df = load_data()
    df_flat = flatten_products(df)
    stats = get_summary_stats(df)
    insights = generate_insights(df)
    return df, df_flat, stats, insights


def get_available_files():
    """Lista archivos de datos disponibles."""
    files = sorted(DATA_DIR.glob("competitive_data_*.json"), reverse=True)
    files += sorted(DATA_DIR.glob("sample_data.json"), reverse=True)
    return [f.name for f in files]


# --- Sidebar ---
st.sidebar.title("🛵 Competitive Intelligence")
st.sidebar.markdown("**Rappi vs Uber Eats vs DiDi Food**")
st.sidebar.markdown("---")

# Dataset selector
available = get_available_files()
if available:
    selected_file = st.sidebar.selectbox(
        "Dataset",
        available,
        index=0,
        help="Selecciona el dataset a analizar",
    )
    data_path = str(DATA_DIR / selected_file)
else:
    st.error("No hay datos disponibles. Ejecuta el scraper primero: `python run_scraper.py`")
    st.stop()

# Load data
try:
    df = load_data(data_path)
    df_flat = flatten_products(df)
    stats = get_summary_stats(df)
    insights = generate_insights(df)
except Exception as e:
    st.error(f"Error cargando datos: {e}")
    st.stop()

# Filters
st.sidebar.markdown("### Filtros")

platforms = st.sidebar.multiselect(
    "Plataformas",
    options=stats["platform_list"],
    default=stats["platform_list"],
    format_func=lambda x: PLATFORM_LABELS.get(x, x),
)

zones = st.sidebar.multiselect(
    "Zonas",
    options=stats["zones"],
    default=stats["zones"],
)

stores = df["store_name"].unique().tolist()
selected_stores = st.sidebar.multiselect(
    "Tiendas",
    options=stores,
    default=stores,
)

# Apply filters
mask = (
    df["platform"].isin(platforms)
    & df["zone"].isin(zones)
    & df["store_name"].isin(selected_stores)
)
df_filtered = df[mask]

mask_flat = (
    df_flat["platform"].isin(platforms)
    & df_flat["zone"].isin(zones)
    & df_flat["store_name"].isin(selected_stores)
)
df_flat_filtered = df_flat[mask_flat]

st.sidebar.markdown("---")
st.sidebar.markdown(
    f"📊 **{len(df_filtered)}** registros | "
    f"**{df_filtered['platform'].nunique()}** plataformas"
)

# --- Main Content ---
st.title("📊 Dashboard de Inteligencia Competitiva")
st.markdown("Análisis comparativo de plataformas de delivery en la Ciudad de México")

# --- KPIs ---
col1, col2, col3, col4, col5 = st.columns(5)

successful = int((df_filtered["error"].isna()).sum())
total = len(df_filtered)
success_rate = (successful / total * 100) if total > 0 else 0

avg_delivery_fee = df_filtered[df_filtered["delivery_fee"].notna()]["delivery_fee"].mean()
avg_total_price = df_filtered[df_filtered["total_price"].notna()]["total_price"].mean()

col1.metric("Plataformas", df_filtered["platform"].nunique())
col2.metric("Direcciones", df_filtered["address_id"].nunique())
col3.metric("Tasa de Éxito", f"{success_rate:.0f}%")
col4.metric("Fee Promedio", f"${avg_delivery_fee:.0f}" if pd.notna(avg_delivery_fee) else "N/A")
col5.metric("Ticket Promedio", f"${avg_total_price:.0f}" if pd.notna(avg_total_price) else "N/A")

st.markdown("---")

# --- Tabs ---
tab_charts, tab_insights, tab_data, tab_screenshots, tab_report, tab_scraper = st.tabs([
    "📈 Visualizaciones", "💡 Insights", "📋 Datos", "📸 Screenshots", "📄 Informe", "🕷️ Scraper"
])

# --- Tab: Charts ---
with tab_charts:
    st.subheader("Comparación de Precios")
    st.plotly_chart(price_comparison_chart(df_flat_filtered), use_container_width=True)

    col_left, col_right = st.columns(2)
    with col_left:
        st.subheader("Estructura de Fees")
        st.plotly_chart(fee_structure_chart(df_filtered), use_container_width=True)
    with col_right:
        st.subheader("Delivery Fee por Zona")
        st.plotly_chart(delivery_fee_heatmap(df_filtered), use_container_width=True)

    st.subheader("Tiempos de Entrega")
    st.plotly_chart(delivery_time_chart(df_filtered), use_container_width=True)

    col_left2, col_right2 = st.columns(2)
    with col_left2:
        st.subheader("Precio Total Comparativo")
        st.plotly_chart(total_price_chart(df_filtered), use_container_width=True)
    with col_right2:
        st.subheader("Disponibilidad por Zona")
        st.plotly_chart(availability_chart(df_filtered), use_container_width=True)

    st.subheader("Precios por Nivel Socioeconómico")
    st.plotly_chart(price_by_nse_chart(df_flat_filtered), use_container_width=True)

# --- Tab: Insights ---
with tab_insights:
    st.subheader("🎯 Top Insights Accionables")
    st.markdown(
        "Cada insight incluye el hallazgo, su impacto estimado y una recomendación concreta."
    )

    category_icons = {
        "pricing": "💰", "fees": "🏷️", "operations": "🚚",
        "marketing": "📢", "strategy": "🎯", "data": "📊",
    }

    for i, insight in enumerate(insights, 1):
        icon = category_icons.get(insight.get("category", ""), "📌")
        with st.expander(f"{icon} Insight #{i}: {insight['title']}", expanded=(i <= 3)):
            st.markdown(f"**📋 Hallazgo:**")
            st.info(insight["finding"])
            st.markdown(f"**⚡ Impacto:**")
            st.warning(insight["impact"])
            st.markdown(f"**✅ Recomendación:**")
            st.success(insight["recommendation"])

# --- Tab: Data ---
with tab_data:
    st.subheader("Explorador de Datos")

    data_view = st.radio(
        "Vista",
        ["Resumen por tienda", "Detalle de productos", "Datos crudos"],
        horizontal=True,
    )

    if data_view == "Resumen por tienda":
        summary = df_filtered[df_filtered["store_available"] == True].groupby(
            ["platform", "store_name"]
        ).agg(
            registros=("address_id", "count"),
            delivery_fee_avg=("delivery_fee", "mean"),
            service_fee_avg=("service_fee", "mean"),
            total_price_avg=("total_price", "mean"),
        ).round(2).reset_index()
        summary["platform"] = summary["platform"].map(PLATFORM_LABELS)
        st.dataframe(summary, use_container_width=True, hide_index=True)

    elif data_view == "Detalle de productos":
        prod_view = df_flat_filtered[df_flat_filtered["product_price"].notna()][[
            "platform", "zone", "nse", "store_name", "product_name",
            "product_price", "product_original_price", "delivery_fee", "total_price",
        ]].copy()
        prod_view["platform"] = prod_view["platform"].map(PLATFORM_LABELS)
        st.dataframe(prod_view, use_container_width=True, hide_index=True)

    else:
        st.dataframe(df_filtered, use_container_width=True, hide_index=True)

    # Download buttons
    st.markdown("### Descargar Datos")
    col_dl1, col_dl2 = st.columns(2)
    with col_dl1:
        csv_data = df_filtered.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "⬇️ Descargar CSV",
            csv_data,
            "competitive_data.csv",
            "text/csv",
        )
    with col_dl2:
        json_str = df_filtered.to_json(orient="records", force_ascii=False, indent=2)
        st.download_button(
            "⬇️ Descargar JSON",
            json_str,
            "competitive_data.json",
            "application/json",
        )

    # Stats table
    st.markdown("### Estadísticas de Fees y Tiempos")
    col_fees, col_times = st.columns(2)
    with col_fees:
        st.markdown("**Fees por Plataforma**")
        fees_df = compare_fees(df_filtered)
        if not fees_df.empty:
            fees_df.index = [PLATFORM_LABELS.get(i, i) for i in fees_df.index]
            st.dataframe(fees_df, use_container_width=True)
    with col_times:
        st.markdown("**Tiempos por Plataforma**")
        times_df = compare_times(df_filtered)
        if not times_df.empty:
            times_df.index = [PLATFORM_LABELS.get(i, i) for i in times_df.index]
            st.dataframe(times_df, use_container_width=True)

    # Discounts
    st.markdown("### Promociones Activas")
    disc = get_discount_summary(df_filtered)
    if not disc.empty:
        disc["platform"] = disc["platform"].map(PLATFORM_LABELS)
        st.dataframe(disc, use_container_width=True, hide_index=True)

# --- Tab: Screenshots ---
with tab_screenshots:
    st.subheader("📸 Capturas de Pantalla — Evidencia de Scraping")
    st.markdown(
        "Screenshots automaticos tomados durante cada ejecucion del scraper como evidencia "
        "del contenido visible en cada plataforma."
    )

    SCREENSHOTS_DIR = Path("data/screenshots")

    if not SCREENSHOTS_DIR.exists() or not list(SCREENSHOTS_DIR.glob("*.png")):
        st.info(
            "No hay screenshots disponibles. Se generan automaticamente al ejecutar el scraper "
            "desde la pestana **Scraper** o con `python run_scraper.py`."
        )
    else:
        screenshots = sorted(SCREENSHOTS_DIR.glob("*.png"), reverse=True)

        # Parse metadata from filenames: {platform}_{status}_{address_id}_{store_id}_{timestamp}.png
        screenshot_data = []
        for ss in screenshots:
            name = ss.stem  # filename without extension
            parts = name.split("_")
            platform = parts[0] if parts else "unknown"
            # Status is the second part (success, error, notfound)
            status = parts[1] if len(parts) > 1 else "unknown"
            # Try to extract timestamp from the end (format: YYYY-MM-DD_HH-MM-SS)
            timestamp_str = ""
            if len(parts) >= 2:
                # Last 2 parts are date and time
                timestamp_str = "_".join(parts[-2:]) if len(parts) >= 3 else parts[-1]

            screenshot_data.append({
                "path": ss,
                "filename": ss.name,
                "platform": platform,
                "status": status,
                "timestamp": timestamp_str,
                "size_kb": round(ss.stat().st_size / 1024, 1),
            })

        # Filters
        col_f1, col_f2, col_f3 = st.columns(3)
        with col_f1:
            platforms_available = sorted(set(s["platform"] for s in screenshot_data))
            platform_filter = st.multiselect(
                "Plataforma",
                options=platforms_available,
                default=platforms_available,
                format_func=lambda x: PLATFORM_LABELS.get(x, x.title()),
                key="ss_platform_filter",
            )
        with col_f2:
            statuses_available = sorted(set(s["status"] for s in screenshot_data))
            status_labels = {"success": "Exitoso", "error": "Error", "notfound": "No encontrado"}
            status_filter = st.multiselect(
                "Estado",
                options=statuses_available,
                default=statuses_available,
                format_func=lambda x: status_labels.get(x, x.title()),
                key="ss_status_filter",
            )
        with col_f3:
            st.metric("Total screenshots", len(screenshots))

        # Apply filters
        filtered_ss = [
            s for s in screenshot_data
            if s["platform"] in platform_filter and s["status"] in status_filter
        ]

        st.markdown(f"Mostrando **{len(filtered_ss)}** de {len(screenshot_data)} screenshots")

        # Display in grid (2 columns)
        if filtered_ss:
            # Pagination
            page_size = 10
            total_pages = max(1, (len(filtered_ss) + page_size - 1) // page_size)
            page = st.number_input(
                "Pagina", min_value=1, max_value=total_pages, value=1, key="ss_page"
            )
            start = (page - 1) * page_size
            end = start + page_size
            page_ss = filtered_ss[start:end]

            for i in range(0, len(page_ss), 2):
                cols = st.columns(2)
                for j, col in enumerate(cols):
                    idx = i + j
                    if idx >= len(page_ss):
                        break
                    ss = page_ss[idx]
                    with col:
                        status_emoji = {
                            "success": "✅", "error": "❌", "notfound": "⚠️"
                        }.get(ss["status"], "📷")
                        platform_label = PLATFORM_LABELS.get(ss["platform"], ss["platform"].title())
                        st.markdown(
                            f"**{status_emoji} {platform_label}** — "
                            f"`{ss['filename']}` ({ss['size_kb']} KB)"
                        )
                        st.image(str(ss["path"]), use_container_width=True)

            st.caption(f"Pagina {page} de {total_pages}")
        else:
            st.warning("No hay screenshots que coincidan con los filtros seleccionados.")

# --- Tab: Report ---
with tab_report:
    st.subheader("📄 Generar Informe HTML")
    st.markdown(
        "Genera un informe ejecutivo standalone con todas las visualizaciones "
        "e insights embebidos. El archivo HTML se puede abrir en cualquier navegador."
    )

    if st.button("🔄 Generar Informe", type="primary"):
        with st.spinner("Generando informe..."):
            try:
                from src.analysis.report_generator import generate_report
                report_path = generate_report(filepath=data_path)
                st.success(f"Informe generado: `{report_path}`")

                with open(report_path, "r", encoding="utf-8") as f:
                    html_content = f.read()

                st.download_button(
                    "⬇️ Descargar Informe HTML",
                    html_content.encode("utf-8"),
                    "informe_competitivo.html",
                    "text/html",
                )
            except Exception as e:
                st.error(f"Error generando informe: {e}")

    st.markdown("---")
    st.markdown(
        "**Nota:** El informe incluye los mismos datos y visualizaciones que este dashboard, "
        "pero en un formato portable que no requiere servidor."
    )

# --- Tab: Scraper ---
with tab_scraper:
    st.subheader("🕷️ Ejecutar Scraping")
    st.markdown(
        "Configura y ejecuta el scraper directamente desde el dashboard. "
        "Los resultados se guardan automáticamente y podrás verlos en las otras pestañas."
    )

    # Initialize session state
    if "scraper_running" not in st.session_state:
        st.session_state.scraper_running = False
    if "scraper_logs" not in st.session_state:
        st.session_state.scraper_logs = []
    if "scraper_finished" not in st.session_state:
        st.session_state.scraper_finished = False

    # --- Config form ---
    st.markdown("### Configuración")
    col_cfg1, col_cfg2 = st.columns(2)

    with col_cfg1:
        scraper_platforms = st.multiselect(
            "Plataformas a scrapear",
            options=["rappi", "uber_eats", "didi_food"],
            default=["rappi"],
            format_func=lambda x: PLATFORM_LABELS.get(x, x),
            disabled=st.session_state.scraper_running,
        )
        max_addresses = st.slider(
            "Máx. direcciones",
            min_value=1,
            max_value=25,
            value=3,
            help="Número máximo de direcciones a scrapear",
            disabled=st.session_state.scraper_running,
        )

    with col_cfg2:
        scraper_zones = st.multiselect(
            "Filtrar por zonas (opcional)",
            options=["centro", "norte", "sur", "oriente", "poniente"],
            default=[],
            help="Dejar vacío para usar todas las zonas",
            disabled=st.session_state.scraper_running,
        )
        headed_mode = st.checkbox(
            "Modo visible (headed)",
            value=False,
            help="Muestra el navegador durante el scraping",
            disabled=st.session_state.scraper_running,
        )

    # Estimate
    n_platforms = len(scraper_platforms)
    n_stores = 3  # mcdonalds, burger_king, starbucks
    n_combos = n_platforms * max_addresses * n_stores
    est_minutes = n_combos * 0.5  # ~30s per combo
    st.info(
        f"**Estimación:** {n_combos} combinaciones "
        f"({n_platforms} plataformas × {max_addresses} direcciones × {n_stores} tiendas) "
        f"— ~{est_minutes:.0f} min"
    )

    # --- Run / Stop buttons ---
    col_btn1, col_btn2, col_btn3 = st.columns([1, 1, 2])

    with col_btn1:
        run_clicked = st.button(
            "▶️ Ejecutar Scraper",
            type="primary",
            disabled=st.session_state.scraper_running or not scraper_platforms,
        )

    with col_btn2:
        clear_clicked = st.button(
            "🗑️ Limpiar Logs",
            disabled=st.session_state.scraper_running,
        )

    if clear_clicked:
        st.session_state.scraper_logs = []
        st.session_state.scraper_finished = False
        st.rerun()

    if run_clicked and not st.session_state.scraper_running:
        st.session_state.scraper_running = True
        st.session_state.scraper_logs = []
        st.session_state.scraper_finished = False

        # Build command
        cmd = [sys.executable, "run_scraper.py"]
        cmd += ["--platforms"] + scraper_platforms
        cmd += ["--max-addresses", str(max_addresses)]
        if scraper_zones:
            cmd += ["--zones"] + scraper_zones
        if headed_mode:
            cmd.append("--headed")

        st.session_state.scraper_logs.append(f"$ {' '.join(cmd)}\n")

        # Run subprocess and capture output
        log_container = st.empty()
        status_container = st.status("Ejecutando scraper...", expanded=True)

        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                cwd=str(Path(__file__).parent),
                encoding="utf-8",
                errors="replace",
            )

            with status_container:
                log_area = st.empty()
                for line in process.stdout:
                    st.session_state.scraper_logs.append(line)
                    # Keep last 200 lines for display
                    display_logs = st.session_state.scraper_logs[-200:]
                    log_area.code("".join(display_logs), language="log")

                process.wait()

            if process.returncode == 0:
                st.session_state.scraper_logs.append("\n✅ Scraping completado exitosamente.\n")
                status_container.update(label="Scraping completado", state="complete")
            else:
                st.session_state.scraper_logs.append(
                    f"\n❌ Scraping terminó con código de error: {process.returncode}\n"
                )
                status_container.update(label="Scraping con errores", state="error")

        except Exception as e:
            st.session_state.scraper_logs.append(f"\n❌ Error ejecutando scraper: {e}\n")
            status_container.update(label="Error", state="error")

        finally:
            st.session_state.scraper_running = False
            st.session_state.scraper_finished = True
            # Clear cache so new data is loaded
            st.cache_data.clear()

        st.rerun()

    # Show previous logs
    if st.session_state.scraper_logs and not st.session_state.scraper_running:
        st.markdown("### Logs")
        st.code("".join(st.session_state.scraper_logs[-200:]), language="log")

    if st.session_state.scraper_finished:
        st.success(
            "Scraping finalizado. Selecciona el nuevo dataset en el sidebar "
            "y navega a las pestañas de Visualizaciones o Insights para ver los resultados."
        )
        if st.button("🔄 Recargar Dashboard"):
            st.cache_data.clear()
            st.rerun()
