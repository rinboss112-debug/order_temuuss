from datetime import datetime, timezone

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

from app.models import CatalogProduct, FourSellerOrder, ResolvedProduct


SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
ORDER_HEADERS = [
    "Processed At", "Unique Key", "Item Index", "Order ID", "Shop ID", "SKU", "Quantity",
    "Item Price", "Order Price", "Currency", "Order Item Title", "Original Title",
    "Image URL", "Match Confidence", "Status", "Error Message", "Label Print Status",
]


class GoogleSheetMatcher:
    def __init__(self, service_account_file: str, spreadsheet_id: str,
                 catalog_range: str, orders_sheet: str):
        if not spreadsheet_id:
            raise ValueError("GOOGLE_SPREADSHEET_ID is required")
        credentials = Credentials.from_service_account_file(service_account_file, scopes=SCOPES)
        self.service = build("sheets", "v4", credentials=credentials, cache_discovery=False)
        self.spreadsheet_id = spreadsheet_id
        self.catalog_range = catalog_range
        self.orders_sheet = orders_sheet

    def load_catalog(self) -> list[CatalogProduct]:
        result = self.service.spreadsheets().values().get(
            spreadsheetId=self.spreadsheet_id, range=self.catalog_range
        ).execute()
        values = result.get("values", [])
        if not values:
            return []
        headers = {name.strip().lower(): index for index, name in enumerate(values[0])}
        required = {"sku", "original title", "image url"}
        missing = required - headers.keys()
        if missing:
            raise ValueError(f"Catalog is missing columns: {', '.join(sorted(missing))}")

        products = []
        for row in values[1:]:
            get = lambda name: row[headers[name]] if headers[name] < len(row) else ""
            sku = get("sku").strip()
            if not sku:
                continue
            aliases = [part.strip() for part in get("aliases").split("|") if part.strip()] if "aliases" in headers else []
            products.append(CatalogProduct(
                sku=sku, original_title=get("original title").strip(),
                image_url=get("image url").strip(), aliases=aliases,
            ))
        return products

    def append_order_rows(self, order: FourSellerOrder, resolutions: list[ResolvedProduct],
                          status: str, error_message: str, print_status: str) -> None:
        self._ensure_orders_header()
        timestamp = datetime.now(timezone.utc).isoformat()
        rows: list[list] = []
        for item_index, (item, resolution) in enumerate(
            zip(order.items, resolutions, strict=True), start=1
        ):
            product = resolution.product
            rows.append([
                timestamp, order.unique_key, item_index, order.order_id, order.shop_id, item.sku,
                item.quantity, str(item.item_price), str(order.order_price), order.currency,
                item.title, product.original_title if product else "",
                product.image_url if product else "", round(resolution.confidence, 4),
                status, error_message, print_status,
            ])
        existing = self.service.spreadsheets().values().get(
            spreadsheetId=self.spreadsheet_id, range=f"{self.orders_sheet}!A:Q"
        ).execute().get("values", [])
        positions: dict[tuple[str, int], int] = {}
        for sheet_row, values in enumerate(existing[1:], start=2):
            if len(values) >= 3:
                try:
                    positions[(values[1], int(values[2]))] = sheet_row
                except (TypeError, ValueError):
                    continue
        append_rows = []
        for item_index, row in enumerate(rows, start=1):
            sheet_row = positions.get((order.unique_key, item_index))
            if sheet_row:
                self.service.spreadsheets().values().update(
                    spreadsheetId=self.spreadsheet_id,
                    range=f"{self.orders_sheet}!A{sheet_row}:Q{sheet_row}",
                    valueInputOption="USER_ENTERED", body={"values": [row]},
                ).execute()
            else:
                append_rows.append(row)
        if append_rows:
            self.service.spreadsheets().values().append(
                spreadsheetId=self.spreadsheet_id,
                range=f"{self.orders_sheet}!A:Q",
                valueInputOption="USER_ENTERED",
                insertDataOption="INSERT_ROWS",
                body={"values": append_rows},
            ).execute()

    def _ensure_orders_header(self) -> None:
        target = f"{self.orders_sheet}!A1:Q1"
        result = self.service.spreadsheets().values().get(
            spreadsheetId=self.spreadsheet_id, range=target
        ).execute()
        if not result.get("values"):
            self.service.spreadsheets().values().update(
                spreadsheetId=self.spreadsheet_id, range=target,
                valueInputOption="RAW", body={"values": [ORDER_HEADERS]},
            ).execute()
