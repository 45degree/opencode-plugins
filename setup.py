import os
from pathlib import Path
import sys

# PEP 517 may run the backend outside the source directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from setuptools import setup
from setuptools.command.bdist_wheel import bdist_wheel as _bdist_wheel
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


class _BdistWheel(_bdist_wheel):
    """Tag the wheel py3-none-<platform>.

    The native Clang runtime is loaded through ctypes, so the wheel does not
    depend on the CPython version or ABI; only the platform matters.  Without
    this override a wheel that reports extension modules is tagged cp315.
    """

    def get_tag(self):
        _implementation, _abi, platform = super().get_tag()
        return "py3", "none", platform


setup(
    distclass=_Distribution,
    cmdclass={"build_py": _BuildPy, "bdist_wheel": _BdistWheel},
)
