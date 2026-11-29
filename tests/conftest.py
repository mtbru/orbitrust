"""
Shared test hooks.

A scorer may need an optional dependency of requirements-ml.txt (for
example torch). Tests that run over every registered scorer then skip
that scorer, with the missing module named, instead of failing on a
machine without it. Only the modules of requirements-ml.txt count: any
other missing module, an ImportError of an installed module, or any
other error still fails.
"""

import re
import importlib.util
from pathlib import Path

import pytest

REQUIREMENTS_ML = Path(__file__).resolve().parents[1] / "requirements-ml.txt"
# Package names whose import name differs.
IMPORT_NAMES = {"scikit-learn": "sklearn"}


def optional_modules(path=REQUIREMENTS_ML):
    """Import names of the packages in requirements-ml.txt."""
    names = set()
    if not path.exists():
        return names
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        package = re.split(r"[<>=!~\[; ]", line, maxsplit=1)[0].lower()
        names.add(IMPORT_NAMES.get(package, package.replace("-", "_")))
    return names


OPTIONAL = optional_modules()


def missing_optional(error):
    """The missing optional module behind an ImportError, or None."""
    name = (getattr(error, "name", None) or "").split(".")[0]
    if name not in OPTIONAL:
        return None
    try:
        found = importlib.util.find_spec(name)
    except (ImportError, ValueError):
        found = None
    return name if found is None else None


@pytest.hookimpl(wrapper=True)
def pytest_pyfunc_call(pyfuncitem):
    try:
        return (yield)
    except ImportError as error:
        name = missing_optional(error)
        if name is None:
            raise
        pytest.skip(f"optional dependency {name!r} is not installed")
