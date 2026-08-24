"""Shared fixtures and markers for integration tests."""

import shutil
import subprocess
from pathlib import Path

import pytest

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "exam_import"


def pytest_configure(config: pytest.Config) -> None:
    """Register custom markers for integration tests."""
    config.addinivalue_line("markers", "integration: real-file integration test")
    config.addinivalue_line(
        "markers",
        "requires_libreoffice: test requires LibreOffice headless binary",
    )


def _probe_libreoffice() -> bool:
    """Return True if LibreOffice headless is available on this machine."""
    binary = shutil.which("libreoffice") or shutil.which("soffice")
    if binary is None:
        return False
    try:
        result = subprocess.run(
            [binary, "--headless", "--version"],
            capture_output=True,
            timeout=15,
            shell=False,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return False


@pytest.fixture(scope="session")
def libreoffice_available() -> bool:
    """Session-scoped probe: is LibreOffice headless available?"""
    return _probe_libreoffice()


@pytest.fixture(scope="session")
def sample_pdf_path() -> Path:
    """Absolute path to the real PDF fixture."""
    path = FIXTURE_DIR / "sample_real.pdf"
    assert path.exists(), f"Missing fixture: {path}"
    return path


@pytest.fixture(scope="session")
def sample_docx_path() -> Path:
    """Absolute path to the real DOCX fixture."""
    path = FIXTURE_DIR / "sample_real.docx"
    assert path.exists(), f"Missing fixture: {path}"
    return path


@pytest.fixture(scope="session")
def sample_pdf_bytes(sample_pdf_path: Path) -> bytes:
    """Raw bytes of the real PDF fixture."""
    return sample_pdf_path.read_bytes()


@pytest.fixture(scope="session")
def sample_docx_bytes(sample_docx_path: Path) -> bytes:
    """Raw bytes of the real DOCX fixture."""
    return sample_docx_path.read_bytes()
