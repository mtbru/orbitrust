"""
Scorer implementations; importing this package registers them all.

Every module in this folder is imported, so a new scorer only needs a
file here with a class decorated by orbitrust.scoring.register.
"""

import pkgutil
import importlib

__all__ = [module.name for module in pkgutil.iter_modules(__path__)]

for name in __all__:
    importlib.import_module(f"{__name__}.{name}")
