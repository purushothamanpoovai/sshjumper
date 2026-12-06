"""Optional library checks: report why an import failed instead of hiding it."""

from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

from sshjumper_cli import ui

VENDOR = Path(__file__).resolve().parent.parent / "vendor"
_REPORTED: set[str] = set()
_CACHE: dict[str, str | None] = {}


def vendor_python() -> str | None:
    """Python version the vendored compiled libraries were built for (e.g. '3.14')."""
    marker = VENDOR / ".python-version"
    if marker.is_file():
        return marker.read_text().strip() or None
    for so in VENDOR.glob("**/*.cpython-3*.so"):
        match = re.search(r"cpython-3(\d+)", so.name)
        if match:
            return f"3.{match.group(1)}"
    return None


def running_python() -> str:
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def mismatch() -> str | None:
    """Text describing a vendor/Python version mismatch, or None."""
    built = vendor_python()
    if built and built != running_python():
        return f"vendor/ was built for Python {built}, this is Python {running_python()}"
    return None


def import_problem(module: str) -> str | None:
    """None if ``module`` imports, else a one-line reason."""
    if module in _CACHE:
        return _CACHE[module]
    try:
        importlib.import_module(module)
        problem = None
    except ImportError as exc:
        problem = mismatch() or f"{type(exc).__name__}: {exc}"
    except Exception as exc:  # a broken library can raise anything at import time
        problem = f"{type(exc).__name__}: {exc}"
    _CACHE[module] = problem
    return problem


def warn(feature: str, problem: str) -> None:
    """Print a dependency warning once per run (stderr)."""
    if feature in _REPORTED:
        return
    _REPORTED.add(feature)
    ui.end_line()
    print(
        ui.paint(f"⚠ {feature} unavailable: {problem}", ui.YELLOW, ui.BOLD)
        + "\n  Fix: run ./install-vendor.sh in the sshjumper folder.",
        file=sys.stderr,
        flush=True,
    )


def require(feature: str, module: str) -> bool:
    """True if ``module`` imports; otherwise warn and return False."""
    problem = import_problem(module)
    if problem:
        warn(feature, problem)
        return False
    return True
