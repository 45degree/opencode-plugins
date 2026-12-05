from collections.abc import Iterator
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess

from .config import Config, OutputConflict, resolve_path


_DRIVER = re.compile(
    r"(?:[\w.+-]+-)?(?:clang\+\+|clang|g\+\+|gcc|c\+\+|cc)(?:-[\d.]+)?"
)
_WRAPPERS = {"ccache", "sccache"}
_DIRECTORY_OPTIONS = ("-I", "-isystem", "-iquote", "-idirafter", "-iframework", "-F")
_NO_STANDARD_INCLUDES = ("-nostdinc", "-nostdinc++", "--no-standard-includes")
_INCLUDE_ENVIRONMENT = {
    "CPATH",
    "C_INCLUDE_PATH",
    "CPLUS_INCLUDE_PATH",
    "OBJC_INCLUDE_PATH",
    "OBJCPLUS_INCLUDE_PATH",
}
_SEARCH_START = "#include <...> search starts here:"
_SEARCH_END = "End of search list."
_FRAMEWORK = "(framework directory)"
_UNSUPPORTED = {
    "-cc1",
    "-cc1as",
    "-Xclang",
    "-Xpreprocessor",
    "-mllvm",
    "-load",
    "-plugin",
    "-fplugin",
    "-fpass-plugin",
    "-include-pch",
    "-include-pth",
    "-fmodule-file",
    "-fmodule-map-file",
    "-fmodule-header",
    "-fmodules",
    "-fcxx-modules",
    "-fmodules-ts",
    "-save-temps",
    "--save-temps",
    "--config",
    "--driver-mode",
    "-working-directory",
    "-ivfsoverlay",
    "-MJ",
    "-serialize-diagnostics",
    "-fdiagnostics-serialization-file",
    "-ftime-trace",
    "-ftime-trace-path",
    "-fmodule-output",
    "-fprebuilt-module-path",
    "-gen-reproducer",
}


@dataclass
class Command:
    source: Path
    directory: Path
    arguments: tuple[str, ...]
    entries: list[int]


@dataclass(frozen=True)
class CompileEntry:
    index: int
    directory: Path
    source: Path
    _record: dict

    def argv(self, *, allow_null_arguments: bool = False) -> list[str]:
        """Decode argv without imposing the analyzer's compiler restrictions."""
        arguments = self._record.get("arguments")
        if "arguments" not in self._record or (
            allow_null_arguments and arguments is None
        ):
            command = self._record.get("command")
            if not isinstance(command, str):
                raise ValueError("missing arguments or command")
            arguments = shlex.split(command)
        if not isinstance(arguments, list) or any(
            type(arg) is not str for arg in arguments
        ):
            raise ValueError("arguments must be an array of strings")
        return arguments


@dataclass(frozen=True)
class InvalidEntry:
    index: int
    message: str


def read_entries(database: Path) -> Iterator[CompileEntry | InvalidEntry]:
    """Read source paths and original indexes without requiring a usable argv."""
    with database.open(encoding="utf-8") as stream:
        entries = json.load(stream)
    if not isinstance(entries, list):
        raise ValueError(
            "compilation database must contain an array of command objects"
        )
    for index, entry in enumerate(entries):
        try:
            if not isinstance(entry, dict):
                raise ValueError("entry is not an object")
            directory = resolve_path(
                database.parent, entry.get("directory"), "directory"
            )
            source = resolve_path(directory, entry.get("file"), "file")
        except (ValueError, OSError, RuntimeError) as error:
            yield InvalidEntry(index, str(error))
        else:
            yield CompileEntry(index, directory, source, entry)


_OUTPUT_OPTIONS = {"-o", "-MF", "-MT", "-MQ"}
_OUTPUT_SWITCHES = {"-c", "-S", "-E", "-M", "-MM", "-MD", "-MMD", "-MP", "-MG"}

