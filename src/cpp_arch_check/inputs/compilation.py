from collections.abc import Iterator
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shlex

from .config import Config, OutputConflict, resolve_path
from .msvc import msvc_arguments
from .toolchain import same_target, toolchain_paths


_DRIVER = re.compile(
    r"(?:[\w.+-]+-)?(?:clang-cl|clang\+\+|clang|g\+\+|gcc|c\+\+|cc|cl)"
    r"(?:-[\d.]+)?(?:\.exe)?",
    re.IGNORECASE,
)
_WRAPPERS = {"ccache", "sccache"}
_DIRECTORY_OPTIONS = ("-I", "-isystem", "-iquote", "-idirafter", "-iframework", "-F")
_NO_STANDARD_INCLUDES = ("-nostdinc", "-nostdinc++", "--no-standard-includes")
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


def _driver(arguments: list[str]) -> tuple[str, list[str]]:
    """Return the compiler and the arguments without a compile-cache wrapper."""
    if arguments and Path(arguments[0]).name in _WRAPPERS:
        arguments = arguments[1:]
    if not arguments or not _DRIVER.fullmatch(Path(arguments[0]).name):
        raise ValueError("unsupported compiler driver (expected Clang, GCC or MSVC)")
    return arguments[0], arguments


def _msvc(driver: str) -> bool:
    return Path(driver).stem.lower() in {"cl", "clang-cl"}


def _comparable(value: str, directory: Path) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (directory / path).resolve()


def _given_directories(arguments: list[str], directory: Path) -> set[Path]:
    """The include directories the entry already names, in either spelling."""
    found = set()
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        for option in _DIRECTORY_OPTIONS:
            if argument == option:
                if index + 1 < len(arguments):
                    found.add(_comparable(arguments[index + 1], directory))
                index += 1
                break
            if argument.startswith(option) and len(argument) > len(option):
                found.add(_comparable(argument[len(option) :], directory))
                break
        index += 1
    return found


def analysis_arguments(
    arguments: list[str],
    resource_dir: Path | None,
    directory: Path | None = None,
    default_target: str | None = None,
) -> tuple[str, ...]:
    if any("\0" in arg for arg in arguments):
        raise ValueError("arguments must be an array of strings")
    driver, arguments = _driver(arguments)
    if _msvc(driver):
        # libclang treats the first argument as the program name; "cl" would
        # switch it into MSVC driver mode, which rejects libclang arguments.
        return ("clang", *msvc_arguments(arguments, resource_dir))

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
        toolchain = toolchain_paths(driver, directory)
        if (
            toolchain.triple is not None
            and not same_target(toolchain.triple, default_target)
            and not any(
                item in {"-target", "--target"}
                or item.startswith(("--target=", "-target="))
                for item in filtered
            )
        ):
            filtered[1:1] = ["-target", toolchain.triple]
        existing = _given_directories(filtered, directory)
        standard = not any(item in _NO_STANDARD_INCLUDES for item in filtered)
        includes = toolchain.includes if standard else ()
        frameworks = toolchain.frameworks if standard else ()
        for item in includes:
            path = _comparable(item, directory)
            if path not in existing:
                filtered.extend(("-isystem", item))
                existing.add(path)
        for item in frameworks:
            path = _comparable(item, directory)
            if path not in existing:
                filtered.extend(("-iframework", item))
                existing.add(path)
    if resource_dir is not None and not has_resource_dir:
        filtered.insert(0, f"-resource-dir={resource_dir}")
    return arguments[0], *filtered


def load_commands(
    config: Config, resource_dir: Path | None, default_target: str | None = None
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
            arguments = analysis_arguments(
                entry.argv(), resource_dir, entry.directory, default_target
            )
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
