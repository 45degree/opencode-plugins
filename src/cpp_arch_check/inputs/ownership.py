"""Draft component and package ownership from existing build metadata.

The draft keeps the configuration text unchanged and appends components and
packages for compiled sources whose ownership is unambiguous. It reads the
compilation database, an existing CMake File API reply and the compiled
sources themselves. It never runs a build, never writes a CMake query and
never proposes allowed dependencies.
"""

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import tomllib

from .compilation import InvalidEntry, read_entries
from .config import Config, resolve_path


SOURCE_EXTENSIONS = {".c", ".C", ".cc", ".cpp", ".cxx", ".c++"}
HEADER_EXTENSIONS = {".h", ".hh", ".hpp", ".hxx"}
_QUOTE_OPTIONS = ("-iquote",)
_SEARCH_OPTIONS = ("-I",)
_INCLUDE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*(?:<([^>\n]+)>|"([^"\n]+)")', re.M)
_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+\Z")
_ESCAPES = {
    "\\": "\\\\",
    '"': '\\"',
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}


@dataclass
class SourceFacts:
    entries: list[int] = field(default_factory=list)
    quote_dirs: set[Path] = field(default_factory=set)
    search_dirs: set[Path] = field(default_factory=set)


@dataclass
class DatabaseFacts:
    total: int
    excluded: int = 0
    invalid: int = 0
    unsupported: int = 0
    sources: dict[Path, SourceFacts] = field(default_factory=dict)


@dataclass
class TargetFacts:
    name: str
    kind: str
    directory: Path
    configurations: set[str] = field(default_factory=set)
    abstract: bool = False


@dataclass
class ListedFile:
    generated: bool = False
    targets: dict[str, set[str]] = field(default_factory=dict)


@dataclass
class CMakeFacts:
    index: Path
    version: str
    build: Path
    configurations: list[str] = field(default_factory=list)
    targets: dict[str, TargetFacts] = field(default_factory=dict)
    files: dict[Path, ListedFile] = field(default_factory=dict)


def _directories(arguments: list[str], options: tuple[str, ...], directory: Path):
    """Resolve the values of the given include options against ``directory``."""
    dirs = set()
    index = 1
    while index < len(arguments):
        argument = arguments[index]
        for option in options:
            if argument == option:
                index += 1
                value = arguments[index] if index < len(arguments) else ""
            elif argument.startswith(option):
                value = argument[len(option) :]
            else:
                continue
            try:
                if value:
                    dirs.add(resolve_path(directory, value, "include directory"))
            except (OSError, ValueError, RuntimeError):
                pass
            break
        index += 1
    return dirs


def _database(config: Config) -> DatabaseFacts:
    """Collect the compiled C and C++ sources without judging the commands."""
    facts = DatabaseFacts(total=0)
    for entry in read_entries(config.database):
        facts.total += 1
        if isinstance(entry, InvalidEntry):
            facts.invalid += 1
        elif config.excluded(entry.source):
            facts.excluded += 1
        elif entry.source.suffix not in SOURCE_EXTENSIONS:
            facts.unsupported += 1
        else:
            record = facts.sources.setdefault(entry.source, SourceFacts())
            record.entries.append(entry.index)
            try:
                arguments = entry.argv(allow_null_arguments=True)
            except ValueError:
                # The source alone can still yield a suggestion, for example
                # from an existing CMake reply or a neighboring header.
                continue
            record.quote_dirs.update(
                _directories(arguments, _QUOTE_OPTIONS, entry.directory)
            )
            record.search_dirs.update(
                _directories(arguments, _SEARCH_OPTIONS, entry.directory)
            )
    return facts


def _without_comments(text: str) -> str:
    """Drop // and /* */ comments so commented includes do not count."""
    lines = []
    block = False
    for line in text.splitlines():
        kept = []
        index = 0
        while index < len(line):
            if block:
                end = line.find("*/", index)
                if end < 0:
                    break
                block, index = False, end + 2
            elif line.startswith("//", index):
                break
            elif line.startswith("/*", index):
                block, index = True, index + 2
            else:
                kept.append(line[index])
                index += 1
        lines.append("".join(kept))
    return "\n".join(lines)


def _includes(source: Path) -> list[tuple[str, bool]]:
    """Return the include targets of a source as (path text, quoted)."""
    try:
        text = source.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return []
    return [
        (angle or quoted, not angle)
        for angle, quoted in _INCLUDE.findall(_without_comments(text))
    ]


