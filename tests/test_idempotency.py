from pathlib import Path

from app.database import OrderRepository
from app.models import ProcessingStatus


def test_done_order_is_not_claimed_again(tmp_path: Path):
    repo = OrderRepository(tmp_path / "orders.db")
    assert repo.claim("shop:1", "1", "shop", {}) == "CLAIMED"
    repo.set_status("shop:1", ProcessingStatus.DONE)
    assert repo.claim("shop:1", "1", "shop", {}) == "SKIP_DONE"


def test_print_job_is_unique(tmp_path: Path):
    repo = OrderRepository(tmp_path / "orders.db")
    assert repo.create_print_job("shop:1", "hash", "label.pdf") is True
    assert repo.create_print_job("shop:1", "hash", "label.pdf") is False


def test_manual_retry_does_not_remove_print_job(tmp_path: Path):
    repo = OrderRepository(tmp_path / "orders.db")
    repo.claim("shop:1", "1", "shop", {})
    repo.set_status("shop:1", ProcessingStatus.REVIEW, "check printer")
    repo.create_print_job("shop:1", "hash", "label.pdf")
    assert repo.allow_manual_retry("shop:1") is True
    assert repo.get_print_job("shop:1", "hash") is not None
