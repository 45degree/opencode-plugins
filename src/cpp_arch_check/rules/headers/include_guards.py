"""Internal include guard structure and uniqueness (Lakos, Volume I, 1.5, 2.6, 2.15).

The scan reads each managed file directly: translation phases 1-3 (line splicing,
comments) are replayed so that directives can be recognized without a compiler,
and guard names are compared even when no translation unit ever enters a header.
"""

from array import array
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
import re

from ...inputs.config import GUARD_PLACEHOLDERS, Config, IncludeGuardOptions
from ...reporting.coverage import RuleCoverage
from ...reporting.results import Results, location


RULE = "include_guards"
_WIDE_BOMS = (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff", b"\xff\xfe", b"\xfe\xff")

_CONDITIONALS = {"if", "ifdef", "ifndef"}
_BRANCHES = {"elif", "elifdef", "elifndef", "else"}
_INTERESTING = re.compile(rb"[\"'/\\]")
_NAME = re.compile(rb"[A-Za-z_][A-Za-z0-9_]*")
_TOKEN = re.compile(rb"[A-Za-z_][A-Za-z0-9_]*|\S")
_RAW_PREFIXES = (b"R", b"uR", b"UR", b"LR", b"u8R")
_RAW_DELIMITER = re.compile(rb"[^ ()\\\t\v\f\r\n]*")
_SPLICE = re.compile(rb"\\\r?\n")
_STRING_CHAR = re.compile(rb"[\"\\\n]")
_CHARACTER_CHAR = re.compile(rb"['\\\n]")
_IDENTIFIER_BYTES = frozenset(
    b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_"
)
_MACRO_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(eq=False)
class _Directive:
    offset: int
    kind: str
    tokens: tuple[str, ...]
    index: int

    def macro_name(self) -> str | None:
        if self.tokens and _MACRO_NAME.fullmatch(self.tokens[0]):
            return self.tokens[0]
        return None


@dataclass(eq=False)
class _Line:
    offset: int
    directive: _Directive | None
    frame: "_Frame | None" = None


@dataclass(eq=False)
class _Frame:
    opening: _Directive
    depth: int
    macro: str | None
    define: _Directive | None = None
    closing: _Directive | None = None
    branches: list[_Directive] = field(default_factory=list)
    parent: "_Frame | None" = None

    def holds(self, entry: "_Line") -> bool:
        """Whether the line lies directly in this frame (a nested opener counts)."""
        owner = entry.frame
        if owner is None:
            return False
        return owner is self or (
            owner.parent is self and owner.opening is entry.directive
        )


@dataclass(eq=False)
class _External:
    """#ifndef G around one #include, optionally followed by #define G (1.5.3)."""

    frame: _Frame
    include: _Directive
    define: _Directive | None
    resolved: dict[int, str] = field(default_factory=dict)
    reported: bool = False


@dataclass(eq=False)
class Protection:
    macro: str | None
    guard: dict | None
    pragma: dict | None


@dataclass(eq=False)
class _Issue:
    point: dict
    message: str
    evidence: dict
    subject: str = ""


@dataclass(eq=False)
class FileGuards:
    path: Path
    lines: list[_Line]
    frames: list[_Frame]
    pragma_once: list[_Directive]
    top_pragma_once: list[_Directive]
    guard: _Frame | None
    external: list[_External]
    external_by_include: dict[int, _External]
    line_starts: list[int]

    def position(self, offset: int) -> dict:
        index = bisect_right(self.line_starts, offset)
        return {
            "file": str(self.path),
            "line": index,
            "column": offset - self.line_starts[index - 1] + 1,
            "offset": offset,
        }


@dataclass(eq=False)
class GuardScan:
    files: dict[Path, FileGuards] = field(default_factory=dict)
    unreadable: dict[Path, str] = field(default_factory=dict)
    outside: dict[Path, FileGuards | None] = field(default_factory=dict)

    def protection(self, path: Path) -> Protection | None:
        """How a header protects itself; files outside the config are read on demand."""
        guards = self.files.get(path)
        if guards is None:
            if path not in self.outside:
                try:
                    self.outside[path] = scan_file(path)
                except (OSError, ValueError):
                    self.outside[path] = None
            guards = self.outside[path]
        if guards is None:
            return None
        guard = guards.guard
        pragma = guards.top_pragma_once[0] if guards.top_pragma_once else None
        return Protection(
            guard.macro if guard else None,
            guards.position(guard.opening.offset) if guard else None,
            guards.position(pragma.offset) if pragma else None,
        )


class IncludeGuardCheck:
    def __init__(self, config: Config, coverage: RuleCoverage):
        self.config = config
        self.scan = scan_headers(config)
        self.coverage = coverage
        options = config.include_guards
        coverage.sources = set()
        coverage.headers = expected_headers(config, config.checks[RULE])
        coverage.verified_headers = set(self.scan.files)
        coverage.missing_header = (
            "header_unreadable",
            "The header could not be read to inspect its include guard.",
        )
        coverage.options = {
            "pragma_once": options.pragma_once,
            "pattern": options.pattern,
            "external_guards": options.external_guards,
        }

    def observe(self, facts, entries, results):
        if self.config.include_guards.external_guards:
            record_external_guards(self.config, self.scan, facts, entries, results)

    def finish(self, results):
        gaps = check_include_guards(self.config, self.scan, results)
        if self.config.include_guards.external_guards:
            gaps.extend(external_guard_gaps(self.config, self.scan))
        self.coverage.incomplete = bool(gaps)
        return [{**gap, "rule": RULE} for gap in gaps]


def expected_headers(config: Config, components: frozenset[str]) -> set[Path]:
    """Standalone headers of the selected components; fragments need no guard."""
    return {
        path
        for path, component in config.headers.items()
        if component in components and config.standalone(path)
    }


def scan_headers(config: Config) -> GuardScan:
    paths = list(config.headers)
    if config.include_guards.external_guards:
        paths.extend(config.sources)
    scan = GuardScan()
    for path in paths:
        try:
            scan.files[path] = scan_file(path)
        except (OSError, ValueError) as error:
            scan.unreadable[path] = str(error)
    return scan


def scan_file(path: Path) -> FileGuards:
    data = path.read_bytes()
    if data.startswith(_WIDE_BOMS):
        raise ValueError("the source is UTF-16 or UTF-32; only UTF-8 is inspected")
    text, offsets = _clean(data)
    line_starts = [0]
    for match in re.finditer(rb"\n", data):
        line_starts.append(match.end())
    lines = []
    base = 0
    for raw in text.split(b"\n"):
        stripped = raw.lstrip()
        if stripped:
            index = base + len(raw) - len(stripped)
            offset = index if offsets is None else offsets[index]
            directive = None
            if stripped[0] == 0x23 or stripped.startswith(b"%:"):
                directive = _parse(
                    (stripped[2:] if stripped[0] != 0x23 else stripped[1:]).lstrip(),
                    offset,
                    len(lines),
                )
            lines.append(_Line(offset, directive))
        base += len(raw) + 1

    stack, frames, by_directive, pragma_once = [], [], {}, []
    for entry in lines:
        directive = entry.directive
        if directive is None:
            entry.frame = stack[-1] if stack else None
            continue
        kind = directive.kind
        if kind in _CONDITIONALS:
            frame = _Frame(directive, len(stack), _guard_macro(directive))
            frame.parent = stack[-1] if stack else None
            frames.append(frame)
            stack.append(frame)
            by_directive[directive] = frame
            entry.frame = frame
            continue
        if kind == "endif" and stack:
            stack.pop().closing = directive
        elif kind in _BRANCHES and stack:
            stack[-1].branches.append(directive)
        elif kind == "pragma" and directive.tokens[:1] == ("once",):
            pragma_once.append(directive)
        entry.frame = stack[-1] if stack else None
    top_pragma_once = [
        directive for directive in pragma_once if lines[directive.index].frame is None
    ]

    for index, entry in enumerate(lines):
        directive = entry.directive
        if directive is None or directive.kind != "define" or index == 0:
            continue
        frame = by_directive.get(lines[index - 1].directive)
        if frame is not None and frame.macro == directive.macro_name():
            frame.define = directive

    guard = _internal_guard(lines, frames, by_directive)
    external = _external_guards(lines, frames, guard)

    return FileGuards(
        path,
        lines,
        frames,
        pragma_once,
        top_pragma_once,
        guard,
        external,
        {candidate.include.offset: candidate for candidate in external},
        line_starts,
    )


def _external_guards(lines, frames, guard) -> list[_External]:
    """Frames shaped like an external guard: #ifndef G, one #include, maybe #define."""
    candidates = []
    for frame in frames:
        if frame is guard or frame.macro is None or frame.closing is None:
            continue
        body = lines[frame.opening.index + 1 : frame.closing.index]
        directives = [entry.directive for entry in body]
        if not 1 <= len(directives) <= 2 or any(
            entry.frame is not frame for entry in body
        ):
            continue
        kinds = [directive.kind if directive else None for directive in directives]
        if kinds[0] != "include" or (len(kinds) == 2 and kinds[1] != "define"):
            continue
        candidates.append(
            _External(
                frame, directives[0], directives[1] if len(directives) == 2 else None
            )
        )
    return candidates


def _first_substantive(lines: list[_Line]) -> _Line | None:
    """First line that is neither blank nor a #pragma directive."""
    return next(
        (
            entry
            for entry in lines
            if entry.directive is None or entry.directive.kind != "pragma"
        ),
        None,
    )


def _internal_guard(lines, frames, by_directive) -> _Frame | None:
    """Find the conditional that serves as the file's own include guard.

    The leading conditional counts only when it looks like a guard attempt:
    it defines the tested macro immediately, or it holds the rest of the file.
    A plain conditional block that ends earlier is ordinary conditional
    compilation, and a guard must then be found further down.
    """
    first = _first_substantive(lines)
    frame = by_directive.get(first.directive) if first is not None else None
    if (
        frame is not None
        and frame.macro
        and (frame.define or _closes_file(frame, lines))
    ):
        return frame
    if not lines or lines[-1].directive is None:
        return None
    last = lines[-1].directive
    return next(
        (
            frame
            for frame in frames
            if frame.depth == 0
            and frame.macro
            and frame.define
            and (
                frame.closing is last
                or any(
                    entry.directive is None and entry.frame is frame for entry in lines
                )
            )
        ),
        None,
    )


def _closes_file(frame: _Frame, lines: list[_Line]) -> bool:
    return (
        bool(lines)
        and lines[-1].directive is not None
        and frame.closing is lines[-1].directive
    )


def _guard_macro(directive: _Directive) -> str | None:
    """Name tested by #ifndef G or #if !defined(G); None for any other opening."""
    tokens = directive.tokens
    if directive.kind == "ifndef" and len(tokens) == 1:
        return directive.macro_name()
    if directive.kind == "if":
        if (
            len(tokens) == 3
            and tokens[:2] == ("!", "defined")
            and _MACRO_NAME.fullmatch(tokens[2])
        ):
            return tokens[2]
        if (
            len(tokens) == 5
            and tokens[:3] == ("!", "defined", "(")
            and tokens[4] == ")"
            and _MACRO_NAME.fullmatch(tokens[3])
        ):
            return tokens[3]
    return None


def _parse(body: bytes, offset: int, index: int) -> _Directive | None:
    """Tokenize the directive name and its arguments; comments are already spaces."""
    match = _NAME.match(body)
    if match is None:
        return None
    tokens = tuple(
        token.decode("ascii", "replace")
        for token in _TOKEN.findall(body[match.end() :])
    )
    return _Directive(offset, match.group().decode("ascii"), tokens, index)


def _splice_length(data: bytes, index: int) -> int:
    """Bytes of the line splice at a backslash: 0 when it is not one."""
    nxt = data[index + 1 : index + 2]
    if nxt in (b"\n", b"\r"):
        return 3 if data[index + 2 : index + 3] == b"\n" else 2
    return 0


def _spliced_newline(data: bytes, index: int) -> bool:
    """Whether the newline at index is preceded by a backslash."""
    return data[index - 1 : index] == b"\\" or data[index - 2 : index] == b"\\\r"


def _is_raw_prefix(data: bytes, index: int) -> bool:
    start = index
    while start and data[start - 1] in _IDENTIFIER_BYTES:
        start -= 1
    return data[start:index] in _RAW_PREFIXES


def _skip_literal(
    data: bytes, index: int, closing: bytes, pattern: re.Pattern, splices: list[int]
) -> int:
    """Offset after the literal whose opening quote is at index.

    An unescaped newline before the closing quote means the quote was an
    ordinary token (e.g. a digit separator), so only that token is consumed.
    """
    position = index + 1
    while match := pattern.search(data, position):
        char = match.group()
        if char == closing:
            return match.end()
        if char == b"\n":
            return index + 1
        length = _splice_length(data, match.start())
        if length:
            splices.append(match.start())
            position = match.start() + length
        else:
            position = match.end() + 1
    return index + 1 if closing == b"'" else len(data)


def _skip_string(data: bytes, index: int, splices: list[int], text: bytearray) -> int:
    """Offset after the string literal at index; raw strings may span lines.

    Newlines inside a raw string are blanked in the cleaned text so that no
    line of the literal can be mistaken for a preprocessor directive.
    """
    if _is_raw_prefix(data, index):
        opening = data.find(b"(", index + 1)
        delimiter = data[index + 1 : opening] if opening >= 0 else None
        if (
            delimiter is not None
            and len(delimiter) <= 16
            and _RAW_DELIMITER.fullmatch(delimiter)
        ):
            end = data.find(b")" + delimiter + b'"', opening + 1)
            stop = len(data) if end < 0 else end + len(delimiter) + 2
            # Translation phase 2 removes line splices even inside raw strings.
            splices.extend(
                match.start() for match in _SPLICE.finditer(data, index, stop)
            )
            text[index:stop] = text[index:stop].replace(b"\n", b" ")
            return stop
    return _skip_literal(data, index, b'"', _STRING_CHAR, splices)


def _clean(data: bytes) -> tuple[bytes, array | None]:
    """Replace comments by spaces and drop line splices (translation phases 2-3).

    When splices were dropped, the second item maps each result byte to its
    offset in the file; otherwise positions are identical.
    """
    text = bytearray(data)
    if data.startswith(b"\xef\xbb\xbf"):
        # Clang keeps the UTF-8 BOM in its offsets; it is not a token.
        text[0:3] = b"   "
    splices: list[int] = []
    index = 0
    while match := _INTERESTING.search(data, index):
        start = match.start()
        char = match.group()
        if char == b"/":
            nxt = data[start + 1 : start + 2]
            if nxt == b"/":
                # A splice before the newline continues the comment.
                end, newline = start, data.find(b"\n", start)
                while newline >= 0 and _spliced_newline(data, newline):
                    end = newline + 1
                    newline = data.find(b"\n", end)
                end = newline if newline >= 0 else len(data)
                text[start:end] = b" " * (end - start)
                index = end
            elif nxt == b"*":
                close = data.find(b"*/", start + 2)
                end = len(data) if close < 0 else close + 2
                text[start:end] = b" " * (end - start)
                index = end
            else:
                index = start + 1
        elif char == b"\\":
            length = _splice_length(data, start)
            if length:
                splices.append(start)
                index = start + length
            else:
                index = start + 1
        elif char == b'"':
            index = _skip_string(data, start, splices, text)
        else:
            index = _skip_literal(data, start, b"'", _CHARACTER_CHAR, splices)
    if not splices:
        return bytes(text), None
    compact, offsets = bytearray(), array("I")
    previous = 0
    for start in sorted(splices):
        compact += text[previous:start]
        offsets.extend(range(previous, start))
        previous = start + _splice_length(data, start)
    compact += text[previous:]
    offsets.extend(range(previous, len(text)))
    return bytes(compact), offsets


def check_include_guards(
    config: Config, scan: GuardScan, results: Results
) -> list[dict]:
    """Report guard deviations; return coverage diagnostics for undecidable cases."""
    selected = config.checks[RULE]
    options = config.include_guards
    gaps = []
    for path, guards in sorted(scan.files.items()):
        component = config.headers.get(path)
        if component not in selected or not config.standalone(path):
            continue
        for issue in _structure_issues(guards, options) + _pattern_issues(
            guards, options
        ):
            results.finding(
                RULE,
                component,
                issue.point,
                issue.message,
                issue.evidence,
                [],
                issue.subject,
            )
        # An accepted top-level #pragma once protects the file regardless.
        ambiguous = (
            () if options.pragma_once and guards.top_pragma_once else undef_gaps(guards)
        )
        for directive in ambiguous:
            gaps.append(
                {
                    **guards.position(directive.offset),
                    "code": "guard_undef_ambiguous",
                    "message": "#undef of the guard macro lies inside a nested "
                    "conditional; whether protection survives a repeated inclusion "
                    "cannot be decided from the source alone.",
                    "macro": guards.guard.macro,
                }
            )
    check_duplicate_guards(config, scan, results)
    return gaps


def check_duplicate_guards(config: Config, scan: GuardScan, results: Results) -> None:
    """Report guard macros shared by several managed headers (1.5.2, 2.6).

    Every managed header takes part, selected or not, because a duplicate in
    an unselected component shadows the selected one just the same. The
    comparison uses the scanned files, not translation units, so a header
    that no translation unit ever enters still counts.
    """
    groups: dict[str, list[Path]] = defaultdict(list)
    for path, guards in scan.files.items():
        if path in config.headers and guards.guard is not None:
            groups[guards.guard.macro].append(path)
    selected = config.checks[RULE]
    for macro, paths in sorted(groups.items()):
        members = sorted(paths)
        anchors = [path for path in members if config.headers[path] in selected]
        if len(members) < 2 or not anchors:
            continue
        anchor = scan.files[anchors[0]]
        component = config.headers[anchors[0]]
        point = anchor.position(anchor.guard.opening.offset)
        for path in members:
            opening = scan.files[path].guard.opening
            results.finding(
                RULE,
                component,
                point,
                f"{macro} is the internal include guard of {len(members)} managed "
                "headers; including two of them in one translation unit skips the "
                "later ones entirely.",
                {
                    "kind": "duplicate_guard",
                    "macro": macro,
                    "component": config.headers[path],
                    **scan.files[path].position(opening.offset),
                },
                [],
                macro,
            )


def record_external_guards(
    config: Config,
    scan: GuardScan,
    facts: dict,
    entries: list[int],
    results: Results,
) -> None:
    """Confirm external guard candidates with the include target of a translation unit.

    Only the preprocessor knows which file an #include names; a guard is
    redundant when that file already protects itself.
    """
    selected = config.checks[RULE]
    for edge in facts["includes"]:
        guards = scan.files.get(Path(edge["file"]))
        if guards is None:
            continue
        component = config.headers.get(guards.path) or config.sources.get(guards.path)
        candidate = guards.external_by_include.get(edge["offset"])
        if component not in selected or candidate is None:
            continue
        candidate.resolved[edge["offset"]] = edge["target"]
        protection = scan.protection(Path(edge["target"]))
        if protection is None or not (protection.macro or protection.pragma):
            continue
        candidate.reported = True
        macro = candidate.frame.macro
        results.finding(
            RULE,
            component,
            guards.position(candidate.frame.opening.offset),
            f"Redundant external include guard {macro} around "
            f"{Path(edge['target']).name}; "
            "the header's own protection already prevents reprocessing, and external "
            "guards are deprecated (1.5.3).",
            {
                "kind": "external_guard",
                "macro": macro,
                "include": location(edge),
                "target": edge["target"],
                "target_macro": protection.macro,
                "target_guard": protection.guard,
                "target_pragma": protection.pragma,
            },
            entries,
            macro,
        )


def external_guard_gaps(config: Config, scan: GuardScan) -> list[dict]:
    """Evidence the external guard check lacks: unreadable sources, unseen includes."""
    selected = config.checks[RULE]
    gaps = []
    for path in sorted(scan.unreadable):
        if config.sources.get(path) in selected:
            gaps.append(
                {
                    "code": "source_unreadable",
                    "file": str(path),
                    "message": "The source could not be read to look for external "
                    "include guards: " + scan.unreadable[path],
                }
            )
    for path, guards in sorted(scan.files.items()):
        component = config.headers.get(path) or config.sources.get(path)
        if component not in selected:
            continue
        for candidate in guards.external:
            if candidate.reported or candidate.include.offset in candidate.resolved:
                continue
            gaps.append(
                {
                    **guards.position(candidate.include.offset),
                    "code": "external_guard_unresolved",
                    "message": "The external guard's #include was not entered in any "
                    "successful translation unit, so its target is unknown.",
                    "macro": candidate.frame.macro,
                }
            )
    return gaps


def expected_macro(pattern: str, path: Path) -> str:
    """Expand a guard pattern: {STEM}/{FILE} uppercased, {stem}/{file} as written.

    Characters that cannot appear in a macro name become underscores.
    """
    values = {}
    for key in GUARD_PLACEHOLDERS:
        text = path.name if key.lower() == "file" else path.stem
        text = text.upper() if key.isupper() else text
        values[key] = re.sub(r"[^A-Za-z0-9_]", "_", text)
    return re.sub(r"\{([^{}]*)\}", lambda match: values[match.group(1)], pattern)


def _pattern_issues(guards: FileGuards, options: IncludeGuardOptions) -> list[_Issue]:
    guard = guards.guard
    if not options.pattern or guard is None:
        return []
    expected = expected_macro(options.pattern, guards.path)
    if guard.macro == expected:
        return []
    return [
        _Issue(
            guards.position(guard.opening.offset),
            f"Guard macro {guard.macro} does not follow the configured pattern "
            f"{options.pattern} (expected {expected}); predictable guard names can "
            "be verified mechanically (1.5.2, 2.6).",
            {
                "kind": "unpredictable_guard",
                "macro": guard.macro,
                "expected": expected,
                "pattern": options.pattern,
            },
            guard.macro,
        )
    ]


def _structure_issues(guards: FileGuards, options: IncludeGuardOptions) -> list[_Issue]:
    """Deviations of the file's protection from the configured form (1.5.2).

    Content in the guard's own #else/#elif branches is processed on a repeated
    inclusion, and an #undef of the guard macro in the guarded body removes the
    protection; one inside a nested conditional is left to ``undef_gaps``.
    """
    lines, guard = guards.lines, guards.guard
    first = _first_substantive(lines)
    issues = []
    if guards.pragma_once and not options.pragma_once:
        issues.append(
            _Issue(
                guards.position(guards.pragma_once[0].offset),
                "#pragma once is not accepted by checks.include_guards.pragma_once; "
                "protect the header with a unique internal include guard instead.",
                {"kind": "pragma_once_rejected"},
            )
        )
    if guard is None:
        # A top-level #pragma once, accepted or not, already accounts for the file.
        if first is None or (
            guards.pragma_once and (guards.top_pragma_once or not options.pragma_once)
        ):
            return issues
        issues.append(
            _Issue(
                guards.position(first.offset),
                "The header has no internal include guard; it must open with "
                "#ifndef GUARD immediately followed by #define GUARD and end with "
                "#endif.",
                {"kind": "missing_guard"},
            )
        )
        return issues
    macro = guard.macro
    if first.directive is not guard.opening:
        issues.append(
            _Issue(
                guards.position(first.offset),
                "Substantive content precedes the internal include guard; it is "
                "processed again on every repeated inclusion.",
                {
                    "kind": "content_before_guard",
                    "macro": macro,
                    "guard": _at(guards, guard.opening),
                },
                macro,
            )
        )
    issues.extend(_define_issues(guards, guard))
    issues.extend(_alternative_issues(guards, guard))
    issues.extend(_undef_issues(guards, guard))
    if guard.closing is None:
        issues.append(
            _Issue(
                guards.position(guard.opening.offset),
                "The include guard's #ifndef has no matching #endif.",
                {"kind": "unterminated_guard", "macro": macro},
                macro,
            )
        )
    elif guard.closing.index + 1 < len(lines):
        issues.append(
            _Issue(
                guards.position(lines[guard.closing.index + 1].offset),
                "Substantive content follows the include guard's #endif; it is "
                "processed again on every repeated inclusion.",
                {
                    "kind": "content_after_guard",
                    "macro": macro,
                    "guard": _at(guards, guard.opening),
                    "endif": _at(guards, guard.closing),
                },
                macro,
            )
        )
    return issues


def _define_issues(guards: FileGuards, guard: _Frame) -> list[_Issue]:
    if guard.define is not None:
        return []
    lines, macro = guards.lines, guard.macro
    following = lines[guard.opening.index + 1 :] or []
    directive = following[0].directive if following else None
    point = guards.position(guard.opening.offset)
    if (
        directive is not None
        and directive.kind == "define"
        and following[0].frame is guard
    ):
        defined = directive.macro_name()
        if defined != macro:
            return [
                _Issue(
                    point,
                    f"The include guard tests {macro} but defines {defined}, so "
                    "repeated inclusion is not prevented.",
                    {
                        "kind": "define_mismatch",
                        "macro": macro,
                        "defined": defined,
                        "define": _at(guards, directive),
                    },
                    macro,
                )
            ]
    later = next(
        (
            entry.directive
            for entry in lines[guard.opening.index + 1 :]
            if entry.directive is not None
            and entry.directive.kind == "define"
            and entry.frame is guard
            and entry.directive.macro_name() == macro
        ),
        None,
    )
    if later is not None:
        return [
            _Issue(
                point,
                f"The include guard must define {macro} immediately after testing "
                "it; earlier content is processed again on every repeated inclusion.",
                {
                    "kind": "define_misplaced",
                    "macro": macro,
                    "next": _at(guards, following[0]),
                    "define": _at(guards, later),
                },
                macro,
            )
        ]
    return [
        _Issue(
            point,
            f"The include guard tests {macro} but never defines it, so repeated "
            "inclusion is not prevented.",
            {"kind": "define_missing", "macro": macro},
            macro,
        )
    ]


def _alternative_issues(guards: FileGuards, guard: _Frame) -> list[_Issue]:
    """Substantive lines directly in the guard's own #else/#elif branches.

    They run whenever the header is included again with the macro defined.
    Branches of conditionals nested in the guarded body belong to other frames
    and never get here; an alternative holding only comments has no line.
    """
    lines, macro = guards.lines, guard.macro
    ends = [branch.index for branch in guard.branches[1:]]
    ends.append(guard.closing.index if guard.closing else len(lines))
    issues = []
    for branch, end in zip(guard.branches, ends):
        entry = next(
            (entry for entry in lines[branch.index + 1 : end] if guard.holds(entry)),
            None,
        )
        if entry is None:
            continue
        issues.append(
            _Issue(
                guards.position(entry.offset),
                f"Substantive content in the guard's #{branch.kind} branch is "
                f"processed on a repeated inclusion, when {macro} is already "
                "defined; it is not protected against being seen twice.",
                {
                    "kind": "content_in_alternative_branch",
                    "macro": macro,
                    "branch": _at(guards, branch),
                    "guard": _at(guards, guard.opening),
                },
                macro,
            )
        )
    return issues


def _guarded_body(guards: FileGuards, guard: _Frame) -> list[_Line]:
    """Lines after #define G up to the guard's first #else/#elif or its #endif."""
    if guard.define is None:
        return []
    end = (
        guard.branches[0].index
        if guard.branches
        else guard.closing.index
        if guard.closing
        else len(guards.lines)
    )
    return guards.lines[guard.define.index + 1 : end]


def _undef_issues(guards: FileGuards, guard: _Frame) -> list[_Issue]:
    """#undef of the guard macro directly in the guarded body.

    The macro state at the end of the body decides: an #undef that is followed
    by another #define of the macro before the body ends still leaves the
    header protected.
    """
    macro = guard.macro
    undefined = None
    for entry in _guarded_body(guards, guard):
        directive = entry.directive
        if entry.frame is not guard or directive is None:
            continue
        if directive.kind == "undef" and directive.macro_name() == macro:
            undefined = directive
        elif directive.kind == "define" and directive.macro_name() == macro:
            undefined = None
    if undefined is None:
        return []
    return [
        _Issue(
            guards.position(undefined.offset),
            f"The guard macro {macro} is undefined inside the guard, so a repeated "
            "inclusion is not prevented.",
            {
                "kind": "guard_undefined",
                "macro": macro,
                "undef": _at(guards, undefined),
                "guard": _at(guards, guard.opening),
            },
            macro,
        )
    ]


def undef_gaps(guards: FileGuards) -> list[_Directive]:
    """#undef of the guard macro nested in a conditional of the guarded body.

    Whether it runs depends on the translation unit, so the protection cannot
    be decided from the source alone.
    """
    guard = guards.guard
    if guard is None or guard.define is None:
        return []
    return [
        entry.directive
        for entry in _guarded_body(guards, guard)
        if entry.frame is not guard
        and entry.directive is not None
        and entry.directive.kind == "undef"
        and entry.directive.macro_name() == guard.macro
    ]


def _at(guards: FileGuards, target: _Directive | _Line) -> dict:
    return guards.position(target.offset)
