import csv
import io
from datetime import datetime, timezone

from app.models import CatalogProduct, FourSellerOrder
from app.product_resolver import ProductResolver


CATALOG_REQUIRED_COLUMNS = {"sku", "original title", "image url"}


def parse_catalog_bytes(content: bytes) -> list[CatalogProduct]:
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    field_map = {(name or "").strip().lower(): name for name in (reader.fieldnames or [])}
    missing = CATALOG_REQUIRED_COLUMNS - field_map.keys()
    if missing:
        raise ValueError(f"Catalog thiếu cột: {', '.join(sorted(missing))}")

    products: list[CatalogProduct] = []
    for line_number, row in enumerate(reader, start=2):
        sku = (row.get(field_map["sku"]) or "").strip()
        if not sku:
            continue
        aliases_column = field_map.get("aliases")
        aliases_value = (row.get(aliases_column) or "") if aliases_column else ""
        try:
            products.append(CatalogProduct(
                sku=sku,
                original_title=(row.get(field_map["original title"]) or "").strip(),
                image_url=(row.get(field_map["image url"]) or "").strip(),
                aliases=[value.strip() for value in aliases_value.split("|") if value.strip()],
            ))
        except Exception as exc:
            raise ValueError(f"Catalog dòng {line_number} không hợp lệ: {exc}") from exc
    if not products:
        raise ValueError("Catalog không có sản phẩm hợp lệ")
    return products


def process_demo_orders(
    orders: list[FourSellerOrder],
    catalog: list[CatalogProduct],
    simulate_print_confirmation: bool,
    ledger: dict[str, list[dict]],
) -> tuple[list[dict], dict[str, int]]:
    """Cloud-safe demo: no HTTP label download and no physical printing."""
    resolver = ProductResolver()
    rows: list[dict] = []
    summary = {"fetched": len(orders), "done": 0, "review": 0, "error": 0, "skipped": 0}

    for order in orders:
        if order.unique_key in ledger:
            cached = [dict(row, Action="SKIPPED_DUPLICATE") for row in ledger[order.unique_key]]
            rows.extend(cached)
            summary["skipped"] += 1
            continue

        resolutions = [resolver.resolve(item, catalog) for item in order.items]
        unresolved = [
            f"{item.sku}: {resolution.reason}"
            for item, resolution in zip(order.items, resolutions, strict=True)
            if resolution.product is None
        ]
        if unresolved:
            status = "REVIEW"
            error_message = "; ".join(unresolved)
            print_status = "NOT_PRINTED"
        elif simulate_print_confirmation:
            status = "DONE"
            error_message = ""
            print_status = "SIMULATED_CONFIRMED"
        else:
            status = "REVIEW"
            error_message = "Cloud demo: label chưa được xác nhận in"
            print_status = "NOT_PRINTED"

        order_rows: list[dict] = []
        processed_at = datetime.now(timezone.utc).isoformat()
        for item_index, (item, resolution) in enumerate(
            zip(order.items, resolutions, strict=True), start=1
        ):
            product = resolution.product
            order_rows.append({
                "Processed At": processed_at,
                "Unique Key": order.unique_key,
                "Item Index": item_index,
                "Order ID": order.order_id,
                "Shop ID": order.shop_id,
                "SKU": item.sku,
                "Quantity": item.quantity,
                "Item Price": float(item.item_price),
                "Order Price": float(order.order_price),
                "Currency": order.currency,
                "Order Item Title": item.title,
                "Original Title": product.original_title if product else "",
                "Image URL": product.image_url if product else "",
                "Match Confidence": round(resolution.confidence * 100, 1),
                "Status": status,
                "Error Message": error_message,
                "Label Print Status": print_status,
                "Action": "PROCESSED",
            })
        ledger[order.unique_key] = [dict(row) for row in order_rows]
        rows.extend(order_rows)
        summary[status.lower()] += 1

    return rows, summary
