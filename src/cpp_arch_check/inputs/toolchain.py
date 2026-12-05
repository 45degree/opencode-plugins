"""Ask the compiler named by a compile entry for its own include paths."""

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
    """The include search paths a compiler reports for itself."""

    includes: tuple[str, ...] = ()
    frameworks: tuple[str, ...] = ()


_TOOLCHAINS: dict[tuple[str, int], Toolchain | None] = {}


def _executable(driver: str, directory: Path) -> Path | None:
    path = Path(driver)
    if path.is_absolute():
        return path.resolve() if path.is_file() else None
    if len(path.parts) > 1:
        candidate = directory / path
        return candidate.resolve() if candidate.is_file() else None
    found = shutil.which(driver)
    return Path(found).resolve() if found is not None else None


def _search_paths(output: str, directory: Path) -> Toolchain | None:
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
    return Toolchain(tuple(includes), tuple(frameworks))


def _query(executable: Path, directory: Path) -> Toolchain | None:
    """Ask the compiler for its default include search paths."""
    try:
        run = subprocess.run(
            [str(executable), "-E", "-v", "-x", "c++", "-"],
            cwd=directory,
            input="",
            capture_output=True,
            text=True,
            timeout=20,
            env={
                key: value
                for key, value in os.environ.items()
                if key not in _INCLUDE_ENVIRONMENT
            },
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if run.returncode != 0:
        return None
    return _search_paths(run.stderr, directory)


def toolchain_paths(driver: str, directory: Path) -> Toolchain:
    """Return the compiler's own search paths, once per compiler on disk.

    The database names the compiler that built the project; its default paths
    are the ones its translation units need, and libclang does not know them.
    Only Clang drivers are asked: libclang shares their target and builtin
    headers, while another compiler's standard library may target a different
    ABI and fail to parse.
    """
    executable = _executable(driver, directory)
    if executable is None or "clang" not in executable.stem.lower():
        return Toolchain()
    try:
        key = (str(executable), executable.stat().st_mtime_ns)
    except OSError:
        return Toolchain()
    if key not in _TOOLCHAINS:
        _TOOLCHAINS[key] = _query(executable, directory)
    return _TOOLCHAINS[key] or Toolchain()
