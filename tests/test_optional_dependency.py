"""
The conftest hook that skips a test when a scorer needs an optional
dependency that is not installed, shown with stand-in scorers.
"""

import pytest
import numpy as np

import conftest
from test_engine import building_mask, simulate
from orbitrust import cells, scoring


class NeedsMissingModule(scoring.Scorer):
    """Imports a module that does not exist when it scores."""

    name = "needs_missing_module"

    def score(self, stack, masks):
        import orbitrust_test_module_that_does_not_exist  # noqa: F401

        return np.zeros((len(stack.times), len(masks)))


class Broken(scoring.Scorer):
    name = "broken"

    def score(self, stack, masks):
        raise AssertionError("a real failure")


class ImportsAMissingName(scoring.Scorer):
    name = "imports_a_missing_name"

    def score(self, stack, masks):
        from numpy import name_that_numpy_does_not_have  # noqa: F401

        return np.zeros((len(stack.times), len(masks)))


def through_the_hook(scorer):
    """Score a small stack inside the hook, as pytest would."""
    stack, _, _ = simulate(step_at=None)
    masks = cells.cells_to_pixels(building_mask()[None])
    hook = conftest.pytest_pyfunc_call(None)
    next(hook)
    try:
        scorer.score(stack, masks)
    except Exception as error:  # noqa: BLE001  (handed to the hook)
        hook.throw(error)


MISSING = "orbitrust_test_module_that_does_not_exist"


def test_the_optional_modules_come_from_requirements_ml():
    assert {"torch", "torchvision", "sklearn", "segmentation_models_pytorch"} <= conftest.OPTIONAL
    assert "numpy" not in conftest.OPTIONAL


def test_missing_optional_module_skips_with_its_name(monkeypatch):
    monkeypatch.setattr(conftest, "OPTIONAL", conftest.OPTIONAL | {MISSING})
    with pytest.raises(pytest.skip.Exception, match=MISSING):
        through_the_hook(NeedsMissingModule())


def test_a_missing_module_that_is_not_optional_still_fails():
    with pytest.raises(ModuleNotFoundError, match=MISSING):
        through_the_hook(NeedsMissingModule())


def test_a_real_failure_still_fails():
    with pytest.raises(AssertionError, match="a real failure"):
        through_the_hook(Broken())


def test_a_missing_name_in_an_installed_module_still_fails():
    with pytest.raises(ImportError):
        through_the_hook(ImportsAMissingName())


def test_a_missing_orbitrust_module_still_fails():
    error = ModuleNotFoundError("no module", name="orbitrust.not_here")
    assert conftest.missing_optional(error) is None
