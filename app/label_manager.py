import hashlib
import os
import shlex
import subprocess
from pathlib import Path
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.database import OrderRepository


class PrintUncertainError(RuntimeError):
    """The job may have reached the printer; automatic reprint is unsafe."""


class LabelManager:
    def __init__(self, repository: OrderRepository, download_dir: Path, print_mode: str,
                 print_command: str, print_timeout: int, http_timeout: int,
                 allow_mock_confirmation: bool):
        self.repository = repository
        self.download_dir = download_dir
        self.print_mode = print_mode.lower()
        self.print_command = print_command
        self.print_timeout = print_timeout
        self.http_timeout = http_timeout
        self.allow_mock_confirmation = allow_mock_confirmation
        self.http = requests.Session()
        retry_adapter = HTTPAdapter(max_retries=Retry(
            total=2, backoff_factor=0.5, status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
        ))
        self.http.mount("https://", retry_adapter)
        self.http.mount("http://", retry_adapter)

    def download(self, unique_key: str, label_url: str) -> tuple[Path, str]:
        if not label_url:
            raise ValueError("shipping label URL/path is missing")
        parsed = urlparse(label_url)
        if parsed.scheme in {"http", "https"}:
            response = self.http.get(label_url, timeout=self.http_timeout)
            response.raise_for_status()
            content = response.content
        elif parsed.scheme == "file":
            content = Path(parsed.path.lstrip("/") if parsed.netloc else parsed.path).read_bytes()
        else:
            content = Path(label_url).read_bytes()
        if not content:
            raise ValueError("downloaded label is empty")
        if not content.lstrip().startswith(b"%PDF"):
            raise ValueError("shipping label is not a PDF")
        digest = hashlib.sha256(content).hexdigest()
        safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in unique_key)
        path = self.download_dir / f"{safe_name}-{digest[:12]}.pdf"
        if not path.exists():
            path.write_bytes(content)
        return path, digest

    def print_once(self, unique_key: str, label_path: Path, label_hash: str) -> str:
        existing = self.repository.get_print_job(unique_key, label_hash)
        if existing:
            if existing["status"] == "CONFIRMED":
                return existing["printer_receipt"] or "already-confirmed"
            if existing["status"] in {"SENDING", "UNCERTAIN"}:
                raise PrintUncertainError("existing print job is uncertain; manual verification required")
            if existing["status"] == "FAILED_AFTER_SEND":
                raise PrintUncertainError("previous print may have been sent; automatic reprint blocked")
        elif not self.repository.create_print_job(unique_key, label_hash, str(label_path)):
            raise PrintUncertainError("print job was claimed concurrently")

        if self.print_mode == "disabled":
            self.repository.update_print_job(unique_key, label_hash, "FAILED_BEFORE_SEND", error="printing disabled")
            raise RuntimeError("printing is disabled")
        if self.print_mode == "mock":
            if not self.allow_mock_confirmation:
                self.repository.update_print_job(unique_key, label_hash, "FAILED_BEFORE_SEND", error="mock confirmation disabled")
                raise RuntimeError("mock printing cannot confirm success; set production PRINT_MODE")
            receipt = f"mock-confirmed:{label_hash[:12]}"
            self.repository.update_print_job(unique_key, label_hash, "CONFIRMED", receipt=receipt)
            return receipt
        if self.print_mode != "command" or not self.print_command:
            self.repository.update_print_job(unique_key, label_hash, "FAILED_BEFORE_SEND", error="invalid print config")
            raise RuntimeError("PRINT_MODE=command and PRINT_COMMAND are required")

        self.repository.update_print_job(unique_key, label_hash, "SENDING")
        try:
            rendered_command = self.print_command.format(file=str(label_path))
            command = rendered_command if os.name == "nt" else shlex.split(rendered_command)
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=self.print_timeout, check=False)
        except Exception as exc:
            self.repository.update_print_job(unique_key, label_hash, "UNCERTAIN", error=str(exc))
            raise PrintUncertainError(f"printer result is uncertain: {exc}") from exc
        if result.returncode != 0:
            error = (result.stderr or result.stdout or f"exit {result.returncode}").strip()
            self.repository.update_print_job(unique_key, label_hash, "FAILED_AFTER_SEND", error=error)
            raise PrintUncertainError(f"print command failed after dispatch: {error}")
        receipt = (result.stdout or "print-command-exit-0").strip()[:500]
        self.repository.update_print_job(unique_key, label_hash, "CONFIRMED", receipt=receipt)
        return receipt
