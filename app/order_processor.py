import logging
from urllib.parse import urlsplit, urlunsplit

from app.adapters.base import FourSellerAdapter
from app.database import OrderRepository
from app.label_manager import LabelManager, PrintUncertainError
from app.models import FourSellerOrder, ProcessingStatus
from app.product_resolver import ProductResolver
from app.sheet_matcher import GoogleSheetMatcher

logger = logging.getLogger(__name__)


class OrderProcessor:
    def __init__(self, adapter: FourSellerAdapter, repository: OrderRepository,
                 sheet: GoogleSheetMatcher, resolver: ProductResolver,
                 label_manager: LabelManager, max_retries: int = 3,
                 processing_stale_seconds: int = 900):
        self.adapter = adapter
        self.repository = repository
        self.sheet = sheet
        self.resolver = resolver
        self.label_manager = label_manager
        self.max_retries = max_retries
        self.processing_stale_seconds = processing_stale_seconds

    def run(self) -> dict:
        orders = self.adapter.fetch_orders()
        catalog = self.sheet.load_catalog()
        summary = {"fetched": len(orders), "done": 0, "review": 0, "error": 0, "skipped": 0}
        for order in orders:
            result = self.process_order(order, catalog)
            summary[result] += 1
        return summary

    def process_order(self, order: FourSellerOrder, catalog: list) -> str:
        payload = order.model_dump(mode="json")
        parsed_label = urlsplit(payload["label_url"])
        if parsed_label.scheme in {"http", "https"}:
            payload["label_url"] = urlunsplit((
                parsed_label.scheme, parsed_label.netloc, parsed_label.path, "", ""
            ))
        claim = self.repository.claim(
            order.unique_key, order.order_id, order.shop_id,
            payload, self.max_retries, self.processing_stale_seconds,
        )
        if claim != "CLAIMED":
            self.repository.log("ORDER_SKIPPED", claim, order.unique_key, order.order_id)
            return "skipped"
        self.repository.log("ORDER_CLAIMED", "Processing started", order.unique_key, order.order_id)

        try:
            resolutions = [self.resolver.resolve(item, catalog) for item in order.items]
            unresolved = [
                f"{item.sku}: {resolution.reason}"
                for item, resolution in zip(order.items, resolutions, strict=True)
                if resolution.product is None
            ]
            for item, resolution in zip(order.items, resolutions, strict=True):
                self.repository.log(
                    "ITEM_MATCH", resolution.reason, order.unique_key, order.order_id, item.sku,
                    {"confidence": resolution.confidence},
                )
            if unresolved:
                message = "; ".join(unresolved)
                self.sheet.append_order_rows(order, resolutions, "REVIEW", message, "NOT_PRINTED")
                self.repository.set_status(order.unique_key, ProcessingStatus.REVIEW, message)
                return "review"

            label_path, label_hash = self.label_manager.download(order.unique_key, order.label_url)
            self.repository.log("LABEL_DOWNLOADED", str(label_path), order.unique_key, order.order_id,
                                details={"sha256": label_hash})
            receipt = self.label_manager.print_once(order.unique_key, label_path, label_hash)
            self.repository.log("LABEL_PRINT_CONFIRMED", receipt, order.unique_key, order.order_id,
                                details={"sha256": label_hash})
            self.sheet.append_order_rows(order, resolutions, "DONE", "", "CONFIRMED")
            self.repository.set_status(order.unique_key, ProcessingStatus.DONE)
            return "done"
        except PrintUncertainError as exc:
            message = str(exc)
            self.repository.log("LABEL_PRINT_UNCERTAIN", message, order.unique_key, order.order_id)
            try:
                self.sheet.append_order_rows(order, resolutions, "REVIEW", message, "UNCERTAIN")
            except Exception as sheet_exc:
                combined = f"{message}; sheet update failed: {type(sheet_exc).__name__}: {sheet_exc}"[:2000]
                self.repository.set_status(order.unique_key, ProcessingStatus.ERROR, combined)
                self.repository.log("SHEET_UPDATE_ERROR", combined, order.unique_key, order.order_id)
                return "error"
            self.repository.set_status(order.unique_key, ProcessingStatus.REVIEW, message)
            return "review"
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"[:2000]
            logger.exception("Order %s failed", order.unique_key)
            self.repository.set_status(order.unique_key, ProcessingStatus.ERROR, message)
            self.repository.log("ORDER_ERROR", message, order.unique_key, order.order_id)
            return "error"
