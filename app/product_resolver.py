import re
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import urlparse

from app.models import CatalogProduct, OrderItem, ResolvedProduct


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", value.lower()))


def valid_image_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


class ProductResolver:
    def __init__(self, title_threshold: float = 0.84, ambiguity_gap: float = 0.05):
        self.title_threshold = title_threshold
        self.ambiguity_gap = ambiguity_gap

    def resolve(self, item: OrderItem, catalog: list[CatalogProduct]) -> ResolvedProduct:
        exact = [product for product in catalog if normalize(product.sku) == normalize(item.sku)]
        if len(exact) == 1:
            product = exact[0]
            if not product.original_title or not valid_image_url(product.image_url):
                return ResolvedProduct(product=None, confidence=1.0, reason="SKU found but title/image URL is missing or invalid")
            return ResolvedProduct(product=product, confidence=1.0, reason="exact SKU")
        if len(exact) > 1:
            return ResolvedProduct(product=None, confidence=1.0, reason="duplicate SKU in catalog")
        if not item.title:
            return ResolvedProduct(product=None, confidence=0.0, reason="SKU not found and item title is blank")

        wanted = normalize(item.title)
        scored: list[tuple[float, CatalogProduct]] = []
        for product in catalog:
            candidates = [product.original_title, *product.aliases]
            score = max((SequenceMatcher(None, wanted, normalize(title)).ratio() for title in candidates if title), default=0)
            scored.append((score, product))
        scored.sort(key=lambda entry: entry[0], reverse=True)
        best_score, best = scored[0] if scored else (0.0, None)
        second_score = scored[1][0] if len(scored) > 1 else 0.0
        if best and best_score >= self.title_threshold and best_score - second_score >= self.ambiguity_gap:
            if best.original_title and valid_image_url(best.image_url):
                return ResolvedProduct(product=best, confidence=best_score, reason="title match")
        reason = "ambiguous title" if best_score >= self.title_threshold else "no confident SKU/title match"
        return ResolvedProduct(product=None, confidence=best_score, reason=reason)
