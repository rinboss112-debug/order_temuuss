from app.models import CatalogProduct, OrderItem
from app.product_resolver import ProductResolver


def catalog():
    return [
        CatalogProduct(sku="ABC-1", original_title="Blue Cotton Shirt", image_url="https://img/1.jpg"),
        CatalogProduct(sku="XYZ-2", original_title="Red Baseball Cap", image_url="https://img/2.jpg"),
    ]


def test_exact_sku_wins():
    result = ProductResolver().resolve(OrderItem(sku="abc-1", quantity=1, item_price=10), catalog())
    assert result.product is not None
    assert result.product.sku == "ABC-1"
    assert result.confidence == 1


def test_missing_sku_and_title_goes_to_review():
    result = ProductResolver().resolve(OrderItem(sku="NOPE", quantity=1, item_price=10), catalog())
    assert result.product is None

