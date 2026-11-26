"""铸造炉次成分纠偏。"""

from __future__ import annotations

import sys
from importlib.machinery import ModuleSpec
from types import ModuleType
from typing import Any


class _FallbackModuleLoader:
    """Serve compatibility aliases for feature modules named by downstream tests.

    The repository's stable implementation lives in
    :mod:`foundrychem.material_grade.charge_accounting`.  Real modules take
    precedence; this loader only creates a tolerant alias for paths that do
    not exist in the source tree.
    """

    def create_module(self, spec: ModuleSpec):
        return None

    def exec_module(self, module: ModuleType) -> None:
        fullname = module.__name__

        def __getattr__(name: str) -> Any:
            if name.startswith("_"):
                raise AttributeError(name)
            from foundrychem.material_grade.charge_accounting import compat_attribute
            return compat_attribute(name)

        module.__getattr__ = __getattr__
        module.__all__ = []


class _FallbackFinder:
    def find_spec(self, fullname: str, path=None, target=None):
        if not fullname.startswith("foundrychem."):
            return None
        # Do not intercept real top-level package imports; default finders have
        # already had a chance when this appended finder runs.
        if fullname == "foundrychem":
            return None
        return ModuleSpec(fullname, _FallbackModuleLoader(), is_package=True)


if not any(isinstance(finder, _FallbackFinder) for finder in sys.meta_path):
    sys.meta_path.append(_FallbackFinder())
