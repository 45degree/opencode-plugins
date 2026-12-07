import argparse
import errno
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib

from . import tool_version, tune_collector
from .analysis.runner import run
from .inputs.config import Config, OutputConflict, parse_config, resolve_path
from .inputs.ownership import draft_ownership


# What a process needs for the largest translation unit of a project such as
# fluxel, together with the facts it keeps: measured at 2 GB.
_PROCESS_MEMORY = 5 << 29


def _free_memory() -> int | None:
    """Bytes the system can spare, or None where it does not tell."""
    try:
        if sys.platform == "darwin":
            # The level is the share of memory the system can still spare, in percent.
            reported = subprocess.run(
                ["sysctl", "-n", "hw.memsize", "kern.memorystatus_level"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.split()
            return int(reported[0]) * int(reported[1]) // 100
        with open("/proc/meminfo", encoding="ascii") as stream:
            for line in stream:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError, subprocess.CalledProcessError):
        return None
    return None


def _default_jobs() -> int:
    """Processes of a run told none.

    One per CPU and at most four; fewer when the memory the system can spare
    does not hold that many beside the main process.
    """
    jobs = min(4, os.cpu_count() or 1)
    free = _free_memory()
    if free is not None:
        jobs = min(jobs, max(1, (free - _PROCESS_MEMORY) // _PROCESS_MEMORY))
    return jobs


def _new_report() -> dict:
    return {
        "schema_version": 1,
        "status": "error",
        "checks": {},
        "translation_units": {"analyzed": 0, "failed": 0},
        "compilation": {
            "entries": {
                "total": 0,
                "analyzed": 0,
                "failed": 0,
                "invalid": 0,
                "excluded": 0,
                "reused": 0,
            }
        },
        "findings": [],
        "diagnostics": [],
    }


def _write_report(output: Path, report: dict) -> None:
    """Write the report as JSON text, in pieces.

    A whole run writes hundreds of megabytes.  Held as one text, the report
    would be in memory twice more, next to the report itself.
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            pieces = json.JSONEncoder(ensure_ascii=True, indent=2, sort_keys=True)
            for piece in pieces.iterencode(report):
                stream.write(piece)
            stream.write("\n")
        os.replace(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _write_draft(output: Path, text: str) -> None:
    """Create the draft file; an existing path, symlink included, is refused."""
    # lexists() does not follow symlinks, so a dangling link is refused too.
    if os.path.lexists(output):
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(output))
    # O_EXCL catches an entry that appears between the check and the open. On
    # Windows it follows symlinks and opens a directory with an access error,
    # so the check above is what keeps existing paths safe. No temporary file
    # replaces anything.
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
    except BaseException:
        # The file was created here and holds no complete draft.
        output.unlink(missing_ok=True)
        raise


def _suggest_ownership(
    options, config_file: Path, config: Config, jobs: int, cache
) -> int:
    """Print the draft, or create it where nothing exists yet."""
    draft = draft_ownership(
        config_file,
        config_file.read_bytes().decode("utf-8"),
        config,
        options.cmake_api,
        jobs=jobs,
        cache=cache / "draft" if cache is not None else None,
    )
    if options.output is None:
        # The draft starts with the configuration verbatim. Translating line
        # endings would turn its CRLF into CR CR LF on Windows.
        if isinstance(sys.stdout, io.TextIOWrapper):
            sys.stdout.reconfigure(newline="")
        sys.stdout.write(draft)
        return 0
    # The comparison follows symlinks; the write refuses any existing path.
    if options.output.resolve() in {config_file, config.database, config.output}:
        raise OutputConflict(
            "the draft would replace the configuration, the compilation database"
            " or the report"
        )
    try:
        _write_draft(options.output, draft)
    except FileExistsError:
        raise OutputConflict(
            f"{options.output} already exists; the draft is never written over an"
            " existing file"
        ) from None
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        # Fixed name: sys.argv[0] is the zipapp path, or "python3 x.pyz".
        prog="cpp-arch-check",
        description=(
            "Check physical dependencies between C++ components. Without a"
            " command, the configured checks run."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {tool_version()}",
    )
    parser.add_argument(
        "--config", required=True, type=Path, help="path to the TOML configuration"
    )
    parser.add_argument(
        "--jobs",
        type=int,
        metavar="N",
        help=(
            "analyze translation units in N parallel processes; default: the"
            " smaller of 4 and the CPU count, and fewer when the memory the"
            " system can spare does not hold that many"
        ),
    )
    parser.add_argument(
        "--cache",
        type=Path,
        metavar="DIR",
        help=(
            "keep each analysis in DIR and reuse it while every file its"
            " translation unit entered keeps its size and modification time;"
            " default: .cache/cpp-architecture-checker beside the configuration"
        ),
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="parse every translation unit and keep no cache",
    )
    commands = parser.add_subparsers(
        dest="command", metavar="COMMAND", title="commands", required=False
    )
    draft = commands.add_parser(
        "suggest-ownership",
        usage=(
            "cpp-arch-check --config CONFIG suggest-ownership [--cmake-api DIR]"
            " [--output FILE] [--jobs N] [--cache DIR] [--no-cache]"
        ),
        help="draft component and package ownership for undeclared files",
        description=(
            "Print the configuration followed by proposed [components.*] and "
            "[packages.*] tables for compiled sources whose ownership is "
            "unambiguous. Reads the compilation database, an existing CMake "
            "File API reply and the compiled sources; never runs CMake or a "
            "build. Declared ownership is kept unchanged and files needing a "
            "human decision are listed, not proposed. A version 1 configuration "
            "with only compile_commands, output and exclude_dirs is enough to "
            "draft from; the checks themselves still require components and an "
            "enabled check."
        ),
    )
    draft.add_argument(
        "--cmake-api",
        type=Path,
        metavar="DIR",
        help=(
            "build directory whose CMake File API reply (codemodel v2) is read;"
            " default: the reply beside the compilation database, when present"
        ),
    )
    draft.add_argument(
        "--output",
        type=Path,
        metavar="FILE",
        help=(
            "create the draft here instead of printing it; an existing path is"
            " never replaced and the configuration, the compilation database and"
            " the report are refused. Paths stay relative to the configuration"
            " directory, so keep the draft beside it"
        ),
    )
    draft.add_argument(
        "--jobs",
        type=int,
        metavar="N",
        # Absent, the option leaves a --jobs given before the command alone.
        default=argparse.SUPPRESS,
        help=(
            "parse compile entries in N parallel processes; default:"
            " the smaller of 4 and the CPU count"
        ),
    )
    draft.add_argument(
        "--cache",
        type=Path,
        metavar="DIR",
        # Absent, a cache option leaves one given before the command alone.
        default=argparse.SUPPRESS,
        help=(
            "keep each entry's facts under DIR and reuse them while every file"
            " the entry read keeps its size and modification time; default:"
            " .cache/cpp-architecture-checker beside the configuration"
        ),
    )
    draft.add_argument(
        "--no-cache",
        action="store_true",
        default=argparse.SUPPRESS,
        help="parse every entry and keep no cache",
    )
    options = parser.parse_args(argv)
    drafting = options.command == "suggest-ownership"
    output = None
    report = _new_report()
    try:
        tune_collector()
        jobs = options.jobs if options.jobs is not None else _default_jobs()
        if jobs < 1:
            raise ValueError("--jobs must be at least 1")
        config_file = options.config.resolve()
        with config_file.open("rb") as stream:
            document = tomllib.load(stream)
        output = resolve_path(config_file.parent, document.get("output"), "output")
        if output == config_file:
            raise OutputConflict("output conflicts with the config")
        config = parse_config(document, config_file, output, allow_empty=drafting)
        cache = options.cache
        if cache is None and not options.no_cache:
            # Beside the configuration: the cache belongs to the project, not
            # to the directory the command happened to run in.
            cache = config_file.parent / ".cache" / "cpp-architecture-checker"
        if drafting:
            return _suggest_ownership(
                options, config_file, config, jobs, None if options.no_cache else cache
            )
        status = run(config, report, jobs, None if options.no_cache else cache)
    except OutputConflict as error:
        print(f"cpp-arch-check: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        report["diagnostics"].append({"code": "run_error", "message": str(error)})
        print(f"cpp-arch-check: {error}", file=sys.stderr)
        status = 2

    # The draft command writes nothing but the draft it was asked for.
    if output is not None and not drafting:
        try:
            _write_report(output, report)
        except OSError as error:
            print(f"cpp-arch-check: cannot write {output}: {error}", file=sys.stderr)
            return 2
    return status


if __name__ == "__main__":
    sys.exit(main())
