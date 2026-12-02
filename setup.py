import os
from pathlib import Path
import sys

# PEP 517 may run the backend outside the source directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py
from setuptools.dist import Distribution


class _Distribution(Distribution):
    """Mark the wheel as platform-specific when native Clang is bundled."""

    def has_ext_modules(self):
        return os.environ.get("CPP_ARCH_CHECK_PURE") != "1"


class _BuildPy(_build_py):
    def run(self):
        super().run()
        from build_support import bundle

        bundle(Path(self.build_lib))


setup(distclass=_Distribution, cmdclass={"build_py": _BuildPy})