# Input suffixes and -x spellings that select the C or C++ language in clang.
_C_SUFFIXES = {".c", ".h", ".i"}
_CXX_SUFFIXES = {
    ".C",
    ".CPP",
    ".H",
    ".HXX",
    ".M",
    ".c++",
    ".cc",
    ".cp",
    ".cpp",
    ".cxx",
    ".hh",
    ".hpp",
    ".hxx",
    ".ii",
    ".mm",
}
_LANGUAGES = {"c": "c", "c-header": "c", "c++": "c++", "c++-header": "c++"}
# Source suffixes the analyzer accepts, for callers that classify files.
SOURCE_SUFFIXES = frozenset(_C_SUFFIXES | _CXX_SUFFIXES) - {
    ".h",
    ".H",
    ".hh",
    ".hpp",
    ".hxx",
    ".HXX",
    ".i",
    ".ii",
}
# Options that consume the following argument, which may therefore be "-x".
_VALUE_OPTIONS = {
    "-D",
    "-U",
    "-I",
    "-F",
    "-L",
    "-l",
    "-B",
    "-b",
    "-V",
    "-z",
    "-u",
    "-arch",
    "-gcc-toolchain",
    "-idirafter",
    "-iframework",
    "-imacros",
    "-include",
    "-iquote",
    "-isysroot",
    "-isystem",
    "-resource-dir",
    "-target",
    "-Xassembler",
    "-Xlinker",
    "-Xpreprocessor",
    "--sysroot",
    "--target",
}


def input_language(arguments: tuple[str, ...], position: int) -> str | None:
    """Return the language clang infers for the input at `position`: "c" or "c++".

    The last `-x` before the input decides; otherwise the suffix does, except
    that a C++ driver (`c++`, `g++`, `clang++`) compiles C inputs as C++.
    None means neither C nor C++ (or an input clang would not accept).
    """
    explicit = None
    index = 1
    while index < position:
        argument = arguments[index]
        if argument in _VALUE_OPTIONS:
            index += 2
            continue
        if argument.startswith("-x") and len(argument) > 2 and argument[2] != "=":
            explicit = argument[2:]
        elif argument.startswith("--language="):
            explicit = argument.partition("=")[2]
        elif argument in {"-x", "--language"}:
            index += 1
            explicit = arguments[index] if index < position else ""
        index += 1
    if explicit is not None and explicit != "none":
        return _LANGUAGES.get(explicit)
    suffix = Path(arguments[position]).suffix
    if suffix in _CXX_SUFFIXES:
        return "c++"
    if suffix in _C_SUFFIXES:
        return "c++" if "++" in Path(arguments[0]).name else "c"
    return None


@dataclass(frozen=True)
class Toolchain:
    """The include search paths a compiler reports for itself."""

    includes: tuple[str, ...] = ()
    frameworks: tuple[str, ...] = ()


_TOOLCHAINS: dict[tuple[str, int], Toolchain | None] = {}


def _driver(arguments: list[str]) -> tuple[str, list[str]]:
    """Return the compiler and the arguments without a compile-cache wrapper."""
    if arguments and Path(arguments[0]).name in _WRAPPERS:
        arguments = arguments[1:]
    if not arguments or not _DRIVER.fullmatch(Path(arguments[0]).name):
        raise ValueError("unsupported compiler driver (expected Clang or GCC)")
    return arguments[0], arguments


def _executable(driver: str, directory: Path) -> Path | None:
    path = Path(driver)
    if path.is_absolute():
        return path if path.is_file() else None
    if len(path.parts) > 1:
        candidate = directory / path
        return candidate.resolve() if candidate.is_file() else None
    found = shutil.which(driver)
    return Path(found) if found is not None else None


def _toolchain_text(output: str, directory: Path) -> Toolchain | None:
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


