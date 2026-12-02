"""Advisory hints for signals that need a human decision.

Hints are selected apart from deterministic checks.  They may point at code
that is suspicious for the reasons in sections 2.6, 3.3.1, 3.9.2 and 2.14.6,
but they neither change the exit status nor count as coverage gaps of a rule.
Every hint item carries its source location, the observed evidence and the
limits of the inference.
"""

from collections import defaultdict
from fnmatch import fnmatchcase
from pathlib import Path

from ..evidence.entities import RECORD_KINDS
from ..inputs.config import HINT_SECTIONS
from ..reporting.results import location


HINT_BASIS = {
    "unnecessary_includes": "observed direct includes and resolved uses in the same file",
    "header_coupling": "observed direct includes written in registered headers",
    "multiple_public_classes": "entity declarations observed in registered headers",
    "interface_differences": "the same declaration observed under conflicting compile contexts",
    "test_resources": "path-like string literals written in declared test drivers",
    "reachability": "components reachable through observed direct includes",
}

HINT_LIMITS = {
    "unnecessary_includes": [
        "A use counts only when Clang resolved a reference in the same file to "
        "the included header's declarations.",
        "Macros, attributes, conditional compilation and unparsed references may "
        "still make the include necessary even when no use was observed.",
        "Only direct includes of registered headers are judged; system and "
        "unregistered headers are outside this hint.",
    ],
    "header_coupling": [
        "The observation proves that a public header includes another "
        "component's header; it does not prove that the included entity is "
        "part of the public interface.",
        "A forward declaration, a pimpl or moving the include to a source file "
        "may remove the coupling without changing behavior.",
        "Only includes observed while parsing a registered compilation entry "
        "are considered.",
    ],
    "multiple_public_classes": [
        "A class defined at namespace scope in a registered header is treated "
        "as public; nested classes and names matching the component's "
        "private_patterns are ignored.",
        "Section 3.3.1 permits colocation for friendship, a cyclic dependency, "
        "a single solution or a flea-on-an-elephant relationship; the hint "
        "only asks for that review.",
        "Only declarations observed in parsed translation units are counted.",
    ],
    "interface_differences": [
        "Only declarations observed in conflicting -D/-U or target "
        "configurations are compared.",
        "A difference may be a permitted platform trait (section 3.9.2); the "
        "hint asks whether the configuration depends on an individual client "
        "or logical domain.",
        "Template instantiation and class-layout differences that do not change "
        "the declaration's type are not compared.",
    ],
    "test_resources": [
        "Only string literals written in declared test drivers are inspected; "
        "the hint does not execute the driver or open the resource.",
        "A path-like literal may be a diagnostic message, a format string or a "
        "portable test-double name rather than an external resource.",
        "The component under test and its test double were not analyzed for "
        "runtime behavior; this hint never asserts that a resource is used.",
    ],
    "reachability": [
        "The count uses only direct include edges observed in parsed "
        "translation units, so an unobserved include can lower it.",
        "This is an include-graph metric, not the book's CCD/NCCD; it does not "
        "measure link-time cost or object-file sizes.",
    ],
}

_RESOURCE_CALLS = frozenset(
    {
        "getenv",
        "secure_getenv",
        "fopen",
        "freopen",
        "open",
        "opendir",
        "readdir",
        "ifstream",
        "ofstream",
        "fstream",
        "sqlite3_open",
        "sqlite3_open_v2",
        "CreateFileA",
        "CreateFileW",
        "RegOpenKeyExA",
        "RegOpenKeyExW",
    }
)
_PATH_EXTENSIONS = (
    ".bin",
    ".cfg",
    ".conf",
    ".csv",
    ".dat",
    ".db",
    ".ini",
    ".json",
    ".log",
    ".png",
    ".sqlite",
    ".tmp",
    ".toml",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
)
_REMOTE_PREFIXES = ("http://", "https://", "ftp://", "s3://", "gs://")


