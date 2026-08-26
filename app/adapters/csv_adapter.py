import csv
import io
from collections import OrderedDict
from decimal import Decimal
from pathlib import Path

from app.adapters.base import FourSellerAdapter
from app.models import FourSellerOrder, OrderItem


class FourSellerCsvAdapter(FourSellerAdapter):
    """Reads a 4Seller order export. One row represents one order item."""

    REQUIRED_COLUMNS = {
        "order_id", "shop_id", "sku", "quantity", "item_price",
        "order_price", "currency", "item_title", "label_url",
    }

    def __init__(self, csv_path: Path):
        self.csv_path = csv_path

    def fetch_orders(self) -> list[FourSellerOrder]:
        if not self.csv_path.exists():
            raise FileNotFoundError(f"4Seller export not found: {self.csv_path}")

        with self.csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            return self.parse_stream(handle)

    @classmethod
    def parse_bytes(cls, content: bytes) -> list[FourSellerOrder]:
        return cls.parse_stream(io.StringIO(content.decode("utf-8-sig")))

    @classmethod
    def parse_stream(cls, handle) -> list[FourSellerOrder]:
        grouped: OrderedDict[tuple[str, str], dict] = OrderedDict()
        reader = csv.DictReader(handle)
        missing = cls.REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing CSV columns: {', '.join(sorted(missing))}")
        for line_number, row in enumerate(reader, start=2):
            try:
                key = (row["shop_id"].strip() or "default", row["order_id"].strip())
                if not key[1]:
                    raise ValueError("order_id is blank")
                item = OrderItem(
                    sku=row["sku"], quantity=int(row["quantity"]),
                    item_price=Decimal(row["item_price"]), title=row["item_title"].strip(),
                )
                if key not in grouped:
                    grouped[key] = {
                        "order_id": key[1], "shop_id": key[0],
                        "currency": row["currency"].strip() or "USD",
                        "order_price": Decimal(row["order_price"]),
                        "label_url": row["label_url"].strip(), "items": [],
                    }
                current = grouped[key]
                if current["label_url"] != row["label_url"].strip():
                    raise ValueError("multiple label_url values for the same order")
                if current["order_price"] != Decimal(row["order_price"]):
                    raise ValueError("multiple order_price values for the same order")
                if current["currency"] != (row["currency"].strip() or "USD"):
                    raise ValueError("multiple currency values for the same order")
                current["items"].append(item)
            except Exception as exc:
                raise ValueError(f"Invalid 4Seller CSV row {line_number}: {exc}") from exc
        return [FourSellerOrder.model_validate(value) for value in grouped.values()]