def _query_toolchain(executable: Path, directory: Path) -> Toolchain | None:
    """Ask the database's compiler for its default include search paths."""
    try:
        run = subprocess.run(
            [str(executable), "-E", "-v", "-x", "c++", "-"],
            cwd=directory,
            input="",
            capture_output=True,
            text=True,
            timeout=20,
            # The shell's include variables are not the compiler's defaults.
            env={
                key: value
                for key, value in os.environ.items()
                if key not in _INCLUDE_ENVIRONMENT
            },
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return _toolchain_text(run.stderr, directory)


def _toolchain_paths(driver: str, directory: Path) -> Toolchain:
    """Return the compiler's own search paths, once per compiler on disk.

    The database names the compiler that built the project; its default paths
    are the ones its translation units need, and libclang does not know them.
    """
    executable = _executable(driver, directory)
    if executable is None:
        return Toolchain()
    try:
        key = (str(executable), executable.stat().st_mtime_ns)
    except OSError:
        return Toolchain()
    if key not in _TOOLCHAINS:
        _TOOLCHAINS[key] = _query_toolchain(executable, directory)
    return _TOOLCHAINS[key] or Toolchain()


def _comparable(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else path


def _given_directories(arguments: list[str]) -> set[Path]:
    """The include directories the entry already names, in either spelling."""
    found = set()
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        for option in _DIRECTORY_OPTIONS:
            if argument == option:
                if index + 1 < len(arguments):
                    found.add(_comparable(arguments[index + 1]))
                index += 1
                break
            if argument.startswith(option) and len(argument) > len(option):
                found.add(_comparable(argument[len(option) :]))
                break
        index += 1
    return found


def analysis_arguments(
    arguments: list[str], resource_dir: Path | None, directory: Path | None = None
) -> tuple[str, ...]:
    if any("\0" in arg for arg in arguments):
        raise ValueError("arguments must be an array of strings")
    driver, arguments = _driver(arguments)

    options = iter(arguments[1:])
    filtered = ["--no-default-config"]
    has_resource_dir = False
    for arg in options:
        if arg in _OUTPUT_OPTIONS:
            if next(options, None) is None:
                raise ValueError(f"missing {arg} value")
        elif arg in _OUTPUT_SWITCHES:
            continue
        elif arg == "-resource-dir":
            value = next(options, None)
            if value is None:
                raise ValueError("missing -resource-dir value")
            filtered.extend((arg, value))
            has_resource_dir = True
        elif arg.startswith("-resource-dir="):
            filtered.append(arg)
            has_resource_dir = True
        elif (
            arg == "-"
            or arg.partition("=")[0] in _UNSUPPORTED
            or arg.startswith(("@", "-Wp,", "-MJ"))
        ):
            raise ValueError(f"unsupported compiler argument: {arg}")
        else:
            filtered.append(arg)
    if directory is not None:
        toolchain = _toolchain_paths(driver, directory)
        existing = _given_directories(filtered)
        standard = not any(item in _NO_STANDARD_INCLUDES for item in filtered)
        for item in toolchain.includes if standard else ():
            path = _comparable(item)
            if path not in existing:
                filtered.extend(("-isystem", item))
                existing.add(path)
        for item in toolchain.frameworks:
            path = _comparable(item)
            if path not in existing:
                filtered.extend(("-iframework", item))
                existing.add(path)
    if resource_dir is not None and not has_resource_dir:
        filtered.insert(0, f"-resource-dir={resource_dir}")
    return arguments[0], *filtered


def load_commands(
    config: Config, resource_dir: Path | None
) -> tuple[list[Command], list[dict], int]:
    """Return the distinct commands, entry errors and the excluded entry count."""
    commands = {}
    diagnostics = []
    excluded = 0
    for entry in read_entries(config.database):
        if isinstance(entry, InvalidEntry):
            diagnostics.append(
                {
                    "code": "invalid_compile_entry",
                    "entry": entry.index,
                    "message": entry.message,
                }
            )
            continue
        if entry.source == config.output:
            raise OutputConflict("output conflicts with a compilation database input")
        if config.excluded(entry.source):
            excluded += 1
            continue
        try:
            arguments = analysis_arguments(entry.argv(), resource_dir, entry.directory)
        except (ValueError, OSError, RuntimeError) as error:
            diagnostics.append(
                {
                    "code": "invalid_compile_entry",
                    "entry": entry.index,
                    "file": str(entry.source),
                    "message": str(error),
                }
            )
            continue
        command = commands.setdefault(
            (entry.source, entry.directory, arguments),
            Command(entry.source, entry.directory, arguments, []),
        )
        command.entries.append(entry.index)
    return list(commands.values()), diagnostics, excluded
