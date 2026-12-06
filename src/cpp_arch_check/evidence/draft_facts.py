"""Facts the ownership draft reads from the compiler.

One parse per distinct production compile entry yields three kinds of facts:
definition-to-declaration links between files, the include edges of each
translation unit with their system-header marks, and the compiler
diagnostics. The collector runs no build and writes nothing beside the
optional cache.
"""

from dataclasses import dataclass, field
import gc
import hashlib
import multiprocessing
import json
import multiprocessing
import os
from pathlib import Path

from .. import tool_version, tune_collector
from .cindex_compat import cindex
from .clang_backend import Analyzer
from ..inputs.compilation import analysis_arguments


_RECORD_KINDS = frozenset(
    {
        "CLASS_DECL",
        "STRUCT_DECL",
        "UNION_DECL",
        "CLASS_TEMPLATE",
        "CLASS_TEMPLATE_PARTIAL_SPECIALIZATION",
    }
)
_ENTITY_KINDS = frozenset(
    {
        "CLASS_DECL",
        "CLASS_TEMPLATE",
        "CLASS_TEMPLATE_PARTIAL_SPECIALIZATION",
        "CONCEPT_DECL",
        "CONSTRUCTOR",
        "CONVERSION_FUNCTION",
        "CXX_METHOD",
        "DESTRUCTOR",
        "ENUM_DECL",
        "FUNCTION_DECL",
        "FUNCTION_TEMPLATE",
        "STRUCT_DECL",
        "UNION_DECL",
        "VAR_DECL",
    }
)


@dataclass
class EntryFacts:
    """What one compile entry showed the compiler."""

    index: int
    source: Path
    ok: bool = True
    error: str = ""
    diagnostics: list[dict] = field(default_factory=list)
    warnings: int = 0
    links: list[tuple[Path, Path]] = field(default_factory=list)
    includes: list[tuple[Path, Path]] = field(default_factory=list)
    system: list[Path] = field(default_factory=list)
    files: list[Path] = field(default_factory=list)


@dataclass
class DraftFacts:
    """The compiler facts of every parsed production entry."""

    entries: list[EntryFacts] = field(default_factory=list)
    links: set[tuple[Path, Path]] = field(default_factory=set)
    includes: set[tuple[Path, Path]] = field(default_factory=set)
    system: set[Path] = field(default_factory=set)
    parsed: int = 0
    reused: int = 0
    failed: int = 0
    warnings: int = 0


def _clean(name: str, directory) -> Path:
    """Resolve one compiler path and normalise it."""
    path = Path(name)
    if not path.is_absolute():
        path = Path(directory) / path
    return Path(os.path.normpath(path))


_ANALYZER = None


def _analyzer() -> Analyzer:
    global _ANALYZER
    if _ANALYZER is None:
        _ANALYZER = Analyzer()
    return _ANALYZER


_SOURCES: dict[Path, bytes] = {}


def _defaulted(cursor, directory) -> bool:
    """Whether an out-of-line ``= default`` or ``= delete`` defines the entity.

    libclang neither marks a defaulted member of a class template defined
    outside its class as a definition nor extends the cursor over the
    ``= default`` part, so the source text after the cursor decides.
    """
    location = cursor.location
    if location.file is None:
        return False
    path = _clean(location.file.name, directory)
    text = _SOURCES.get(path)
    if text is None:
        try:
            text = path.read_bytes()
        except OSError:
            return False
        _SOURCES[path] = text
    end = text.find(b";", location.offset)
    if end < 0:
        return False
    compact = b"".join(text[location.offset : end].split())
    return b"=default" in compact or b"=delete" in compact


