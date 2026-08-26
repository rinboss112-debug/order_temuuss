from pathlib import Path

from app.adapters.csv_adapter import FourSellerCsvAdapter


def test_groups_multiple_items_into_one_order():
    orders = FourSellerCsvAdapter(Path("samples/4seller_orders.csv")).fetch_orders()
    assert len(orders) == 1
    assert orders[0].unique_key == "temu-us-main:TMU-10001"
    assert len(orders[0].items) == 2
    assert orders[0].items[1].quantity == 2