def _resolve(target: str, quoted: bool, source: Path, facts: SourceFacts):
    """Resolve one include the way the compiler searches quote paths."""
    path = Path(target)
    if path.is_absolute():
        return path.resolve() if path.is_file() else None
    # Quoted includes search the including file's directory and the -iquote
    # directories first; both forms then search the -I directories.
    directories = [source.parent] if quoted else []
    directories.extend(sorted(facts.quote_dirs) if quoted else [])
    directories.extend(sorted(facts.search_dirs))
    for directory in directories:
        candidate = directory / path
        if candidate.is_file():
            return candidate.resolve()
    return None


def _pair(source: Path, facts: SourceFacts, config: Config) -> dict[Path, str]:
    """Return the same-stem headers the source includes, with their names."""
    found = {}
    for target, quoted in _includes(source):
        path = _resolve(target, quoted, source, facts)
        if (
            path is not None
            and path.stem == source.stem
            and path.suffix in HEADER_EXTENSIONS
            and not config.excluded(path)
        ):
            found.setdefault(path, target)
    return found


def _hints(source: Path, facts: SourceFacts, config: Config) -> list[Path]:
    """Return same-stem headers on the include path, one directory deep."""
    hints = set()
    directories = [source.parent, *sorted(facts.quote_dirs | facts.search_dirs)]
    for directory in directories:
        try:
            children = sorted(directory.iterdir()) if directory.is_dir() else []
        except OSError:
            continue
        for base in [directory, *(p for p in children if p.is_dir())]:
            for extension in sorted(HEADER_EXTENSIONS):
                candidate = base / f"{source.stem}{extension}"
                if candidate.is_file() and not config.excluded(candidate):
                    hints.add(candidate.resolve())
    return sorted(hints)


def _indexes(reply: Path) -> list[Path]:
    """Return the reply indexes; CMake names the current one last."""
    return (
        sorted(path for path in reply.glob("index-*.json") if path.is_file())
        if reply.is_dir()
        else []
    )


def _reply_directory(directory: Path) -> Path:
    for candidate in (
        directory / ".cmake" / "api" / "v1" / "reply",
        directory / "v1" / "reply",
        directory / "reply",
        directory,
    ):
        if _indexes(candidate):
            return candidate
    raise ValueError(
        f"no CMake File API reply (index-*.json) under {directory}; this tool only"
        " reads a reply that CMake wrote for an existing codemodel-v2 query"
    )