def _links(translation, directory) -> tuple[set, set]:
    """Return definition-to-declaration links and the files they name."""
    sites = {}
    unit = translation.unit
    pending = list(unit.cursor.get_children())
    while pending:
        cursor = pending.pop()
        kind = cursor.kind
        if kind.name in {"NAMESPACE", "LINKAGE_SPEC"} or kind.name in _RECORD_KINDS:
            pending.extend(cursor.get_children())
        if kind.name not in _ENTITY_KINDS:
            continue
        location = cursor.location
        if location.file is None:
            continue
        usr = cursor.get_usr()
        if not usr or cursor.linkage.name != "EXTERNAL":
            continue
        path = _clean(location.file.name, directory)
        definitions, declarations = sites.setdefault(
            cursor.canonical.get_usr() or usr, (set(), set())
        )
        is_definition = cursor.is_definition() or (
            kind.name in {"CONSTRUCTOR", "DESTRUCTOR", "CXX_METHOD"}
            and _defaulted(cursor, directory)
        )
        (definitions if is_definition else declarations).add(path)
    links = set()
    files = set()
    for definitions, declarations in sites.values():
        for definition in definitions:
            for declaration in declarations:
                if definition != declaration:
                    links.add((definition, declaration))
                    files.update((definition, declaration))
    return links, files


def _includes(translation, directory) -> tuple[set, set, set]:
    """Return include edges, the files they name and system-header marks."""
    includes, files, system = set(), set(), set()
    for inclusion in translation.unit.get_includes():
        included = inclusion.include
        if included is None:
            continue
        includer = _clean(inclusion.source.name, directory)
        target = _clean(included.name, directory)
        includes.add((includer, target))
        files.update((includer, target))
        if translation.system_header(included):
            system.add(target)
    return includes, files, system


def _diagnostics(translation) -> tuple[list, int]:
    """Return the error diagnostics and the warning count."""
    errors, warnings = [], 0
    for diagnostic in translation.unit.diagnostics:
        severity = diagnostic.severity
        if severity < cindex.Diagnostic.Warning:
            continue
        if severity == cindex.Diagnostic.Warning:
            warnings += 1
            continue
        point = translation.position(diagnostic.location)
        errors.append(
            {
                "file": Path(point["file"]) if point else None,
                "line": point["line"] if point else 0,
                "column": point["column"] if point else 0,
                "message": diagnostic.spelling,
            }
        )
    return errors, warnings


def _failed(index, source, error) -> EntryFacts:
    message = error if isinstance(error, str) else f"{type(error).__name__}: {error}"
    return EntryFacts(index, source, False, message)


def entry_facts(task) -> EntryFacts:
    """Parse one prepared compile entry; the worker of the serial and pool path."""
    index, source, directory, argv = task
    analyzer = _analyzer()
    try:
        translation = analyzer.translation_unit(argv, Path(directory))
    except Exception as error:  # libclang raises plain exceptions
        return _failed(index, source, error)
    links, seen = _links(translation, directory)
    includes, included, system = _includes(translation, directory)
    errors, warnings = _diagnostics(translation)
    files = seen | included | {source}
    entry = EntryFacts(
        index,
        source,
        True,
        "",
        errors,
        warnings,
        sorted(links),
        sorted(includes),
        sorted(system),
        sorted(files),
    )
    del translation
    if multiprocessing.parent_process() is not None:
        # A pool worker parses hundreds of entries and keeps nothing between
        # them: what this one left behind goes now, not at the next count.
        gc.collect()
    return entry


def _entry_key(tool: str, source: Path, directory, arguments) -> str:
    """The key of an entry's record: what collects the facts, and the parse."""
    digest = hashlib.sha1()
    for part in (tool, str(source), str(directory), *(arguments or ())):
        digest.update(part.encode("utf-8", "surrogateescape"))
        digest.update(b"\0")
    return digest.hexdigest()


def _cache_file(cache, key: str) -> Path:
    return Path(cache) / f"{key}.json"


def _fresh(path: Path) -> bool:
    """Whether every file the cached entry saw still has its size and mtime."""
    try:
        record = json.loads(path.read_text())
    except (OSError, ValueError):
        return False
    stored = record.get("files")
    if not isinstance(stored, dict):
        return False
    try:
        for name, stamp in stored.items():
            stat = os.stat(name)
            if [stat.st_mtime_ns, stat.st_size] != stamp:
                return False
    except OSError:
        return False
    return True


