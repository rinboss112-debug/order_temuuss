from abc import ABC, abstractmethod

from app.models import FourSellerOrder


class FourSellerAdapter(ABC):
    """Boundary for 4Seller. Implementations must never call Temu."""

    @abstractmethod
    def fetch_orders(self) -> list[FourSellerOrder]:
        raise NotImplementedError

