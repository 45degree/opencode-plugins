"""Draft component and package ownership from existing build metadata.

The draft keeps the configuration text unchanged and appends components and
packages for compiled sources whose ownership is unambiguous. It reads the
compilation database, an existing CMake File API reply and the compiled
sources themselves. It never runs a build, never writes a CMake query and
never proposes allowed dependencies.

Drafting runs in three stages. Collection reads the database, the CMake reply
and the declared ownership. Synthesis judges the candidate headers of every
compiled source, each claim carrying named evidence. Rendering turns the
outcome into the configuration text.
"""

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import tomllib

from ..evidence.draft_facts import DraftFacts, collect as collect_draft_facts
from .compilation import InvalidEntry, SOURCE_SUFFIXES, read_entries
from .config import Config, resolve_path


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
class CompileTask:
    """One accepted database entry, kept for the compiler fact collection."""

    index: int
    source: Path
    directory: Path
    arguments: tuple[str, ...] | None


@dataclass
class DatabaseFacts:
    total: int
    excluded: int = 0
    invalid: int = 0
    unsupported: int = 0
    sources: dict[Path, SourceFacts] = field(default_factory=dict)
    tasks: list[CompileTask] = field(default_factory=list)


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
        elif entry.source.suffix not in SOURCE_SUFFIXES:
            facts.unsupported += 1
        else:
            record = facts.sources.setdefault(entry.source, SourceFacts())
            record.entries.append(entry.index)
            try:
                arguments = entry.argv(allow_null_arguments=True)
            except ValueError:
                # The source alone can still yield a suggestion, for example
                # from an existing CMake reply or a neighboring header.
                facts.tasks.append(
                    CompileTask(entry.index, entry.source, entry.directory, None)
                )
                continue
            record.quote_dirs.update(
                _directories(arguments, _QUOTE_OPTIONS, entry.directory)
            )
            record.search_dirs.update(
                _directories(arguments, _SEARCH_OPTIONS, entry.directory)
            )
            facts.tasks.append(
                CompileTask(
                    entry.index, entry.source, entry.directory, tuple(arguments)
                )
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
class DraftInputs:
    """Everything the draft reads before any ownership is judged."""

    config: Config
    text: str
    base: Path
    database: DatabaseFacts
    cmake: CMakeFacts | None
    cmake_note: str
    declared: dict[Path, str]
    components: set[str]
    groups: set[str]
    listed: dict[Path, ListedFile]
    build_dirs: set[Path]
    facts: DraftFacts


def _test_source(path: Path, config: Config) -> bool:
    """Whether the configured conventions make the file a test file."""
    options = config.test_driver_options
    if any(path.name.endswith(suffix) for suffix in options.suffix):
        return True
    return any(
        path.is_relative_to((config.root / item).resolve())
        for item in options.directory
    )


def _collect(config_file, text, config, cmake_api, jobs=1, cache=None) -> DraftInputs:
    """Read the database, the CMake reply, the declarations and the compiler facts."""
    database = _database(config)
    cmake, cmake_note = _cmake(config, cmake_api)
    build_dirs = {config.database.parent} | ({cmake.build} if cmake else set())
    tasks = [
        (task.index, task.source, task.directory, task.arguments)
        for task in database.tasks
        if not any(task.source.is_relative_to(directory) for directory in build_dirs)
        and not _test_source(task.source, config)
    ]
    facts = collect_draft_facts(tasks, jobs=jobs, cache=cache)
    return DraftInputs(
        config=config,
        text=text,
        base=config_file.parent,
        database=database,
        cmake=cmake,
        cmake_note=cmake_note,
        declared=config.headers | config.sources,
        components=set(config.components),
        groups=set(config.release_units) - set(config.packages),
        listed=cmake.files if cmake else {},
        build_dirs=build_dirs,
        facts=facts,
    )


@dataclass
class Problem:
    """A file that is listed for a human instead of being proposed."""

    path: Path
    code: str
    detail: str
    provenance: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PackageNote:
    """Why a package was not proposed for a computed component."""

    kind: str
    targets: tuple[str, ...]


@dataclass
class Proposal:
    """One computed component and the facts that justify it."""

    name: str
    header: Path
    sources: tuple[Path, ...] = ()
    fragments: tuple[Path, ...] = ()
    definition_sources: int = 0
    same_root_sources: int = 0
    also: tuple[tuple[Path, tuple[Path, ...]], ...] = ()
    fragment_includers: tuple[tuple[Path, Path], ...] = ()
    header_only: bool = False
    root_name: str = ""
    shared_root: tuple[Path, ...] = ()
    entries: tuple[int, ...] = ()
    targets: tuple[tuple[str, tuple[str, ...]], ...] = ()
    package: str | None = None
    package_description: str = ""
    package_note: PackageNote | None = None


@dataclass
class DraftOutcome:
    """What synthesis decided: what to propose and what to list."""

    problems: list[Problem]
    proposals: list[Proposal]
    packages: dict[str, str]
    generated: int = 0
    tests: int = 0
    system: int = 0


_SANITISE = re.compile(r"[^0-9A-Za-z_]")


class _Synthesis:
    """Judge the sources, fragments and headers of one build tree."""

    def __init__(self, inputs: DraftInputs):
        self.config = inputs.config
        self.base = inputs.base
        self.database = inputs.database
        self.cmake = inputs.cmake
        self.listed = inputs.listed
        self.build_dirs = inputs.build_dirs
        self.declared = inputs.declared
        self.components = inputs.components
        self.groups = inputs.groups
        self.facts = inputs.facts
        self.problems: list[Problem] = []
        self.proposals: list[Proposal] = []
        self.packages: dict[str, str] = {}
        self.sources: set[Path] = set()
        self.headers: set[Path] = set()
        self.fragments: set[Path] = set()
        self.test_files: set[Path] = set()
        self.generated_files: set[Path] = set()
        self.system_files: set[Path] = set()
        self.owner: dict[Path, Path] = {}
        self.deciding: dict[Path, str] = {}
        self.also: dict[Path, set[Path]] = {}
        self.fragment_owner: dict[Path, Path] = {}
        self.fragment_includer: dict[Path, Path] = {}

    # Where a file was seen.

    def show(self, path):
        return _display(path, self.base)

    def listed_targets(self, path):
        return self.listed[path].targets if path in self.listed else {}

    def provenance(self, path, entries=()):
        """Describe where a file was seen: database entries and CMake targets."""
        parts = []
        if entries:
            parts.append(f"compile entries {_entries(entries)}")
        targets = sorted(
            self.listed_targets(path).items(), key=lambda item: self.cmake.targets[item[0]].name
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
        self.problems.append(
            Problem(path, code, detail, self.provenance(path, entries))
        )

    def is_test(self, path: Path) -> bool:
        return _test_source(path, self.config)

    def in_build_directory(self, path: Path) -> bool:
        return any(path.is_relative_to(directory) for directory in self.build_dirs)

    # The files the draft judges.

    def _scope(self) -> None:
        compiled = set(self.database.sources)
        self.system_files = set(self.facts.system)
        self.generated_files = {
            path for path in compiled if self.in_build_directory(path)
        } | {path for path, listed in self.listed.items() if listed.generated}
        observed = set(compiled) | set(self.listed)
        parsed = {entry.source for entry in self.facts.entries if entry.ok}
        for source in compiled - parsed:
            facts = self.database.sources.get(source)
            if facts is not None:
                observed.update(_pair(source, facts, self.config))
        for includer, included in self.facts.includes:
            observed.update((includer, included))
        for definition, declaration in self.facts.links:
            observed.update((definition, declaration))
        allowed = set()
        for path in observed:
            if path in self.generated_files:
                continue
            if self.config.excluded(path):
                continue
            if self.in_build_directory(path):
                continue
            if path in self.system_files:
                continue
            if self.is_test(path):
                self.test_files.add(path)
                continue
            allowed.add(path)
        self.sources = {path for path in allowed if path in compiled}
        self.headers = {path for path in allowed if path.suffix in HEADER_EXTENSIONS}
        fragments = set(self.config.fragment_suffixes)
        self.fragments = {path for path in allowed if path.suffix in fragments}

    # Which header each source owns.

    def _claims(self):
        same_root: dict[Path, set[Path]] = {}
        definition: dict[Path, set[Path]] = {}
        parsed = {entry.source for entry in self.facts.entries if entry.ok}
        includes: dict[Path, set[Path]] = {}
        for includer, included in self.facts.includes:
            includes.setdefault(includer, set()).add(included)
        for source in self.sources:
            if source in parsed:
                candidates = includes.get(source, set())
            else:
                facts = self.database.sources.get(source)
                candidates = set(_pair(source, facts, self.config)) if facts else set()
            for header in candidates:
                if header in self.headers and header.stem == source.stem:
                    same_root.setdefault(source, set()).add(header)
        for definition_file, header in self.facts.links:
            if definition_file in self.sources and header in self.headers:
                definition.setdefault(definition_file, set()).add(header)
        return same_root, definition

    def _decide(self, same_root, definition) -> None:
        for source in sorted(self.sources):
            entries = self.database.sources[source].entries
            candidates = same_root.get(source, set()) | definition.get(source, set())
            if source in self.declared:
                for header in sorted(candidates):
                    if header not in self.declared:
                        self.note(
                            header,
                            "existing_component",
                            f"pairs with {self.show(source)}, which is declared in"
                            f" component {self.declared[source]}",
                            entries,
                        )
                continue
            known = sorted(path for path in candidates if path in self.declared)
            if known:
                header, owner = known[0], self.declared[known[0]]
                self.note(
                    source,
                    "existing_component",
                    f"pairs with {self.show(header)}, which is declared in"
                    f" component {owner}",
                    entries,
                )
                for other in sorted(candidates - {header} - set(self.declared)):
                    self.note(
                        other,
                        "existing_component",
                        f"also pairs with {self.show(source)}; {self.show(header)} is"
                        f" declared in component {owner}",
                        entries,
                    )
                continue
            rooted = {header for header in candidates if header.stem == source.stem}
            both = rooted & same_root.get(source, set()) & definition.get(source, set())
            if len(both) == 1:
                # Include and definition agree on one same-root header.
                header = next(iter(both))
                if header.stem in self.components:
                    self._named_component(source, header, entries)
                    continue
                self.owner[source] = header
                self.deciding[source] = "same_root"
                self._record_extra(source, definition.get(source, set()), header)
                continue
            if len(rooted) == 1:
                header = next(iter(rooted))
                if header.stem in self.components:
                    self._named_component(source, header, entries)
                    continue
                self.owner[source] = header
                self.deciding[source] = "same_root"
                self._record_extra(source, definition.get(source, set()), header)
                continue
            if rooted:
                self.note(
                    source,
                    "multiple_headers",
                    ", ".join(sorted(self.show(path) for path in rooted)),
                    entries,
                )
                continue
            linked = definition.get(source, set())
            if len(linked) == 1:
                header = next(iter(linked))
                if header.stem in self.components:
                    self._named_component(source, header, entries)
                    continue
                self.owner[source] = header
                self.deciding[source] = "definition"
                self._record_extra(source, linked, header)
                continue
            if linked:
                self.note(
                    source,
                    "multiple_headers",
                    ", ".join(sorted(self.show(path) for path in linked)),
                    entries,
                )
                continue
            detail = "includes no header with this stem"
            hints = _hints(source, self.database.sources[source], self.config)
            if hints:
                detail += "; same-stem headers on the include path: " + ", ".join(
                    self.show(path) for path in hints
                )
            self.note(source, "unpaired_source", detail, entries)

    def _named_component(self, source: Path, header: Path, entries) -> None:
        name = header.stem
        self.note(
            source,
            "existing_component",
            f"component {name} is already declared",
            entries,
        )
        self.note(
            header,
            "existing_component",
            f"component {name} is already declared",
            entries,
        )

    def _record_extra(self, source: Path, linked, header: Path) -> None:
        extra = {path for path in linked if path != header}
        if extra:
            self.also[source] = extra

    # Which component each fragment belongs to.

    def _fragments(self) -> None:
        includers: dict[Path, set[Path]] = {}
        inside = self.sources | self.headers | self.fragments
        for includer, included in self.facts.includes:
            if included in self.fragments and includer in inside:
                includers.setdefault(included, set()).add(includer)

        def owner_of(includer: Path):
            if includer in self.owner:
                return self.owner[includer]
            if includer in self.headers:
                return includer
            return self.fragment_owner.get(includer)

        # A fragment belongs to its includer's component; a chain resolves once
        # the fragment below it is placed.
        changed = True
        while changed:
            changed = False
            for fragment in sorted(self.fragments):
                if fragment in self.fragment_owner:
                    continue
                owners = {owner_of(includer) for includer in includers.get(fragment, ())}
                owners.discard(None)
                if len(owners) == 1:
                    self.fragment_owner[fragment] = next(iter(owners))
                    changed = True
        for fragment in sorted(self.fragments):
            owners = {owner_of(includer) for includer in includers.get(fragment, ())}
            owners.discard(None)
            unresolved = sorted(
                includer
                for includer in includers.get(fragment, ())
                if owner_of(includer) is None
            )
            if fragment not in includers:
                self.note(fragment, "unpaired_fragment", "no project file includes it")
            elif unresolved:
                self.note(
                    fragment,
                    "unpaired_fragment",
                    "included by files without a computed component: "
                    + ", ".join(self.show(path) for path in unresolved),
                )
            elif len(owners) > 1:
                self.note(
                    fragment,
                    "shared_fragment",
                    "included by files of different components: "
                    + ", ".join(sorted(self.show(path) for path in owners)),
                )
            else:
                owner = next(iter(owners))
                if owner in self.declared:
                    self.note(
                        fragment,
                        "existing_component",
                        f"included by {self.show(owner)}, which is declared in"
                        f" component {self.declared[owner]}",
                    )
                    continue
                candidates = sorted(includers[fragment])
                self.fragment_includer[fragment] = (
                    owner if owner in candidates else candidates[0]
                )
        # Only fragments with nothing to report stay in a component.
        for problem in self.problems:
            self.fragment_owner.pop(problem.path, None)
            self.fragment_includer.pop(problem.path, None)

    # The computed components.

    def _prefixes(self, header: Path) -> list[str]:
        """Directory names to prefix a colliding root name with, nearest first."""
        parent = header.parent
        if parent.is_relative_to(self.base):
            parts = list(parent.relative_to(self.base).parts)
        else:
            parts = [part for part in parent.parts if part not in ("/", "\\")]
        prefixes = []
        for part in reversed(parts):
            name = _SANITISE.sub("_", part).strip("_")
            if name:
                prefixes.append(name)
        return prefixes or ["root"]

    def _names(self) -> dict[Path, str]:
        by_root: dict[str, list[Path]] = {}
        for header in self.headers:
            by_root.setdefault(header.stem, []).append(header)
        names: dict[Path, str] = {}
        taken = set(self.components)
        for root, headers in sorted(by_root.items()):
            if len(headers) == 1:
                names[headers[0]] = root
                taken.add(root)
        for root, headers in sorted(by_root.items()):
            if len(headers) == 1:
                continue
            for header in sorted(headers):
                prefixes = self._prefixes(header)
                name = f"{prefixes[0]}_{root}"
                index = 1
                while name in taken and index < len(prefixes):
                    name = f"{prefixes[index]}_{name}"
                    index += 1
                base, count = name, 2
                while name in taken:
                    name = f"{base}_{count}"
                    count += 1
                names[header] = name
                taken.add(name)
        return names

    def _components(self) -> None:
        names = self._names()
        roots: dict[str, list[Path]] = {}
        for header in self.headers:
            roots.setdefault(header.stem, []).append(header)
        members: dict[Path, dict[str, set[Path]]] = {}
        for header in self.headers:
            members.setdefault(header, {"sources": set(), "fragments": set()})
        for source, header in self.owner.items():
            members[header]["sources"].add(source)
        for fragment, header in self.fragment_owner.items():
            members[header]["fragments"].add(fragment)
        proposals = []
        noted = {
            problem.path
            for problem in self.problems
            if problem.code == "existing_component"
        }
        for header in sorted(members):
            if header in self.declared:
                continue
            sources = sorted(members[header]["sources"])
            fragments = sorted(members[header]["fragments"])
            if header.stem in self.components:
                if header in noted:
                    continue
                entries = tuple(
                    index
                    for source in sources
                    for index in self.database.sources[source].entries
                )
                self.note(
                    header,
                    "existing_component",
                    f"component {header.stem} is already declared",
                    entries,
                )
                for source in sources:
                    self.note(
                        source,
                        "existing_component",
                        f"component {header.stem} is already declared",
                        self.database.sources[source].entries,
                    )
                continue
            entries = sorted(
                {
                    index
                    for source in sources
                    for index in self.database.sources[source].entries
                }
            )
            targets: dict[str, set[str]] = {}
            for path in (header, *sources):
                for identifier, configurations in self.listed_targets(path).items():
                    targets.setdefault(
                        self.cmake.targets[identifier].name, set()
                    ).update(configurations)
            package, description, note = self._package(header, sources, fragments)
            proposals.append(
                Proposal(
                    name=names[header],
                    header=header,
                    sources=tuple(sources),
                    fragments=tuple(fragments),
                    definition_sources=sum(
                        1
                        for source in sources
                        if self.deciding.get(source) == "definition"
                    ),
                    same_root_sources=sum(
                        1
                        for source in sources
                        if self.deciding.get(source) == "same_root"
                    ),
                    also=tuple(
                        (source, tuple(sorted(self.also[source])))
                        for source in sources
                        if self.also.get(source)
                    ),
                    fragment_includers=tuple(
                        (fragment, self.fragment_includer[fragment])
                        for fragment in fragments
                    ),
                    header_only=not sources and not fragments,
                    root_name=header.stem,
                    shared_root=(
                        tuple(sorted(roots[header.stem]))
                        if len(roots[header.stem]) > 1
                        else ()
                    ),
                    entries=tuple(entries),
                    targets=tuple(
                        (name, tuple(sorted(configurations)))
                        for name, configurations in sorted(targets.items())
                    ),
                    package=package,
                    package_description=description,
                    package_note=note,
                )
            )
        self.proposals = sorted(
            proposals, key=lambda item: (item.name, str(item.header))
        )

    def _package(self, header: Path, sources, fragments):
        identifiers = set(self.listed_targets(header))
        for path in (*sources, *fragments):
            identifiers.update(self.listed_targets(path))
        if not identifiers:
            return None, "", None
        names = sorted(
            self.cmake.targets[identifier].name for identifier in identifiers
        )
        if len(identifiers) > 1:
            return None, "", PackageNote("different_targets", tuple(names))
        identifier = next(iter(identifiers))
        target = self.cmake.targets[identifier]
        if target.name in self.groups:
            return None, "", PackageNote("group", (target.name,))
        description = self.describe(identifier)
        if target.name in self.config.packages:
            description += " (an existing package)"
        else:
            self.packages.setdefault(target.name, description)
        return target.name, description, None

    # The problems.

    _PARSE_CODES = frozenset({"clang_diagnostic", "analysis_failed"})

    def _diagnostics(self) -> None:
        grouped: dict[tuple, list[int]] = {}
        for entry in self.facts.entries:
            for diagnostic in entry.diagnostics:
                path = diagnostic["file"] or entry.source
                if (
                    path in self.test_files
                    or path in self.generated_files
                    or path in self.system_files
                    or self.config.excluded(path)
                    or self.in_build_directory(path)
                ):
                    continue
                detail = (
                    f"line {diagnostic['line']}, column {diagnostic['column']}:"
                    f" {diagnostic['message']}"
                )
                grouped.setdefault((path, detail), []).append(entry.index)
        for (path, detail), entries in grouped.items():
            self.note(path, "clang_diagnostic", detail, entries)
        for entry in self.facts.entries:
            if entry.ok:
                continue
            self.note(
                entry.source,
                "analysis_failed",
                f"could not parse the translation unit: {entry.error}",
                [entry.index],
            )

    def run(self) -> DraftOutcome:
        self._scope()
        same_root, definition = self._claims()
        self._decide(same_root, definition)
        self._fragments()
        self._components()
        self._diagnostics()
        self.problems.sort(
            key=lambda item: (
                0 if item.code in self._PARSE_CODES else 1,
                item.code,
                str(item.path),
            )
        )
        return DraftOutcome(
            self.problems,
            self.proposals,
            self.packages,
            generated=len(self.generated_files),
            tests=len(self.test_files),
            system=len(self.system_files),
        )


def _render(inputs: DraftInputs, outcome: DraftOutcome) -> str:
    """Turn one outcome into the draft text appended to the configuration."""
    base, config, database = inputs.base, inputs.config, inputs.database
    compiled = sum(len(record.entries) for record in database.sources.values())
    if inputs.cmake is None:
        cmake_line = f"# CMake File API: {inputs.cmake_note}."
    else:
        cmake_line = (
            f"# CMake File API reply {_display(inputs.cmake.index, base)}: codemodel"
            f" {inputs.cmake.version}, configurations"
            f" {', '.join(inputs.cmake.configurations)}, {len(inputs.cmake.targets)}"
            " targets."
        )
    lines = [
        "",
        "# cpp-arch-check ownership draft: review every proposed entry before use.",
        f"# Compilation database {_display(config.database, base)}: {database.total} entries"
        f" ({compiled} C or C++ sources, {database.excluded} excluded,"
        f" {database.invalid} invalid, {database.unsupported} other files).",
        f"# Ownership parsing: {inputs.facts.parsed} entries parsed,"
        f" {inputs.facts.reused} entries reused, {inputs.facts.failed} entries failed;"
        f" {inputs.facts.warnings} warnings.",
        f"# Ownership scope: {outcome.generated} generated files, {outcome.tests} test"
        f" files, {outcome.system} system headers excluded.",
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
    if outcome.problems:
        lines.append(
            f"# Needs review: {len(outcome.problems)} problems remain;"
            " these files are not proposed."
        )
        for item in outcome.problems:
            lines.append(
                f"#   {_display(item.path, base)}: {item.code} - {item.detail}"
                + "".join(f"; {part}" for part in item.provenance)
            )
    else:
        lines.append("# Needs review: nothing was left out.")
    for proposal in outcome.proposals:
        lines.extend(["", f"# [{proposal.name}] proposed"])
        if proposal.sources:
            parts = []
            if proposal.definition_sources:
                parts.append(f"{proposal.definition_sources} by definition link")
            if proposal.same_root_sources:
                parts.append(f"{proposal.same_root_sources} by same-root include")
            lines.append("#   sources: " + ", ".join(parts))
        if proposal.header_only:
            lines.append("#   header only")
        if proposal.shared_root:
            lines.append(
                f"#   generated name: {proposal.name}; root name {proposal.root_name}"
                " is shared by "
                + ", ".join(_display(path, base) for path in proposal.shared_root)
            )
        for source, headers in proposal.also:
            lines.append(
                "#   also defines entities declared in other headers: "
                f"{_display(source, base)} -> "
                + ", ".join(_display(header, base) for header in headers)
            )
        for fragment, includer in proposal.fragment_includers:
            lines.append(
                f"#   fragment: {_display(fragment, base)} <- included by"
                f" {_display(includer, base)}"
            )
        if proposal.entries or proposal.targets:
            parts = []
            if proposal.entries:
                parts.append(f"compile entries {_entries(proposal.entries)}")
            if proposal.targets:
                parts.append(
                    "target "
                    + ", ".join(
                        f"{name} ({', '.join(configurations)})"
                        for name, configurations in proposal.targets
                    )
                )
            lines.append("#   " + "; ".join(parts))
        if proposal.package is not None:
            lines.append(
                f"#   package {proposal.package} <- {proposal.package_description}"
            )
        if proposal.package_note is not None:
            note = proposal.package_note
            if note.kind == "group":
                lines.append(
                    f"#   package not proposed <- CMake target {note.targets[0]}"
                    " is an existing package group"
                )
            else:
                lines.append(
                    "#   package not proposed <- the component's files belong to"
                    " different CMake targets: " + ", ".join(note.targets)
                )
        headers = [proposal.header, *proposal.fragments]
        lines.extend(
            [
                f"[components.{_key(proposal.name)}]",
                f"headers = {_array_of([_display(path, base) for path in headers])}",
            ]
        )
        if proposal.sources:
            lines.append(
                f"sources = {_array_of([_display(path, base) for path in proposal.sources])}"
            )
        if proposal.fragments:
            lines.append(
                "header_kinds = { "
                + ", ".join(
                    f'{_string(_display(path, base))} = "fragment"'
                    for path in proposal.fragments
                )
                + " }"
            )
        if proposal.package is not None:
            lines.append(f"package = {_string(proposal.package)}")
    for name, description in outcome.packages.items():
        lines.extend(
            [
                "",
                f"# [{name}] proposed",
                f"#   {description}",
                f"[packages.{_key(name)}]",
            ]
        )
    text = inputs.text if inputs.text.endswith("\n") else inputs.text + "\n"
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


def draft_ownership(
    config_file: Path,
    text: str,
    config: Config,
    cmake_api: Path | None = None,
    jobs: int = 1,
    cache: Path | None = None,
) -> str:
    """Return the configuration text followed by proposed ownership."""
    inputs = _collect(config_file, text, config, cmake_api, jobs=jobs, cache=cache)
    outcome = _Synthesis(inputs).run()
    draft = _render(inputs, outcome)
    _verify(draft, outcome.proposals, outcome.packages)
    return draft