def _load(path: Path) -> EntryFacts:
    record = json.loads(path.read_text())["entry"]
    diagnostics = []
    for item in record["diagnostics"]:
        item = dict(item)
        item["file"] = Path(item["file"]) if item.get("file") else None
        diagnostics.append(item)
    return EntryFacts(
        record["index"],
        Path(record["source"]),
        record["ok"],
        record["error"],
        diagnostics,
        record["warnings"],
        [
            (Path(definition), Path(declaration))
            for definition, declaration in record["links"]
        ],
        [(Path(includer), Path(included)) for includer, included in record["includes"]],
        [Path(item) for item in record["system"]],
        [Path(item) for item in record["files"]],
    )


def _store(path: Path, entry: EntryFacts) -> None:
    try:
        stamps = {}
        for name in entry.files:
            stat = os.stat(name)
            stamps[str(name)] = [stat.st_mtime_ns, stat.st_size]
        diagnostics = []
        for item in entry.diagnostics:
            item = dict(item)
            item["file"] = str(item["file"]) if item.get("file") else None
            diagnostics.append(item)
        record = {
            "entry": {
                "index": entry.index,
                "source": str(entry.source),
                "ok": entry.ok,
                "error": entry.error,
                "diagnostics": diagnostics,
                "warnings": entry.warnings,
                "links": [[str(a), str(b)] for a, b in entry.links],
                "includes": [[str(a), str(b)] for a, b in entry.includes],
                "system": [str(item) for item in entry.system],
                "files": [str(item) for item in entry.files],
            },
            "files": stamps,
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record))
    except OSError:
        # A cache that cannot be written is only a cache; the facts are kept.
        pass


def collect(tasks, jobs: int = 1, cache=None) -> DraftFacts:
    """Parse the tasks, reusing cached facts when every seen file is unchanged.

    Entries with the same source, directory and analysis arguments are parsed
    once; the facts are shared, but every entry keeps its own index.
    """
    tune_collector()
    facts = DraftFacts()
    prepared = []
    failures = []
    analyzer = None
    for task in tasks:
        index, source, directory, arguments = task
        if arguments is None:
            failures.append(_failed(index, source, "the compile entry has no usable command"))
            continue
        if analyzer is None:
            analyzer = _analyzer()
        try:
            argv = analysis_arguments(
                list(arguments),
                analyzer.resource_dir,
                Path(directory),
                analyzer.target,
            )
        except Exception as error:  # the same failures the parser would report
            failures.append(_failed(index, source, error))
            continue
        prepared.append((index, source, directory, argv))
    # A rebuilt tool or another Clang may collect other facts from one entry.
    tool = f"{tool_version()} {analyzer.version}" if prepared else ""
    keys = [(task, _entry_key(tool, task[1], task[2], task[3])) for task in prepared]
    entries: dict[str, EntryFacts] = {}
    pending = []
    seen = set()
    cache_hits = 0
    for task, key in keys:
        if key in seen:
            continue
        seen.add(key)
        if cache is not None:
            path = _cache_file(cache, key)
            if path.is_file() and _fresh(path):
                try:
                    entries[key] = _load(path)
                    cache_hits += 1
                    continue
                except (OSError, ValueError, KeyError):
                    pass
        pending.append((task, key))
    if jobs > 1 and len(pending) > 1:
        # Every worker collects by the same counts as the main process.
        with multiprocessing.Pool(jobs, initializer=tune_collector) as pool:
            parsed = pool.map(entry_facts, [task for task, _ in pending], chunksize=1)
    else:
        parsed = [entry_facts(task) for task, _ in pending]
    for (task, key), entry in zip(pending, parsed):
        entries[key] = entry
        if cache is not None:
            _store(_cache_file(cache, key), entry)
    facts.reused = cache_hits
    facts.failed = len(failures)
    for entry in parsed:
        if entry.ok:
            facts.parsed += 1
        else:
            facts.failed += 1
    facts.entries.extend(failures)
    for task, key in keys:
        template = entries[key]
        facts.entries.append(
            EntryFacts(
                task[0],
                template.source,
                template.ok,
                template.error,
                template.diagnostics,
                template.warnings,
                template.links,
                template.includes,
                template.system,
                template.files,
            )
        )
    for entry in facts.entries:
        facts.warnings += entry.warnings
        facts.links.update(entry.links)
        facts.includes.update(entry.includes)
        facts.system.update(entry.system)
    return facts
