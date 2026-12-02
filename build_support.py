"""Bundle the native Clang runtime into the platform wheel.

The build is expected to run inside the Pixi environment.  This module copies
the Python clang bindings, libclang and the Clang resource headers into the
build tree so that the resulting wheel does not need a system LLVM
installation at run time.

Set CPP_ARCH_CHECK_PURE=1 to skip the native payload (useful for editable
installs and for generating a pure-Python development wheel).
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import re
import shutil
import sys
from pathlib import Path


_LIBCLANG_NAMES = ("libclang.so", "libclang.dylib", "libclang.dll")


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    if not value:
        return None
    path = Path(value)
    if not path.exists():
        raise RuntimeError(f"{name} points to a missing path: {path}")
    return path


def _version_key(name: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", name)) or (0,)


def _find_resource_dir(prefix: Path) -> Path | None:
    explicit = _env_path("CPP_ARCH_CHECK_CLANG_RESOURCE_DIR")
    if explicit is not None:
        return explicit if (explicit / "include" / "stddef.h").is_file() else None
    candidates = []
    for root in (
        prefix / "lib" / "clang",
        prefix / "Library" / "lib" / "clang",
    ):
        if not root.is_dir():
            continue
        for item in root.iterdir():
            if (item / "include" / "stddef.h").is_file():
                candidates.append(item)
    return max(candidates, key=lambda item: _version_key(item.name), default=None)


def _find_libclang(prefix: Path) -> Path | None:
    explicit = _env_path("CPP_ARCH_CHECK_LIBCLANG_FILE")
    if explicit is not None:
        return explicit
    for name in _LIBCLANG_NAMES:
        candidate = prefix / "lib" / name
        if candidate.is_file():
            return candidate
    for pattern in ("libclang.so*", "libclang.*.dylib", "libclang.dll"):
        for candidate in sorted((prefix / "lib").glob(pattern)):
            if candidate.is_file() and not candidate.name.endswith(".a"):
                return candidate
    library_bin = prefix / "Library" / "bin"
    for candidate in sorted(library_bin.glob("libclang*.dll")):
        if candidate.is_file():
            return candidate
    return None


def _find_python_clang() -> Path | None:
    explicit = _env_path("CPP_ARCH_CHECK_PYTHON_CLANG")
    if explicit is not None:
        return explicit if (explicit / "cindex.py").is_file() else None
    spec = importlib.util.find_spec("clang")
    if spec is None or not spec.submodule_search_locations:
        return None
    path = Path(next(iter(spec.submodule_search_locations)))
    return path if (path / "cindex.py").is_file() else None


def _target_lib_name(source: Path) -> str:
    name = source.name
    if ".so" in name:
        return "libclang.so"
    if name.endswith(".dylib"):
        return "libclang.dylib"
    if name.endswith(".dll"):
        return "libclang.dll"
    raise RuntimeError(f"unrecognised libclang file: {source}")


def _copy_libclang(source: Path, native: Path) -> None:
    target = native / _target_lib_name(source)
    shutil.copy2(source.resolve(), target)


def _copy_resource_dir(source: Path, native: Path) -> None:
    """Copy only the builtin headers; runtime archives are not needed by libclang."""
    target = native / "clang" / source.name
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source / "include", target / "include")


def _copy_bindings(source: Path, package: Path) -> None:
    vendor = package / "_vendor"
    target = vendor / "clang"
    if target.exists():
        shutil.rmtree(target)
    vendor.mkdir(parents=True, exist_ok=True)
    (vendor / "__init__.py").write_text(
        '"""Third-party Python packages bundled with cpp-arch-check."""\n',
        encoding="utf-8",
    )
    shutil.copytree(
        source,
        target,
        ignore=shutil.ignore_patterns("__pycache__", "native", "*.pyc"),
    )
    cindex = target / "cindex.py"
    text = cindex.read_text(encoding="utf-8")
    # The upstream binding uses absolute imports; make the vendored copy
    # importable below cpp_arch_check._vendor.
    text = text.replace("import clang.enumerations", "from . import enumerations")
    text = text.replace("clang.enumerations.", "enumerations.")
    cindex.write_text(text, encoding="utf-8")
    try:
        version = importlib.metadata.version("clang")
    except importlib.metadata.PackageNotFoundError:
        try:
            version = importlib.metadata.version("python-clang")
        except importlib.metadata.PackageNotFoundError:
            version = "unknown"
    (target / "VENDORED.txt").write_text(
        f"Vendored from the Python clang bindings, version {version}.\n"
        "See LLVM-LICENSE.TXT in cpp_arch_check/native.\n",
        encoding="utf-8",
    )


def _copy_license(package: Path, source: Path | None) -> None:
    candidates = []
    if source is not None:
        candidates.append(source / "LICENSE.TXT")
        candidates.extend(source.parent.glob("clang-*.dist-info/licenses/LICENSE.TXT"))
        candidates.extend(source.parent.glob("libclang-*.dist-info/LICENSE.TXT"))
    candidates.extend(
        (
            Path(sys.prefix) / "share" / "licenses" / "libclang" / "LICENSE.TXT",
            Path(sys.prefix) / "share" / "licenses" / "clang" / "LICENSE.TXT",
        )
    )
    for candidate in candidates:
        if candidate.is_file():
            shutil.copy2(candidate, package / "native" / "LLVM-LICENSE.TXT")
            return


def bundle(build_lib: Path) -> None:
    """Copy native Clang and the Python bindings into build_lib."""
    if os.environ.get("CPP_ARCH_CHECK_PURE") == "1":
        return

    package = build_lib / "cpp_arch_check"
    native = package / "native"
    native.mkdir(parents=True, exist_ok=True)
    prefix = Path(sys.prefix)

    libclang = _find_libclang(prefix)
    resource = _find_resource_dir(prefix)
    bindings = _find_python_clang()
    missing = [
        name
        for name, value in (
            ("libclang", libclang),
            ("Clang resource headers", resource),
            ("Python clang bindings", bindings),
        )
        if value is None
    ]
    if missing:
        raise RuntimeError(
            "cannot build a self-contained wheel; missing "
            + ", ".join(missing)
            + ". Run inside the Pixi environment or set "
            "CPP_ARCH_CHECK_LIBCLANG_FILE, CPP_ARCH_CHECK_CLANG_RESOURCE_DIR "
            "and CPP_ARCH_CHECK_PYTHON_CLANG."
        )

    assert libclang is not None and resource is not None and bindings is not None
    _copy_libclang(libclang, native)
    _copy_resource_dir(resource, native)
    _copy_bindings(bindings, package)
    _copy_license(package, bindings)
