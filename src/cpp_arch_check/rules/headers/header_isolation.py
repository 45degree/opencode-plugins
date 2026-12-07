"""Header isolation (Large-Scale C++ Volume I, 2.6).

Every standalone header is parsed as the only include of a virtual client that
borrows the compile context of the translation units entering the header.  A
client that includes the header before anything else is that virtual client
with more after the include: when it parsed without an error under the
arguments the virtual client gets, the header is not parsed again for that
context.
"""

from collections import defaultdict
from dataclasses import dataclass
from itertools import islice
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
    def unmasked(self) -> bool:
        """Whether a client starts from the state its virtual unit starts from.

        The virtual unit drops the forced includes of the client, so under
        them the two differ; so they do under a precompiled header or a
        chained include, which it cannot load.
        """
        if self.preincludes:
            return False
        return not any(
            "pch" in argument.lower() or argument == "-chain-include"
            for argument in self.full
        )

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
    """Parse `header` as the only include of a virtual unit under `arguments`.

    Returns the facts of the virtual unit (see ``_Translation.isolation``) and
    raises ``ValueError`` when libclang cannot load it.
    """
    # Only diagnostics and inclusions are read from a virtual unit, so the
    # record of every macro expansion, which the facts of a unit need, is
    # left out.
    unit = analyzer.translation_unit(
        arguments,
        context.directory,
        [(context.virtual, f'#include "{header}"\n')],
        detailed=False,
    )
    return unit.isolation()


def standalone_headers(config: Config) -> set[Path]:
    """The headers the rule parses as the only include of a client."""
    return {
        header
        for header, owner in config.headers.items()
        if config.in_scope("header_isolation", owner) and config.standalone(header)
    }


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


def _needs_confirmation(outcome: tuple, header, preincludes) -> bool:
    """Whether a header that failed on its own gets parsed with its preincludes."""
    facts, _ = outcome
    if not preincludes or facts is None or facts["ok"]:
        return False
    return str(header) in facts["observed"]


def check_header_isolation(
    config: Config,
    parse,
    analyzed: list[tuple[Command, list[str], str | None]],
    results: Results,
    coverage: RuleCoverage,
) -> list[dict]:
    """Use virtual parses as coverage; a successful client parse alone is insufficient.

    Each entry of ``analyzed`` holds a command, the headers it entered and,
    when its first token is an include, the header it includes there.

    ``parse`` takes ``(context, arguments, header)`` requests, as
    :func:`parse_header` does, and returns an iterator over their results in
    request order: the facts of the virtual unit with no error, or ``None``
    and the message of the ``ValueError`` the parse raised.  It is pulled
    while the headers are judged, so that the pool keeps parsing ahead.
    """
    headers = standalone_headers(config)
    contexts: dict[tuple, Context] = {}
    entries: dict[tuple, list[int]] = defaultdict(list)
    observers: dict[Path, set[tuple]] = defaultdict(set)
    # A client that includes a header before anything else, under the
    # arguments the virtual unit gets, already showed that the header parses
    # there: the virtual unit is that client with nothing after the include.
    proved: set[tuple[Path, tuple]] = set()
    for command, observed, leading in analyzed:
        context = context_of(command)
        if context is None:
            continue
        contexts.setdefault(context.key, context)
        entries[context.key].extend(command.entries)
        for header in headers.intersection(map(Path, observed)):
            observers[header].add(context.key)
        if leading is not None and context.unmasked:
            if Path(leading) in headers:
                proved.add((Path(leading), context.key))
    # The contexts whose virtual parse each header still needs.
    needed = {
        header: [
            key
            for key in sorted(observers[header])
            if (header, key) not in proved
        ]
        for header in sorted(headers)
    }
    # Results are pulled while the headers are judged, one header at a time,
    # so no more of them wait in memory than the workers hold in flight.
    stripped = parse(
        (contexts[key], contexts[key].stripped, header)
        for header in sorted(headers)
        for key in needed[header]
    )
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
        keys = needed[header]
        outcomes = dict(zip(keys, islice(stripped, len(keys))))
        # A header that failed on its own is parsed again with the forced
        # preincludes of its client, which confirms that they are what it relies on.
        confirm = [
            key
            for key in keys
            if _needs_confirmation(outcomes[key], header, contexts[key].preincludes)
        ]
        forced = dict(
            zip(
                confirm,
                parse((contexts[key], contexts[key].full, header) for key in confirm),
            )
        )
        complete = True
        for key in keys:
            context = contexts[key]
            facts, error = outcomes[key]
            if error is not None:
                complete = False
                diagnostics.append(
                    gap(
                        "header_isolation_failed",
                        header,
                        f"The virtual translation unit could not be analyzed: {error}.",
                        entries[key],
                    )
                )
                continue
            if str(header) not in facts["observed"]:
                # Nothing was entered, so there is no evidence about the header.
                complete = False
                diagnostics.append(
                    gap(
                        "header_isolation_failed",
                        header,
                        "The virtual translation unit did not enter the header.",
                        entries[key],
                    )
                )
                continue
            if facts["ok"]:
                continue
            kind, full = "include_order", None
            if context.preincludes:
                # Confirm that the forced preinclude is what makes it parse.
                with_preincludes, error = forced[key]
                if error is not None:
                    complete = False
                    diagnostics.append(
                        gap(
                            "header_isolation_failed",
                            header,
                            "The virtual translation unit with the forced preincludes "
                            f"could not be analyzed: {error}.",
                            entries[key],
                        )
                    )
                elif with_preincludes["ok"]:
                    kind, full = "forced_include", with_preincludes
            report_finding(config, results, header, kind, facts, entries[key], full)
        if complete:
            verified.add(header)
    coverage.sources = set()
    coverage.headers = headers
    coverage.verified_headers = verified
    coverage.custom_headers = headers
    return diagnostics
