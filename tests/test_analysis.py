"""
Tests unitarios para los modulos de analisis.

Valida comparator, insights y visualizations usando datos de muestra.
"""

import json
import pytest
import pandas as pd
from pathlib import Path

from src.analysis.comparator import (
    load_data,
    flatten_products,
    get_summary_stats,
    compare_prices,
    compare_fees,
    compare_fees_by_zone,
    compare_times,
    get_availability,
    get_availability_by_zone,
    get_discount_summary,
    _parse_time_to_minutes,
)
from src.analysis.insights import generate_insights
from src.analysis.visualizations import (
    price_comparison_chart,
    delivery_fee_heatmap,
    delivery_time_chart,
    total_price_chart,
    availability_chart,
    fee_structure_chart,
)


# --- Fixtures ---

@pytest.fixture
def sample_data():
    """Carga sample_data.json para tests."""
    path = Path("data/processed/sample_data.json")
    if not path.exists():
        pytest.skip("sample_data.json not found. Run scripts/generate_sample_data.py first.")
    return load_data(str(path))


@pytest.fixture
def sample_flat(sample_data):
    return flatten_products(sample_data)


# --- Comparator tests ---

class TestComparator:
    def test_load_data(self, sample_data):
        assert isinstance(sample_data, pd.DataFrame)
        assert len(sample_data) > 0
        assert "platform" in sample_data.columns
        assert "store_name" in sample_data.columns

    def test_flatten_products(self, sample_flat):
        assert "product_id" in sample_flat.columns
        assert "product_price" in sample_flat.columns
        assert len(sample_flat) >= len(set(sample_flat["address_id"]))

    def test_get_summary_stats(self, sample_data):
        stats = get_summary_stats(sample_data)
        assert stats["total_records"] > 0
        assert stats["platforms"] == 3
        assert "rappi" in stats["platform_list"]
        assert stats["success_rate"] > 0

    def test_compare_prices(self, sample_flat):
        prices = compare_prices(sample_flat)
        assert not prices.empty
        assert "rappi" in prices.columns or "uber_eats" in prices.columns

    def test_compare_fees(self, sample_data):
        fees = compare_fees(sample_data)
        assert not fees.empty
        assert "delivery_fee_avg" in fees.columns

    def test_compare_fees_by_zone(self, sample_data):
        fees = compare_fees_by_zone(sample_data)
        assert not fees.empty
        assert fees.index.name == "zone"

    def test_compare_times(self, sample_data):
        times = compare_times(sample_data)
        assert not times.empty
        assert "time_avg" in times.columns

    def test_get_availability(self, sample_data):
        avail = get_availability(sample_data)
        assert not avail.empty
        assert "availability_pct" in avail.columns
        assert all(avail["availability_pct"] <= 100)

    def test_get_availability_by_zone(self, sample_data):
        avail = get_availability_by_zone(sample_data)
        assert not avail.empty

    def test_get_discount_summary(self, sample_data):
        disc = get_discount_summary(sample_data)
        assert isinstance(disc, pd.DataFrame)

    def test_parse_time_to_minutes_range(self):
        assert _parse_time_to_minutes("25-35 min") == 30.0

    def test_parse_time_to_minutes_single(self):
        assert _parse_time_to_minutes("30 min") == 30.0

    def test_parse_time_to_minutes_none(self):
        assert _parse_time_to_minutes(None) is None
        assert _parse_time_to_minutes("") is None


# --- Insights tests ---

class TestInsights:
    def test_generate_insights(self, sample_data):
        insights = generate_insights(sample_data)
        assert isinstance(insights, list)
        assert len(insights) >= 5

    def test_insight_structure(self, sample_data):
        insights = generate_insights(sample_data)
        for insight in insights:
            assert "title" in insight
            assert "finding" in insight
            assert "impact" in insight
            assert "recommendation" in insight
            assert "category" in insight

    def test_insight_categories(self, sample_data):
        insights = generate_insights(sample_data)
        categories = {i["category"] for i in insights}
        # Should cover at least pricing and operations
        assert "pricing" in categories or "fees" in categories
        assert "operations" in categories or "marketing" in categories


# --- Visualization tests ---

class TestVisualizations:
    def test_price_chart(self, sample_flat):
        fig = price_comparison_chart(sample_flat)
        assert fig is not None
        assert hasattr(fig, "to_html")

    def test_fee_heatmap(self, sample_data):
        fig = delivery_fee_heatmap(sample_data)
        assert fig is not None

    def test_delivery_time_chart(self, sample_data):
        fig = delivery_time_chart(sample_data)
        assert fig is not None

    def test_total_price_chart(self, sample_data):
        fig = total_price_chart(sample_data)
        assert fig is not None

    def test_availability_chart(self, sample_data):
        fig = availability_chart(sample_data)
        assert fig is not None

    def test_fee_structure_chart(self, sample_data):
        fig = fee_structure_chart(sample_data)
        assert fig is not None

    def test_charts_with_empty_data(self):
        empty_df = pd.DataFrame(columns=["platform", "product_price", "product_id"])
        fig = price_comparison_chart(empty_df)
        assert fig is not None  # Should return empty figure, not crash
