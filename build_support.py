"""Bundle the native Clang runtime into the platform wheel.

The build is expected to run inside the Pixi environment.  This module copies
the Python clang bindings, libclang and the Clang resource headers into the
build tree so that the resulting wheel does not need a system LLVM
installation at run time.

On Windows the DLLs that libclang imports and Windows does not provide are
copied next to it, and the third-party license texts kept in licenses/ are
copied into the package.

Set CPP_ARCH_CHECK_PURE=1 to skip the native payload (useful for editable
installs and for generating a pure-Python development wheel).
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import re
import shutil
import struct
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
        "Part of the LLVM Project, under the Apache License 2.0 with LLVM "
        "Exceptions; the license text ships in cpp_arch_check/native/licenses/.\n",
        encoding="utf-8",
    )


_VC_RUNTIME_PREFIXES = ("msvcp", "vcruntime", "concrt", "vcomp", "vcamp", "vccorlib")


def _pe_imports(data: bytes) -> list[str]:
    """Return the DLL names a PE image imports, including delay-loaded ones."""

    def u32(position: int) -> int:
        return struct.unpack_from("<I", data, position)[0]

    def u16(position: int) -> int:
        return struct.unpack_from("<H", data, position)[0]

    pe = u32(0x3C)
    if data[pe : pe + 4] != b"PE\0\0":
        raise RuntimeError("not a PE image")
    section_count = u16(pe + 6)
    optional = pe + 24
    optional_size = u16(pe + 20)
    plus = u16(optional) == 0x20B
    directory_count = u32(optional + (108 if plus else 92))
    directories = optional + (112 if plus else 96)
    sections = []
    for index in range(section_count):
        _name, virtual_size, address, raw_size, raw_pointer = struct.unpack_from(
            "<8sIIII", data, optional + optional_size + 40 * index
        )
        sections.append((address, max(virtual_size, raw_size), raw_pointer))

    def offset(rva: int) -> int:
        for address, size, raw_pointer in sections:
            if address <= rva < address + size:
                return rva - address + raw_pointer
        raise RuntimeError(f"RVA {rva:#x} is outside every section")

    def cstring(rva: int) -> str:
        start = offset(rva)
        return data[start : data.index(b"\0", start)].decode("ascii")

    names = []
    # (data directory index, descriptor size, field holding the DLL name)
    for index, size, name_field in ((1, 20, 3), (13, 32, 1)):
        rva = u32(directories + 8 * index) if index < directory_count else 0
        if not rva:
            continue
        position = offset(rva)
        while True:
            entry = struct.unpack_from("<" + "I" * (size // 4), data, position)
            if not any(entry):
                break
            names.append(cstring(entry[name_field]))
            position += size
    return names


def _copy_dll_dependencies(
    native: Path, search: list[Path], system: list[Path]
) -> None:
    """Copy next to libclang.dll every DLL it needs that Windows does not provide.

    ctypes loads libclang.dll with LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR, so a
    dependency in the same directory is found without changing the PATH.
    The Visual C++ runtime counts as "not provided" because a plain Python
    installation ships only part of it.  Anything that is neither a Windows
    component nor available in ``search`` fails the build.
    """
    bundled = {item.name.lower(): item for item in native.glob("*.dll")}
    pending = [bundled["libclang.dll"]]
    while pending:
        for name in _pe_imports(pending.pop().read_bytes()):
            key = name.lower()
            if (
                key in bundled
                or key == "ucrtbase.dll"
                or key.startswith(("api-ms-win-", "ext-ms-"))
            ):
                continue
            if not key.startswith(_VC_RUNTIME_PREFIXES) and any(
                (directory / name).is_file() for directory in system
            ):
                continue
            source = next(
                (
                    directory / name
                    for directory in search
                    if (directory / name).is_file()
                ),
                None,
            )
            if source is None:
                raise RuntimeError(
                    f"libclang imports {name}, which is neither a Windows "
                    "component nor present in " + ", ".join(map(str, search))
                )
            # Keep the file name spelling of the environment, not of the
            # import table, which may differ in case.
            target = native / source.name
            shutil.copy2(source, target)
            print(f"bundled {name} (imported by the native Clang runtime)")
            bundled[key] = target
            pending.append(target)


def _copy_licenses(package: Path) -> None:
    """Ship every third-party license text; each wheel carries the whole set."""
    source = Path(__file__).resolve().parent / "licenses"
    if not source.is_dir():
        raise RuntimeError(f"missing {source}, which holds the license texts")
    # A stale build tree from an earlier build may still hold the directory.
    shutil.copytree(source, package / "native" / "licenses", dirs_exist_ok=True)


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
    if libclang.suffix.lower() == ".dll":
        _copy_dll_dependencies(
            native,
            [prefix / "Library" / "bin"],
            [Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"],
        )
    _copy_resource_dir(resource, native)
    _copy_bindings(bindings, package)
    _copy_licenses(package)