class HintFacts:
    """Plain facts accumulated from every successfully parsed translation unit."""

    def __init__(self, config):
        self.config = config
        self.owners = {
            str(path): component
            for path, component in (config.headers | config.sources).items()
        }
        self.includes: dict[tuple, dict] = {}
        self.uses: dict[tuple[str, str], dict] = {}
        self.literals: dict[tuple, dict] = {}
        self.reference_files = {
            path
            for path, component in self.owners.items()
            if component in config.hints.get("unnecessary_includes", ())
        }
        self.literal_files = {
            str(source)
            for driver in config.test_drivers.values()
            if driver.component in config.hints.get("test_resources", ())
            for source in driver.sources
        }
        self.needs_headers = "unnecessary_includes" in config.hints
        self.needs_edges = bool(
            {"header_coupling", "reachability"} & config.hints.keys()
        )
        self.entity_components = config.hints.get(
            "multiple_public_classes", frozenset()
        ) | (config.hints.get("interface_differences", frozenset()))

    def observe(self, facts, entries):
        """Retain includes, resolved uses and driver literals from one unit."""
        for include in facts.get("includes", ()):
            file = include["file"]
            if file not in self.owners:
                continue
            key = (file, include["offset"], include["target"])
            record = self.includes.setdefault(
                key,
                {
                    "file": file,
                    "target": include["target"],
                    "location": location(include),
                    "compile_entries": [],
                },
            )
            record["compile_entries"].extend(entries)
        for use in facts.get("references", ()):
            file = use["file"]
            if file not in self.owners:
                continue
            for provider in use.get("providers", ()):
                target = provider["file"]
                if target not in self.owners:
                    continue
                record = self.uses.setdefault((file, target), {"uses": []})
                record["uses"].append(
                    {
                        "location": location(use),
                        "symbol": use.get("symbol", ""),
                        "compile_entries": list(entries),
                    }
                )
        for literal in facts.get("literals", ()):
            key = (literal["file"], literal["offset"], literal["value"])
            record = self.literals.setdefault(
                key,
                {
                    **literal,
                    "compile_entries": [],
                },
            )
            record["compile_entries"].extend(entries)


def _point(record) -> dict:
    return {
        key: record[key]
        for key in ("file", "line", "column", "offset")
        if key in record
    }


def _item(hint, component, point, message, evidence, entries, subject, limits=None):
    return {
        "hint": hint,
        "sections": HINT_SECTIONS[hint],
        "component": component,
        "location": _point(point),
        "message": message,
        "evidence": evidence,
        "limits": list(limits or HINT_LIMITS[hint]),
        "subject": subject,
        "compile_entries": sorted(set(entries)),
    }


def _unnecessary_includes(config, facts, selected):
    items = []
    headers = {str(path): owner for path, owner in config.headers.items()}
    # A source's paired header is its own include even when the own-header
    # check is not enabled; an unused paired include is not an advisory signal.
    own = {str(source): str(header) for source, header in config.header_pairs.items()}
    for (file, _, target), record in sorted(facts.includes.items()):
        source_component = facts.owners.get(file)
        if source_component not in selected:
            continue
        if target not in headers:
            continue
        if own.get(file) == target:
            continue
        if (file, target) in facts.uses:
            continue
        items.append(
            _item(
                "unnecessary_includes",
                source_component,
                record["location"],
                f"The direct include of {target} has no observed use of "
                "declarations from that header.",
                {
                    "source": {"file": file, "component": source_component},
                    "target": {"file": target, "component": headers[target]},
                    "observed_uses": 0,
                },
                record["compile_entries"],
                target,
            )
        )
    return items


def _header_coupling(config, facts, selected):
    items = []
    headers = {str(path): owner for path, owner in config.headers.items()}
    for (file, _, target), record in sorted(facts.includes.items()):
        source_component = headers.get(file)
        target_component = headers.get(target)
        if source_component not in selected or target_component is None:
            continue
        if source_component == target_component:
            continue
        items.append(
            _item(
                "header_coupling",
                source_component,
                record["location"],
                f"Header {file} of component {source_component} includes header "
                f"{target} of component {target_component}.",
                {
                    "source": {"file": file, "component": source_component},
                    "target": {"file": target, "component": target_component},
                },
                record["compile_entries"],
                target,
            )
        )
    return items