def _json(path: Path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _object(value, field) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be a JSON object")
    return value


def _array(value, field) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a JSON array")
    return value


def _text(value, field) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a nonempty string")
    return value


def _target(
    path: Path,
    identifier,
    configuration: str,
    abstract: bool,
    source: Path,
    config: Config,
    facts: CMakeFacts,
) -> None:
    """Record the files one target lists in one configuration."""
    target = _object(_json(path), str(path))
    if target.get("id") != identifier:
        raise ValueError(
            f"{path}: target id {target.get('id')!r} does not match the"
            f" codemodel reference {identifier!r}"
        )
    kind = _text(target.get("type"), f"{path}: type")
    # A custom target names its inputs; it owns none of them.
    if kind == "UTILITY":
        return
    paths = _object(target.get("paths"), f"{path}: paths")
    directory = resolve_path(
        source, _text(paths.get("source"), f"{path}: paths.source"), "paths.source"
    )
    record = facts.targets.setdefault(
        identifier,
        TargetFacts(_text(target.get("name"), f"{path}: name"), kind, directory),
    )
    record.configurations.add(configuration)
    record.abstract = abstract
    for key in ("sources", "interfaceSources"):
        for item in _array(target.get(key, []), f"{path}: {key}"):
            item = _object(item, f"{path}: {key} entry")
            file = resolve_path(
                source, _text(item.get("path"), f"{path}: {key} path"), "path"
            )
            if config.excluded(file):
                continue
            listed = facts.files.setdefault(file, ListedFile())
            listed.generated = listed.generated or item.get("isGenerated") is True
            listed.targets.setdefault(identifier, set()).add(configuration)


def _codemodel(reply: Path, config: Config) -> CMakeFacts:
    """Read the newest codemodel version 2 object of a reply directory."""
    index = _indexes(reply)[-1]
    objects = _array(
        _object(_json(index), str(index)).get("objects"), f"{index}: objects"
    )
    for item in objects:
        version = item.get("version") if isinstance(item, dict) else None
        if (
            isinstance(item, dict)
            and item.get("kind") == "codemodel"
            and isinstance(version, dict)
            and version.get("major") == 2
        ):
            break
    else:
        raise ValueError(f"{index} lists no codemodel version 2 object")
    path = index.parent / _text(item.get("jsonFile"), f"{index}: objects jsonFile")
    codemodel = _object(_json(path), str(path))
    if codemodel.get("kind") != "codemodel":
        raise ValueError(f"{path} is not a codemodel object")
    paths = _object(codemodel.get("paths"), f"{path}: paths")
    # paths.source and paths.build name the top-level directories; every
    # relative file path in the reply is relative to paths.source.
    roots = [
        _text(paths.get(key), f"{path}: paths.{key}") for key in ("source", "build")
    ]
    if not all(Path(root).is_absolute() for root in roots):
        raise ValueError(f"{path}: paths.source and paths.build must be absolute")
    source, build = (Path(root).resolve() for root in roots)
    minor = version.get("minor")
    facts = CMakeFacts(index, f"2.{minor if type(minor) is int else 0}", build)
    configurations = _array(codemodel.get("configurations"), f"{path}: configurations")
    for configuration in configurations:
        configuration = _object(configuration, f"{path}: configurations entry")
        name = _text(configuration.get("name"), f"{path}: configurations name")
        if name not in facts.configurations:
            facts.configurations.append(name)
        for key, abstract in (("targets", False), ("abstractTargets", True)):
            for reference in _array(configuration.get(key, []), f"{path}: {key}"):
                reference = _object(reference, f"{path}: {key} entry")
                _target(
                    path.parent
                    / _text(reference.get("jsonFile"), f"{path}: {key} jsonFile"),
                    reference.get("id"),
                    name,
                    abstract,
                    source,
                    config,
                    facts,
                )
    return facts


def _cmake(config: Config, cmake_api: Path | None):
    """Read the reply the user named, or the one beside the database.

    An explicit directory must hold a readable reply; the reply found on
    its own is only used when it can be read, and the note says so.
    """
    if cmake_api is not None:
        return _codemodel(_reply_directory(cmake_api.resolve()), config), ""
    reply = config.database.parent / ".cmake" / "api" / "v1" / "reply"
    if not _indexes(reply):
        return (
            None,
            "no reply beside the compilation database; only the database was read",
        )
    try:
        return _codemodel(reply, config), ""
    except (OSError, ValueError) as error:
        return None, (
            f"the reply beside the compilation database could not be read ({error});"
            " only the database was read"
        )


def _string(value: str) -> str:
    return (
        '"'
        + "".join(
            _ESCAPES.get(
                char,
                char if " " <= char != "\x7f" else f"\\u{ord(char):04X}",
            )
            for char in value
        )
        + '"'
    )


def _key(name: str) -> str:
    return name if _BARE_KEY.fullmatch(name) else _string(name)


def _array_of(values) -> str:
    return "[" + ", ".join(_string(value) for value in values) + "]"


def _display(path: Path, base: Path) -> str:
    """POSIX spelling below the base; other paths keep the platform spelling."""
    if path.is_relative_to(base):
        return path.relative_to(base).as_posix()
    return str(path)


def _entries(indices) -> str:
    """Compress sorted entry indices into runs such as ``0, 2-4, 7``."""
    runs: list[list[int]] = []
    for index in sorted(set(indices)):
        if runs and runs[-1][1] == index - 1:
            runs[-1][1] = index
        else:
            runs.append([index, index])
    return ", ".join(
        str(start) if start == end else f"{start}-{end}" for start, end in runs
    )


@dataclass
class Review:
    """A file that is listed for a human instead of being proposed."""

    path: Path
    code: str
    detail: str
    provenance: list[str] = field(default_factory=list)


@dataclass
class Proposal:
    """One single-header component with the comment lines that justify it."""

    name: str
    header: Path
    source: Path
    comments: list[str]
    package: str | None = None


@dataclass
class _Candidate:
    """The compiled sources and the same-stem headers that share one stem."""

    stem: str
    sources: list[Path]
    found: dict[Path, str]
    source: Path | None
    entries: tuple = ()

    @property
    def files(self) -> list[Path]:
        return [self.source, *self.found] if self.source else list(self.found)


def draft_ownership(
    config_file: Path, text: str, config: Config, cmake_api: Path | None = None
) -> str:
    """Return the configuration text followed by proposed ownership."""
    return _Draft(config_file, text, config, cmake_api).build()


class _Draft:
    """Proposals and review items for one configuration and build tree."""

    def __init__(self, config_file, text, config, cmake_api):
        self.config = config
        self.text = text
        self.base = config_file.parent
        self.database = _database(config)
        self.cmake, self.cmake_note = _cmake(config, cmake_api)
        self.declared = config.headers | config.sources
        self.components = set(config.components)
        self.groups = set(config.release_units) - set(config.packages)
        self.listed = self.cmake.files if self.cmake else {}
        self.build_dirs = {config.database.parent} | (
            {self.cmake.build} if self.cmake else set()
        )
        self.review: list[Review] = []
        self.proposals: list[Proposal] = []
        self.packages: dict[str, str] = {}

    # Where a file was seen.

    def show(self, path):
        return _display(path, self.base)

    def owners(self, path):
        return self.listed[path].targets if path in self.listed else {}

    def provenance(self, path, entries=()):
        """Describe where a file was seen: database entries and CMake targets."""
        parts = []
        if entries:
            parts.append(f"compile entries {_entries(entries)}")
        targets = sorted(
            self.owners(path).items(), key=lambda item: self.cmake.targets[item[0]].name
        )
        if targets:
            parts.append(
                "target "
                + ", ".join(
                    f"{self.cmake.targets[identifier].name}"
                    f" ({', '.join(sorted(names))})"
                    for identifier, names in targets
                )
            )
        return parts

    def describe(self, identifier):
        target = self.cmake.targets[identifier]
        abstract = ", abstract" if target.abstract else ""
        return (
            f"CMake target {target.name} ({target.kind}{abstract}) defined in"
            f" {self.show(target.directory)}; configurations"
            f" {', '.join(sorted(target.configurations))}"
        )

    def note(self, path, code, detail, entries=()):
        self.review.append(Review(path, code, detail, self.provenance(path, entries)))

    def generated(self, path):
        reasons = []
        if path in self.listed and self.listed[path].generated:
            reasons.append("marked generated by CMake")
        reasons.extend(
            f"inside the build directory {self.show(directory)}"
            for directory in sorted(self.build_dirs)
            if path.is_relative_to(directory)
        )
        return "; ".join(reasons)

    def several_targets(self, path):
        return len(self.owners(path)) > 1

    # One stem at a time.

    def build(self) -> str:
        stems: dict[str, list[Path]] = {}
        for source in self.database.sources:
            stems.setdefault(source.stem, []).append(source)
        headers: dict[str, list[Path]] = {}
        for path in self.listed:
            if path.suffix in HEADER_EXTENSIONS:
                headers.setdefault(path.stem, []).append(path)
        for stem in sorted(stems.keys() | headers.keys()):
            self._consider(
                self._candidate(stem, stems.get(stem, []), headers.get(stem, []))
            )
        self.review.sort(key=lambda item: str(item.path))
        draft = self._render()
        _verify(draft, self.proposals, self.packages)
        return draft

    def _candidate(self, stem, sources, headers) -> _Candidate:
        source = sorted(sources)[0] if len(sources) == 1 else None
        facts = self.database.sources.get(source)
        # Every same-stem header the inputs name: listed by CMake, included
        # by the source, or both.
        parts: dict[Path, list[str]] = {}
        for path in sorted(headers):
            parts.setdefault(path, []).append("listed in the CMake target")
        if source is not None:
            for path, target in _pair(source, facts, self.config).items():
                parts.setdefault(path, []).insert(0, f'included as "{target}"')
        found = {
            path: "same stem, " + ", ".join(found_parts)
            for path, found_parts in parts.items()
        }
        return _Candidate(
            stem, sorted(sources), found, source, tuple(facts.entries) if facts else ()
        )

    def _consider(self, candidate: _Candidate) -> None:
        """Decide one stem; each branch accounts for every file it names."""
        if len(candidate.sources) > 1:
            self._collision(candidate)
        elif candidate.source is None:
            self._header_only(candidate)
        elif candidate.source in self.declared:
            self._declared_source(candidate)
        elif any(path in self.declared for path in candidate.found):
            self._declared_header(candidate)
        elif candidate.stem in self.components:
            self._existing_component(candidate)
        elif not self._dropped(candidate):
            if len(candidate.found) > 1:
                self._multiple_headers(candidate)
            elif not candidate.found:
                self._unpaired(candidate)
            else:
                self._propose(candidate)

    def _collision(self, candidate: _Candidate) -> None:
        # The book requires unique file names; which file owns the stem is a
        # decision for the maintainers.
        sources, stem = candidate.sources, candidate.stem
        for path in sources:
            if path not in self.declared:
                self.note(
                    path,
                    "name_collision",
                    f"shares the stem {stem} with"
                    f" {', '.join(self.show(p) for p in sources if p != path)}",
                    self.database.sources[path].entries,
                )
        names = ", ".join(self.show(path) for path in sources)
        for path in candidate.found:
            if path not in self.declared:
                self.note(
                    path,
                    "name_collision",
                    f"several sources share the stem {stem}: {names}",
                )

    def _header_only(self, candidate: _Candidate) -> None:
        # Only CMake lists these headers: a header-only component or a second
        # header of some component, which is not for the tool to decide.
        for path in candidate.found:
            if path in self.declared:
                continue
            detail = self.generated(path)
            if detail:
                self.note(path, "generated", detail)
            elif self.several_targets(path):
                self.note(path, "multiple_targets", "listed by several CMake targets")
            elif candidate.stem in self.components:
                self.note(
                    path,
                    "existing_component",
                    f"component {candidate.stem} is already declared",
                )
            else:
                self.note(path, "unpaired_header", "no compiled source has this stem")

    def _declared_source(self, candidate: _Candidate) -> None:
        # Declared sources keep their component; the header they include
        # would have to be added there by hand.
        source = candidate.source
        for path in candidate.found:
            if path not in self.declared:
                self.note(
                    path,
                    "existing_component",
                    f"pairs with {self.show(source)}, which is declared in"
                    f" component {self.declared[source]}",
                    candidate.entries,
                )

    def _declared_header(self, candidate: _Candidate) -> None:
        source = candidate.source
        known = next(path for path in candidate.found if path in self.declared)
        owner = self.declared[known]
        self.note(
            source,
            "existing_component",
            f"pairs with {self.show(known)}, which is declared in component {owner}",
            candidate.entries,
        )
        for path in candidate.found:
            if path not in self.declared:
                self.note(
                    path,
                    "existing_component",
                    f"also pairs with {self.show(source)}; {self.show(known)} is"
                    f" declared in component {owner}",
                    candidate.entries,
                )

    def _existing_component(self, candidate: _Candidate) -> None:
        for path in candidate.files:
            self.note(
                path,
                "existing_component",
                f"component {candidate.stem} is already declared",
                candidate.entries,
            )

    def _dropped(self, candidate: _Candidate) -> bool:
        """List generated files and files of several targets; report the rest."""
        dropped = []
        for path in candidate.files:
            detail = self.generated(path)
            if detail:
                dropped.append((path, "generated", detail))
            elif self.several_targets(path):
                dropped.append(
                    (path, "multiple_targets", "listed by several CMake targets")
                )
        if not dropped:
            return False
        for path, code, detail in dropped:
            self.note(path, code, detail, candidate.entries)
        # What is left cannot form a component on its own.
        source = candidate.source
        dropped_headers = [self.show(path) for path, _, _ in dropped if path != source]
        for path in candidate.files:
            if path not in [item[0] for item in dropped]:
                if path == source:
                    self.note(
                        path,
                        "unpaired_source",
                        f"its header {', '.join(dropped_headers)} is not proposed",
                        candidate.entries,
                    )
                else:
                    self.note(
                        path,
                        "unpaired_header",
                        f"its source {self.show(source)} is not proposed",
                        candidate.entries,
                    )
        return True

    def _multiple_headers(self, candidate: _Candidate) -> None:
        source = candidate.source
        names = sorted(self.show(path) for path in candidate.found)
        self.note(source, "multiple_headers", ", ".join(names), candidate.entries)
        for path in candidate.found:
            others = [name for name in names if name != self.show(path)]
            self.note(
                path,
                "multiple_headers",
                f"candidate for {self.show(source)} with {', '.join(others)}",
                candidate.entries,
            )

    def _unpaired(self, candidate: _Candidate) -> None:
        source = candidate.source
        detail = "includes no header with this stem"
        hints = _hints(source, self.database.sources[source], self.config)
        if hints:
            detail += "; same-stem headers on the include path: " + ", ".join(
                self.show(path) for path in hints
            )
        self.note(source, "unpaired_source", detail, candidate.entries)

    def _propose(self, candidate: _Candidate) -> None:
        source, (header, origin) = candidate.source, next(iter(candidate.found.items()))
        comments = [
            f"{self.show(source)} <- "
            + "; ".join(self.provenance(source, candidate.entries)),
            f"{self.show(header)} <- " + "; ".join([origin, *self.provenance(header)]),
        ]
        # Both files of a component belong to one package. A CMake target
        # stands for that package when exactly one target names both files.
        identifiers = sorted(
            {*self.owners(source), *self.owners(header)},
            key=lambda identifier: self.cmake.targets[identifier].name,
        )
        package = None
        if len(identifiers) == 1:
            target = self.cmake.targets[identifiers[0]]
            description = self.describe(identifiers[0])
            if target.name in self.groups:
                comments.append(
                    f"package not proposed <- CMake target {target.name} is an"
                    " existing package group"
                )
            else:
                package = target.name
                if package in self.config.packages:
                    description += " (an existing package)"
                else:
                    self.packages.setdefault(package, description)
                comments.append(f"package {package} <- {description}")
        elif identifiers:
            comments.append(
                f"package not proposed <- {self.show(source)} and {self.show(header)}"
                " belong to different CMake targets: "
                + ", ".join(self.cmake.targets[i].name for i in identifiers)
            )
        self.proposals.append(
            Proposal(candidate.stem, header, source, comments, package)
        )

    # The text.

    def _render(self) -> str:
        base, config, database = self.base, self.config, self.database
        compiled = sum(len(record.entries) for record in database.sources.values())
        if self.cmake is None:
            cmake_line = f"# CMake File API: {self.cmake_note}."
        else:
            cmake_line = (
                f"# CMake File API reply {_display(self.cmake.index, base)}: codemodel"
                f" {self.cmake.version}, configurations"
                f" {', '.join(self.cmake.configurations)}, {len(self.cmake.targets)}"
                " targets."
            )
        lines = [
            "",
            "# cpp-arch-check ownership draft: review every proposed entry before use.",
            f"# Compilation database {_display(config.database, base)}: {database.total} entries"
            f" ({compiled} C or C++ sources, {database.excluded} excluded,"
            f" {database.invalid} invalid, {database.unsupported} other files).",
            cmake_line,
            "# Declared ownership above is unchanged; paths are relative to the configuration"
            " directory. Allowed dependencies are never inferred from these suggestions.",
        ]
        if not config.checks:
            lines.append(
                "# No check is enabled yet: before a check run, enable at least one"
                " check, for example with a [checks.dependency_graph] table; the check"
                " itself requires at least one component and one enabled check."
            )
        lines.append("")
        if self.review:
            lines.append("# Needs review: these files are not proposed.")
            for item in self.review:
                lines.append(
                    f"#   {_display(item.path, base)}: {item.code} - {item.detail}"
                    + "".join(f"; {part}" for part in item.provenance)
                )
        else:
            lines.append("# Needs review: nothing was left out.")
        for proposal in self.proposals:
            lines.extend(["", f"# [{proposal.name}] proposed"])
            lines.extend(f"#   {comment}" for comment in proposal.comments)
            lines.extend(
                [
                    f"[components.{_key(proposal.name)}]",
                    f"headers = {_array_of([_display(proposal.header, base)])}",
                    f"sources = {_array_of([_display(proposal.source, base)])}",
                ]
            )
            if proposal.package is not None:
                lines.append(f"package = {_string(proposal.package)}")
        for name, description in self.packages.items():
            lines.extend(
                [
                    "",
                    f"# [{name}] proposed",
                    f"#   {description}",
                    f"[packages.{_key(name)}]",
                ]
            )
        text = self.text if self.text.endswith("\n") else self.text + "\n"
        return text + "\n".join(lines) + "\n"


def _verify(draft: str, proposals: list[Proposal], packages: dict[str, str]) -> None:
    """Fail if the proposed tables cannot be appended to the configuration."""
    try:
        parsed = tomllib.loads(draft)
    except tomllib.TOMLDecodeError as error:
        raise ValueError(
            "the configuration layout cannot be extended with the proposed tables:"
            f" {error}"
        ) from error
    for name in [*(item.name for item in proposals), *packages]:
        if name not in {**parsed.get("components", {}), **parsed.get("packages", {})}:
            raise ValueError(f"the proposed table {name} is not in the draft")
