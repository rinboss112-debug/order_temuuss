from pathlib import Path

from app.adapters.csv_adapter import FourSellerCsvAdapter
from app.demo_service import parse_catalog_bytes, process_demo_orders


def sample_data():
    orders = FourSellerCsvAdapter.parse_bytes(Path("samples/4seller_orders.csv").read_bytes())
    catalog = parse_catalog_bytes(Path("samples/catalog.csv").read_bytes())
    return orders, catalog


def test_cloud_demo_requires_print_confirmation_for_done():
    orders, catalog = sample_data()
    rows, summary = process_demo_orders(orders, catalog, False, {})
    assert summary["review"] == 1
    assert all(row["Status"] == "REVIEW" for row in rows)


def test_cloud_demo_can_simulate_done_and_skip_duplicate():
    orders, catalog = sample_data()
    ledger = {}
    rows, summary = process_demo_orders(orders, catalog, True, ledger)
    assert summary["done"] == 1
    assert all(row["Label Print Status"] == "SIMULATED_CONFIRMED" for row in rows)

    duplicate_rows, duplicate_summary = process_demo_orders(orders, catalog, True, ledger)
    assert duplicate_summary["skipped"] == 1
    assert all(row["Action"] == "SKIPPED_DUPLICATE" for row in duplicate_rows)