def _private(config, component, site):
    patterns = config.private_patterns.get(component, ())
    names = (site.name, site.name.split("::")[-1])
    return any(fnmatchcase(name, pattern) for pattern in patterns for name in names)


def _multiple_public_classes(config, index, selected):
    groups = defaultdict(list)
    for site in index.sites.values():
        if site.role != "header" or site.component not in selected:
            continue
        if not site.definition or site.kind not in RECORD_KINDS:
            continue
        if site.parent or site.enclosing:
            continue
        if _private(config, site.component, site):
            continue
        groups[site.component].append(site)
    items = []
    for component, sites in sorted(groups.items()):
        if len(sites) < 2:
            continue
        sites = sorted(sites, key=lambda site: site.order)
        items.append(
            _item(
                "multiple_public_classes",
                component,
                sites[0].location,
                f"Component {component} defines {len(sites)} public classes in "
                "its headers; consider whether they belong in separate "
                "components.",
                {
                    "classes": [
                        {
                            "name": site.name,
                            "kind": site.kind,
                            "location": dict(site.location),
                            "compile_entries": sorted(set(site.entries)),
                        }
                        for site in sites
                    ]
                },
                [entry for site in sites for entry in site.entries],
                component,
            )
        )
    return items


def _conflicts(first, second):
    if set(first.entries) & set(second.entries):
        return []
    conflicts = set()
    for left in first.contexts:
        for right in second.contexts:
            conflicts.update(left.conflicts(right))
    return sorted(conflicts)


def _contexts(site):
    return [
        {
            "flags": context.flags(),
            "language": context.language,
            "compile_entries": sorted(set(entries)),
        }
        for context, entries in sorted(
            site.contexts.items(), key=lambda item: item[0].flags()
        )
    ]


def _interface_differences(config, index, selected):
    groups = defaultdict(list)
    for site in index.sites.values():
        if site.role != "header" or site.component not in selected:
            continue
        groups[(site.file, site.name, site.kind)].append(site)
    items = []
    for (file, name, kind), sites in sorted(groups.items()):
        sites = sorted(sites, key=lambda site: site.order)
        involved = {}
        conflicts = set()
        for position, first in enumerate(sites):
            for second in sites[position + 1 :]:
                if (first.canonical_type, first.definition) == (
                    second.canonical_type,
                    second.definition,
                ):
                    continue
                found = _conflicts(first, second)
                if not found:
                    continue
                involved[first.order] = first
                involved[second.order] = second
                conflicts.update(found)
        if not involved:
            continue
        variants = sorted(involved.values(), key=lambda site: site.order)
        items.append(
            _item(
                "interface_differences",
                config.headers[Path(file)],
                variants[0].location,
                f"The declaration of {name} in {file} differs between "
                "conflicting compile configurations.",
                {
                    "file": file,
                    "name": name,
                    "kind": kind,
                    "conflicts": sorted(conflicts),
                    "variants": [
                        {
                            "location": dict(site.location),
                            "definition": site.definition,
                            "type": site.type,
                            "canonical_type": site.canonical_type,
                            "contexts": _contexts(site),
                        }
                        for site in variants
                    ],
                },
                [entry for site in variants for entry in site.entries],
                name,
            )
        )
    return items


def _literal_value(literal):
    value = literal["value"]
    if '"' in value:
        start = value.index('"')
        end = value.rfind('"')
        if end > start:
            value = value[start + 1 : end]
    return value


def _resource_kind(literal):
    value = _literal_value(literal)
    if not value:
        return None
    names = {literal.get("parent_name", "")}
    names.update(ancestor.get("name", "") for ancestor in literal.get("ancestors", ()))
    if names & _RESOURCE_CALLS:
        return "runtime_call"
    lowered = value.lower()
    if lowered.startswith(_REMOTE_PREFIXES):
        return "remote_resource"
    if "/" in value or "\\" in value:
        return "path"
    if lowered.endswith(_PATH_EXTENSIONS):
        return "path"
    return None


