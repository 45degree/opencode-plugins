"""Ask the compiler named by a compile entry for its target and include paths."""

import os
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess


_SEARCH_START = "#include <...> search starts here:"
_SEARCH_END = "End of search list."
_FRAMEWORK = "(framework directory)"
# The shell's include variables are not the compiler's defaults.
_INCLUDE_ENVIRONMENT = {
    "CPATH",
    "C_INCLUDE_PATH",
    "CPLUS_INCLUDE_PATH",
    "OBJC_INCLUDE_PATH",
    "OBJCPLUS_INCLUDE_PATH",
}


@dataclass(frozen=True)
class Toolchain:
    """What a compiler reports about itself: target and include search paths."""

    triple: str | None = None
    includes: tuple[str, ...] = ()
    frameworks: tuple[str, ...] = ()


_TOOLCHAINS: dict[tuple[str, int], Toolchain] = {}
_OPERATING_SYSTEMS = {
    "windows": "windows",
    "mingw": "windows",
    "darwin": "darwin",
    "macosx": "darwin",
    "macos": "darwin",
    "android": "android",
    "linux": "linux",
    "freebsd": "freebsd",
    "emscripten": "emscripten",
    "wasi": "wasi",
}
_ARCHITECTURES = {
    "arm64": "aarch64",
    "amd64": "x86_64",
    "i386": "x86",
    "i486": "x86",
    "i586": "x86",
    "i686": "x86",
}


def same_target(first: str | None, second: str | None) -> bool:
    """Whether two triples describe the same architecture, OS and ABI.

    ``x86_64-linux-gnu`` and ``x86_64-unknown-linux-gnu`` are the same target;
    ``x86_64-w64-mingw32`` and ``x86_64-pc-windows-msvc`` are not.
    """
    if not first or not second:
        return False
    return _target_parts(first) == _target_parts(second)


def _target_parts(triple: str) -> tuple[str, str, str]:
    lowered = triple.lower()
    architecture = lowered.split("-")[0]
    architecture = _ARCHITECTURES.get(architecture, architecture)
    operating_system = next(
        (
            _OPERATING_SYSTEMS[name]
            for name in _OPERATING_SYSTEMS
            if name in lowered
        ),
        "",
    )
    environment = (
        "msvc"
        if "msvc" in lowered
        else "gnu"
        if "gnu" in lowered or "mingw" in lowered
        else ""
    )
    return architecture, operating_system, environment


def _executable(driver: str, directory: Path) -> Path | None:
    path = Path(driver)
    if path.is_absolute():
        return path.resolve() if path.is_file() else None
    if len(path.parts) > 1:
        candidate = directory / path
        return candidate.resolve() if candidate.is_file() else None
    found = shutil.which(driver)
    return Path(found).resolve() if found is not None else None


def _environment() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if key not in _INCLUDE_ENVIRONMENT
    }


def _run(executable: Path, arguments: list[str], directory: Path):
    try:
        run = subprocess.run(
            [str(executable), *arguments],
            cwd=directory,
            input="",
            capture_output=True,
            text=True,
            timeout=20,
            env=_environment(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return run if run.returncode == 0 else None


def _search_paths(
    output: str, directory: Path
) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """Parse the angle-bracket block of ``clang -E -v`` output."""
    if _SEARCH_START not in output or _SEARCH_END not in output:
        return None
    block = output.split(_SEARCH_START, 1)[1].split(_SEARCH_END, 1)[0]
    includes, frameworks = [], []
    for line in block.splitlines():
        item = line.strip()
        framework = item.endswith(_FRAMEWORK)
        if framework:
            item = item[: -len(_FRAMEWORK)].strip()
        if not item:
            continue
        path = Path(item)
        if not path.is_absolute():
            path = directory / path
        (frameworks if framework else includes).append(str(path.resolve()))
    return tuple(includes), tuple(frameworks)


def _probe(executable: Path, directory: Path) -> Toolchain:
    triple = None
    if run := _run(executable, ["-dumpmachine"], directory):
        triple = run.stdout.strip() or None
    includes, frameworks = (), ()
    if run := _run(executable, ["-E", "-v", "-x", "c++", "-"], directory):
        parsed = _search_paths(run.stderr, directory)
        if parsed is not None:
            includes, frameworks = parsed
    return Toolchain(triple, includes, frameworks)


def toolchain_paths(driver: str, directory: Path) -> Toolchain:
    """Return the compiler's target and search paths, once per compiler on disk.

    The database names the compiler that built the project; its target and
    default paths are the ones its translation units need, and libclang does
    not know them. The caller applies the target, so a MinGW standard library
    is parsed as MinGW even when libclang itself targets MSVC.
    """
    executable = _executable(driver, directory)
    if executable is None:
        return Toolchain()
    try:
        key = (str(executable), executable.stat().st_mtime_ns)
    except OSError:
        return Toolchain()
    if key not in _TOOLCHAINS:
        _TOOLCHAINS[key] = _probe(executable, directory)
    return _TOOLCHAINS[key]
