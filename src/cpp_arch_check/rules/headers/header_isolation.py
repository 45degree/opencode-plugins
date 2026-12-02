"""Header isolation (Large-Scale C++ Volume I, 2.6).

Every standalone header is parsed as the only include of a virtual client that
borrows the compile context of the translation units entering the header.
"""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from ...inputs.compilation import Command, input_language
from ...inputs.config import Config
from ...reporting.coverage import RuleCoverage
from ...reporting.results import Results


# Options that include a file before the main file; they hide missing includes.
PREINCLUDE_OPTIONS = {"-include", "-imacros"}
VIRTUAL_NAME = "cpp-arch-check-header-isolation"


@dataclass(frozen=True)
class Context:
    """The compile context a command lends to a virtual translation unit.

    `virtual` is the path of the in-memory unit that replaces the input of the
    driver command at `position`; `full` is that command. `stripped`
    additionally drops the forced preincludes, and `preincludes` keeps their
    file arguments as written.
    """

    directory: Path
    virtual: str
    full: tuple[str, ...]
    stripped: tuple[str, ...]
    preincludes: tuple[str, ...]
    position: int

    @property
    def key(self) -> tuple:
        return self.directory, self.full

    @property
    def language(self) -> str | None:
        """The language the virtual unit is compiled in: "c", "c++" or None."""
        return input_language(self.full, self.position)


def context_of(command: Command) -> Context | None:
    """Return the context of a command, or None when its input cannot be replaced.

    The virtual file keeps the suffix of the real input so that the compiler
    infers the same language; it replaces the input in place so that option
    ordering (`-x`, `-I`, ...) keeps its meaning.
    """
    arguments = command.arguments
    inputs = [
        index
        for index, argument in enumerate(arguments)
        if index
        and not argument.startswith("-")
        and (command.directory / argument).resolve() == command.source
    ]
    if len(inputs) != 1:
        return None
    (position,) = inputs
    virtual = str(
        command.directory / f"{VIRTUAL_NAME}{Path(arguments[position]).suffix}"
    )
    full = (*arguments[:position], virtual, *arguments[position + 1 :])
    stripped, preincludes = [arguments[0]], []
    rest = full[1:]
    index = 0
    while index < len(rest):
        argument = rest[index]
        name, separator, value = argument.partition("=")
        if name in PREINCLUDE_OPTIONS:
            if not separator:
                index += 1
                value = rest[index] if index < len(rest) else ""
            preincludes.append(value)
        else:
            stripped.append(argument)
        index += 1
    return Context(
        command.directory,
        virtual,
        full,
        tuple(stripped),
        tuple(preincludes),
        position,
    )


def parse_header(analyzer, context: Context, arguments: tuple[str, ...], header: Path):
    """Parse `header` as the only include of a virtual unit under `arguments`."""
    unit = analyzer.translation_unit(
        arguments, context.directory, [(context.virtual, f'#include "{header}"\n')]
    )
    return unit.isolation()


MESSAGES = {
    "include_order": "The header does not parse as the only include of a translation "
    "unit; its clients provide what it uses before including it.",
    "forced_include": "The header does not parse as the only include of a translation "
    "unit; it relies on a file that the compile command force-includes.",
}
DIAGNOSTIC_LIMIT = 10


def report_finding(config, results, header, kind, stripped, entries, full=None):
    """Record a header that only parses with help from outside itself."""
    first = stripped["errors"][0]
    point = first.get("location") or {
        "file": str(header),
        "line": 1,
        "column": 1,
        "offset": 0,
    }
    results.finding(
        "header_isolation",
        config.headers[header],
        point,
        MESSAGES[kind],
        {
            "header": str(header),
            "kind": kind,
            "diagnostics": stripped["errors"][:DIAGNOSTIC_LIMIT],
            "error_count": len(stripped["errors"]),
            "include_chain": stripped["include_chain"],
            "forced_includes": full["forced_includes"] if full else [],
        },
        entries,
        str(header),
    )


def gap(code, header, message, entries=()):
    """A coverage diagnostic of the rule, shaped like the other rules' gaps."""
    diagnostic = {
        "rule": "header_isolation",
        "code": code,
        "file": str(header),
        "message": message,
    }
    if entries:
        diagnostic["compile_entries"] = sorted(set(entries))
    return diagnostic


def check_header_isolation(
    config: Config,
    analyzer,
    analyzed: list[tuple[Command, list[str]]],
    results: Results,
    coverage: RuleCoverage,
) -> list[dict]:
    """Use virtual parses as coverage; a successful client parse alone is insufficient."""
    headers = {
        header
        for header, owner in config.headers.items()
        if config.in_scope("header_isolation", owner) and config.standalone(header)
    }
    contexts: dict[tuple, Context] = {}
    entries: dict[tuple, list[int]] = defaultdict(list)
    observers: dict[Path, set[tuple]] = defaultdict(set)
    for command, observed in analyzed:
        context = context_of(command)
        if context is None:
            continue
        contexts.setdefault(context.key, context)
        entries[context.key].extend(command.entries)
        for header in headers.intersection(map(Path, observed)):
            observers[header].add(context.key)
    verified, diagnostics = set(), []
    for header in sorted(headers):
        if not observers[header]:
            diagnostics.append(
                gap(
                    "no_compile_context",
                    header,
                    "No successfully analyzed compile command that enters the header "
                    "provides a usable compile context.",
                )
            )
            continue
        checked = True
        for key in sorted(observers[header]):
            context = contexts[key]
            try:
                stripped = parse_header(analyzer, context, context.stripped, header)
            except ValueError as error:
                checked = False
                diagnostics.append(
                    gap(
                        "header_isolation_failed",
                        header,
                        f"The virtual translation unit could not be analyzed: {error}.",
                        entries[key],
                    )
                )
                continue
            if str(header) not in stripped["observed"]:
                # Nothing was entered, so there is no evidence about the header.
                checked = False
                diagnostics.append(
                    gap(
                        "header_isolation_failed",
                        header,
                        "The virtual translation unit did not enter the header.",
                        entries[key],
                    )
                )
                continue
            if stripped["ok"]:
                continue
            kind, full = "include_order", None
            if context.preincludes:
                # Confirm that the forced preinclude is what makes it parse.
                try:
                    forced = parse_header(analyzer, context, context.full, header)
                except ValueError as error:
                    checked = False
                    diagnostics.append(
                        gap(
                            "header_isolation_failed",
                            header,
                            "The virtual translation unit with the forced preincludes "
                            f"could not be analyzed: {error}.",
                            entries[key],
                        )
                    )
                else:
                    if forced["ok"]:
                        kind, full = "forced_include", forced
            report_finding(config, results, header, kind, stripped, entries[key], full)
        if checked:
            verified.add(header)
    coverage.sources = set()
    coverage.headers = headers
    coverage.verified_headers = verified
    coverage.custom_headers = headers
    return diagnostics