def _test_resources(config, facts, selected):
    items = []
    for literal in sorted(
        facts.literals.values(), key=lambda item: (item["file"], item["offset"])
    ):
        driver_name = config.test_driver_sources.get(Path(literal["file"]))
        if driver_name is None:
            continue
        driver = config.test_drivers[driver_name]
        if driver.component not in selected:
            continue
        kind = _resource_kind(literal)
        if kind is None:
            continue
        items.append(
            _item(
                "test_resources",
                driver.component,
                literal,
                f"Test driver {driver.name} contains the string "
                f"{_literal_value(literal)!r}, which may denote an external "
                "resource.",
                {
                    "driver": driver.name,
                    "value": _literal_value(literal),
                    "kind": kind,
                    "parent_kind": literal.get("parent_kind", ""),
                    "parent_name": literal.get("parent_name", ""),
                    "ancestors": literal.get("ancestors", []),
                },
                literal["compile_entries"],
                driver.name,
            )
        )
    return items


def _reachable(edges, start):
    pending = list(edges.get(start, ()))
    seen = set()
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        pending.extend(edges.get(current, ()))
    return seen


def _reachability(config, results, selected):
    edges = defaultdict(set)
    for source, target in results.edges:
        edges[source].add(target)
    components = {}
    for component in sorted(selected):
        reachable = _reachable(edges, component)
        components[component] = {
            "direct": sorted(edges.get(component, ())),
            "transitive": sorted(reachable),
            "direct_count": len(edges.get(component, ())),
            "transitive_count": len(reachable),
        }
    return {
        "metric": "reachable_components_in_observed_include_graph",
        "basis": "observed_direct_includes",
        "ccd": False,
        "limits": list(HINT_LIMITS["reachability"]),
        "components": components,
    }


def _coverage(config, hint, selected, compiled, observed):
    if hint == "test_resources":
        sources = {
            source
            for driver in config.test_drivers.values()
            if driver.component in selected
            for source in driver.sources
        }
        headers = set()
    elif hint in {
        "header_coupling",
        "multiple_public_classes",
        "interface_differences",
    }:
        sources = set()
        headers = {
            path for path, component in config.headers.items() if component in selected
        }
    else:
        sources = {
            path for path, component in config.sources.items() if component in selected
        }
        headers = {
            path for path, component in config.headers.items() if component in selected
        }
    expected = sources | headers
    covered = (sources & compiled) | (headers & observed)
    return len(expected), len(covered)


def report(config, results, index, facts, compiled, observed):
    """Build the advisory section without touching findings or coverage."""
    checks = {}
    items = []
    for hint, selected in sorted(config.hints.items()):
        expected, covered = _coverage(config, hint, selected, compiled, observed)
        checks[hint] = {
            "sections": HINT_SECTIONS[hint],
            "components": sorted(selected),
            "expected_files": expected,
            "covered_files": covered,
            "complete": expected == covered,
            "basis": HINT_BASIS[hint],
            "limits": list(HINT_LIMITS[hint]),
        }
        if hint == "unnecessary_includes":
            items.extend(_unnecessary_includes(config, facts, selected))
        elif hint == "header_coupling":
            items.extend(_header_coupling(config, facts, selected))
        elif hint == "multiple_public_classes":
            items.extend(_multiple_public_classes(config, index, selected))
        elif hint == "interface_differences":
            items.extend(_interface_differences(config, index, selected))
        elif hint == "test_resources":
            items.extend(_test_resources(config, facts, selected))
    # Stable order, and one item per hint and source site.
    unique = {}
    for item in items:
        point = item["location"]
        key = (
            item["hint"],
            point.get("file", ""),
            point.get("line", 0),
            point.get("column", 0),
            item.get("subject", ""),
        )
        unique.setdefault(key, item)
    items = [unique[key] for key in sorted(unique)]
    result = {"checks": checks, "items": items}
    if "reachability" in config.hints:
        result["metrics"] = {
            "include_reachability": _reachability(
                config, results, config.hints["reachability"]
            )
        }
    return result
