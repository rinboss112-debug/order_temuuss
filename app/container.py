from app.adapters import FourSellerApiAdapter, FourSellerCsvAdapter
from app.config import Settings
from app.database import OrderRepository
from app.label_manager import LabelManager
from app.order_processor import OrderProcessor
from app.product_resolver import ProductResolver
from app.sheet_matcher import GoogleSheetMatcher


def build_repository(settings: Settings) -> OrderRepository:
    return OrderRepository(settings.database_path)


def build_processor(settings: Settings, repository: OrderRepository) -> OrderProcessor:
    if settings.fourseller_adapter.lower() == "api":
        adapter = FourSellerApiAdapter(
            settings.fourseller_api_base_url, settings.fourseller_api_token,
            settings.fourseller_api_orders_path, settings.fourseller_api_timeout_seconds,
        )
    elif settings.fourseller_adapter.lower() == "csv":
        adapter = FourSellerCsvAdapter(settings.fourseller_csv_path)
    else:
        raise ValueError("FOURSELLER_ADAPTER must be csv or api")
    sheet = GoogleSheetMatcher(
        str(settings.google_service_account_file), settings.google_spreadsheet_id,
        settings.google_catalog_range, settings.google_orders_sheet,
    )
    labels = LabelManager(
        repository, settings.label_download_dir, settings.print_mode,
        settings.print_command, settings.print_timeout_seconds,
        settings.http_timeout_seconds, settings.allow_mock_print_confirmation,
    )
    return OrderProcessor(
        adapter, repository, sheet, ProductResolver(), labels,
        settings.max_retries, settings.processing_stale_seconds,
    )
