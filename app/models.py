from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class ProcessingStatus(StrEnum):
    DONE = "DONE"
    REVIEW = "REVIEW"
    ERROR = "ERROR"
    PROCESSING = "PROCESSING"


class OrderItem(BaseModel):
    sku: str
    quantity: int = Field(gt=0)
    item_price: Decimal = Field(ge=0)
    title: str = ""

    @field_validator("sku")
    @classmethod
    def sku_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("SKU must not be blank")
        return value


class FourSellerOrder(BaseModel):
    order_id: str
    shop_id: str = "default"
    currency: str = "USD"
    order_price: Decimal = Field(ge=0)
    label_url: str
    items: list[OrderItem] = Field(min_length=1)

    @property
    def unique_key(self) -> str:
        return f"{self.shop_id.strip().lower()}:{self.order_id.strip()}"

    @field_validator("order_id", "shop_id", "label_url")
    @classmethod
    def required_text_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be blank")
        return value


class CatalogProduct(BaseModel):
    sku: str
    original_title: str
    image_url: str
    aliases: list[str] = Field(default_factory=list)


class ResolvedProduct(BaseModel):
    product: CatalogProduct | None
    confidence: float
    reason: str
