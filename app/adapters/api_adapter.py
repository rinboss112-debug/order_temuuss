from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.adapters.base import FourSellerAdapter
from app.models import FourSellerOrder


class FourSellerApiAdapter(FourSellerAdapter):
    """Configurable adapter for a private/partner 4Seller API contract.

    Expected response: either a JSON list or {"orders": [...]}, with each order
    already shaped like FourSellerOrder. Adjust `_map_order` when 4Seller issues
    the account-specific contract.
    """

    def __init__(self, base_url: str, token: str, orders_path: str, timeout: int = 30):
        if not base_url or not token:
            raise ValueError("4Seller API base URL and token are required")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.orders_path = orders_path
        self.timeout = timeout
        self.session = requests.Session()
        retry_adapter = HTTPAdapter(max_retries=Retry(
            total=2, backoff_factor=0.5, status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
        ))
        self.session.mount("https://", retry_adapter)
        self.session.mount("http://", retry_adapter)

    def fetch_orders(self) -> list[FourSellerOrder]:
        response = self.session.get(
            f"{self.base_url}/{self.orders_path.lstrip('/')}",
            headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload: Any = response.json()
        rows = payload.get("orders", []) if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise ValueError("Unexpected 4Seller API response; expected list or {'orders': list}")
        return [self._map_order(row) for row in rows]

    @staticmethod
    def _map_order(row: dict[str, Any]) -> FourSellerOrder:
        return FourSellerOrder.model_validate(row)
