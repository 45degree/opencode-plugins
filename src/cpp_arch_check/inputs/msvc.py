"""Translate MSVC command lines into the arguments libclang accepts."""

import os
import platform
from pathlib import Path


# Options that only affect warnings, optimisation, debug info or the linker.
_IGNORED = {
    "/analyze",
    "/await",
    "/bigobj",
    "/fc",
    "/fs",
    "/hotpatch",
    "/j",
    "/kernel",
    "/ltcg",
    "/nologo",
    "/permissive-",
    "/sdl",
    "/showincludes",
    "/validate-charset",
    "/z7",
    "/zi",
}
# Families of ignored options: warnings, optimisation, calling conventions.
_IGNORED_PREFIXES = ("/w", "/o", "/eh", "/g", "/mp", "/rtc")
# Options whose value may follow a colon and is only used for warnings or ABI
# details libclang infers from the target.
_DROPPED_PREFIXES = (
    "/guard:",
    "/diagnostics:",
    "/constexpr:",
    "/zc:",
    "/external:w",
)
_UNSUPPORTED_PREFIXES = (
    "/yu",
    "/yc",
    "/reference",
    "/headerunit",
    "/ifcoutput",
    "/interface",
    "/internalpartition",
)
_ARCH = {
    "x86": "i686",
    "x64": "x86_64",
    "amd64": "x86_64",
    "arm64": "aarch64",
    "arm64ec": "aarch64",
}
_STANDARDS = {
    "c11": "c11",
    "c17": "c17",
    "c++14": "c++14",
    "c++17": "c++17",
    "c++20": "c++20",
    "c++23": "c++23",
    "c++latest": "c++23",
}
_ARCHITECTURES = {
    "avx": ("-mavx",),
    "avx2": ("-mavx2",),
    "avx512": ("-mavx512f",),
    "avx512f": ("-mavx512f",),
    "sse2": ("-msse2",),
}
_RUNTIMES = {
    "/md": "dll",
    "/mdd": "dll_dbg",
    "/mt": "static",
    "/mtd": "static_dbg",
}


def _target() -> str:
    architecture = os.environ.get("VSCMD_ARG_TGT_ARCH")
    if architecture is None:
        architecture = platform.machine() if os.name == "nt" else "x86_64"
    return f"{_ARCH.get(architecture.lower(), architecture)}-pc-windows-msvc"


def _include_directories() -> tuple[str, ...]:
    value = os.environ.get("INCLUDE", "")
    return tuple(item for item in value.split(os.pathsep) if item)


def _value(arguments: list[str], index: int, width: int) -> tuple[str, int]:
    """Return the value of an option and the next index to read."""
    argument = arguments[index]
    if len(argument) > width:
        return argument[width:], index + 1
    if index + 1 >= len(arguments):
        raise ValueError(f"missing {argument} value")
    return arguments[index + 1], index + 2


def msvc_arguments(arguments: list[str], resource_dir: Path | None) -> tuple[str, ...]:
    """Return libclang arguments for one ``cl`` command line."""
    if any("\0" in argument for argument in arguments):
        raise ValueError("arguments must be an array of strings")
    filtered = [
        "--no-default-config",
        "-target",
        _target(),
        "-fms-extensions",
        "-fms-compatibility-version=19.40",
    ]
    index = 1
    while index < len(arguments):
        argument = arguments[index]
        lowered = argument.lower()
        if lowered == "/link":
            break
        if argument.startswith(("@", "-")):
            raise ValueError(f"unsupported compiler argument: {argument}")
        if not argument.startswith("/"):
            filtered.append(argument)
            index += 1
            continue
        # RTTI comes before the /g calling-convention family.
        if lowered == "/gr":
            filtered.append("-frtti")
            index += 1
            continue
        if lowered == "/gr-":
            filtered.append("-fno-rtti")
            index += 1
            continue
        if lowered.startswith("/external:i"):
            value, index = _value(arguments, index, 11)
            filtered.extend(("-isystem", value))
            continue
        if lowered.startswith("/fp:"):
            index += 1
            continue
        if lowered.startswith("/fp"):
            raise ValueError(f"unsupported compiler argument: {argument}")
        if lowered.startswith(_DROPPED_PREFIXES):
            index += 1
            continue
        if lowered.startswith(_UNSUPPORTED_PREFIXES):
            raise ValueError(f"unsupported compiler argument: {argument}")
        if lowered.startswith("/std:"):
            standard = _STANDARDS.get(lowered.partition(":")[2])
            if standard is None:
                raise ValueError(f"unsupported compiler argument: {argument}")
            filtered.append(f"-std={standard}")
            index += 1
            continue
        if lowered.startswith("/arch:"):
            value = lowered.partition(":")[2]
            if value not in _ARCHITECTURES:
                raise ValueError(f"unsupported compiler argument: {argument}")
            filtered.extend(_ARCHITECTURES[value])
            index += 1
            continue
        if lowered in {"/utf-8", "/utf8"}:
            filtered.extend(("-finput-charset=UTF-8", "-fexec-charset=UTF-8"))
            index += 1
            continue
        if lowered.startswith("/source-charset:"):
            filtered.append(f"-finput-charset={argument.partition(':')[2]}")
            index += 1
            continue
        if lowered.startswith("/execution-charset:"):
            filtered.append(f"-fexec-charset={argument.partition(':')[2]}")
            index += 1
            continue
        if lowered.startswith("/i"):
            value, index = _value(arguments, index, 2)
            filtered.append(f"-I{value}")
            continue
        if lowered.startswith("/d"):
            value, index = _value(arguments, index, 2)
            filtered.append(f"-D{value}")
            continue
        if lowered.startswith("/u"):
            value, index = _value(arguments, index, 2)
            filtered.append(f"-U{value}")
            continue
        if lowered.startswith("/fi"):
            value, index = _value(arguments, index, 3)
            filtered.extend(("-include", value))
            continue
        if lowered.startswith(("/fo", "/fe", "/fd")):
            _, index = _value(arguments, index, 3)
            continue
        if lowered in {"/tp", "/tc"}:
            filtered.extend(("-x", "c++" if lowered == "/tp" else "c"))
            index += 1
            continue
        if lowered.startswith(("/tp", "/tc")):
            value, index = _value(arguments, index, 3)
            filtered.extend(("-x", "c++" if lowered.startswith("/tp") else "c", value))
            continue
        if lowered in _RUNTIMES:
            filtered.append(f"-fms-runtime-lib={_RUNTIMES[lowered]}")
            index += 1
            continue
        if lowered.startswith("/ehs-c-"):
            filtered.append("-fno-exceptions")
            index += 1
            continue
        if (
            lowered == "/c"
            or lowered in _IGNORED
            or lowered.startswith(_IGNORED_PREFIXES)
        ):
            index += 1
            continue
        raise ValueError(f"unsupported compiler argument: {argument}")
    # The project's own /I entries come first, as MSVC searches them first.
    for directory in _include_directories():
        filtered.extend(("-isystem", directory))
    if resource_dir is not None:
        filtered.insert(0, f"-resource-dir={resource_dir}")
    return tuple(filtered)
