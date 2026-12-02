"""Section 2.6: runtime initialization of file- and namespace-scope objects.

Clang's ``-Wglobal-constructors`` diagnoses two independent lifetime facts:

* "declaration requires a global constructor" proves the initialization is
  dynamic, but Clang withholds it for classes with a non-trivial destructor;
* "declaration requires a global destructor" only proves the object is
  registered for destruction, so it says nothing about its initialization.

A destructor-only object is therefore reported only when its initializer calls
a declared, non-constexpr constructor (such a call can never be part of a
constant initializer).  ``constexpr`` and ``constinit`` objects are
constant-initialized by language rule, and defaulted, implicit, aggregate or
untokenized initializers stay undetermined: they become coverage gaps instead
of findings.

The book names file- or namespace-scope static objects.  A static data member
defined out of class is such an object; an in-class ``inline static``
declaration and anything with thread storage duration are left alone, and an
object whose declaration scope cannot be classified becomes a coverage gap
instead of a finding.

The evidence is a compiler diagnostic, so anything that silences it removes
the rule's coverage instead of its subject: a compile entry with ``-w`` and a
source pragma that ignores the warning (tracked from its file to the end of
the translation unit, or to its ``pop``) are reported as coverage gaps for
the files they can affect.
"""

from pathlib import Path

from ...inputs.config import Config
from ...reporting.coverage import RuleCoverage


RULE = "dynamic_global_initialization"
_FIELDS = ("file", "line", "column", "offset")
# Section 2.6 names static objects at file or namespace scope; a static data
# member defined out of class is written there, an in-class declaration is not.
_BOOK_SCOPES = {"file", "namespace", "static_member"}


class GlobalInitializationCheck:
    def __init__(self, config: Config, owners, coverage: RuleCoverage):
        self.config = config
        self.owners = owners
        self.coverage = coverage
        self.pragma_files = frozenset(
            path for path, owner in owners.items() if config.in_scope(RULE, owner)
        )
        self.silenced_sources = set()
        self.silenced_files = set()
        self.evidenced_files = set()
        self.suppressed = set()
        self.pragmas = {}

    def observe(self, command, facts, files, results):
        if {"-w", "--no-warnings"} & set(command.arguments):
            self.silenced_sources.add(command.source)
            self.silenced_files.update(files)
            return []
        self.evidenced_files.update(files)
        for pragma in facts.get("suppressed", ()):
            self.suppressed.update(Path(path) for path in pragma["affects"])
            note = self.pragmas.setdefault(
                (pragma["file"], pragma["line"], pragma["column"]),
                {
                    **_location(pragma),
                    "rule": RULE,
                    "code": "diagnostic_suppressed",
                    "affects": set(),
                    "compile_entries": [],
                    "message": _suppression_message(pragma),
                },
            )
            note["affects"].update(pragma["affects"])
            note["compile_entries"].extend(command.entries)
        gaps = check(self.config, self.owners, facts, command.entries, results)
        if gaps:
            self.coverage.incomplete = True
        return gaps

    def finish(self):
        if self.silenced_sources:
            self.coverage.exclusions.append(
                (
                    self.silenced_sources,
                    self.silenced_files - self.evidenced_files,
                    "warnings_suppressed",
                    "The compile entry suppresses warnings, so runtime initialization "
                    "of file- and namespace-scope objects cannot be diagnosed.",
                )
            )
        if self.suppressed:
            self.coverage.exclusions.append(
                (
                    self.suppressed.intersection(self.config.sources),
                    self.suppressed.intersection(self.config.headers),
                    "diagnostic_suppressed",
                    "A pragma in a translation unit that enters this file ignores "
                    "-Wglobal-constructors, so its runtime initialization is not "
                    "verified.",
                )
            )
        return [
            {
                **note,
                "affects": sorted(note["affects"]),
                "compile_entries": sorted(set(note["compile_entries"])),
            }
            for note in self.pragmas.values()
        ]


def _suppression_message(pragma):
    if pragma["unverifiable"]:
        return (
            "This file could not be inspected for pragmas that ignore "
            "-Wglobal-constructors, so runtime initialization after it is not "
            "verified."
        )
    if pragma["open"]:
        return (
            "This pragma ignores -Wglobal-constructors until the end of the "
            "translation unit, so runtime initialization declared after it is "
            "not diagnosed."
        )
    return (
        "This pragma ignores -Wglobal-constructors until a pop, so runtime "
        "initialization declared inside that region is not diagnosed."
    )


def _location(item):
    return {field: item[field] for field in _FIELDS}


def _gap(item, code, message, entries):
    return {
        **_location(item),
        "rule": RULE,
        "code": code,
        "object": (item["variable"] or {}).get("name"),
        "compile_entries": list(entries),
        "message": message,
    }


def check(config: Config, owners, facts, entries, results):
    """Record findings for proven runtime initialization; return coverage gaps."""
    diagnosed = {}
    for item in facts["global_objects"]:
        component = owners.get(item.get("file"))
        if component is not None and config.in_scope(RULE, component):
            diagnosed.setdefault(tuple(item[f] for f in _FIELDS), []).append(item)

    gaps = []
    for key in sorted(diagnosed):
        items = diagnosed[key]
        component = owners[items[0]["file"]]
        constructor = next(
            (item for item in items if item["requires"] == "global_constructor"), None
        )
        destructor = next(
            (item for item in items if item["requires"] == "global_destructor"), None
        )
        if constructor is None and destructor is None:
            gaps.append(
                _gap(
                    items[0],
                    "diagnostic_unrecognized",
                    "Unrecognized -Wglobal-constructors diagnostic: "
                    + items[0]["message"],
                    entries,
                )
            )
            continue
        source = constructor or destructor
        variable = source["variable"]
        if variable is None or variable.get("scope") not in _BOOK_SCOPES:
            if variable is not None and variable.get("scope") in {
                "class_member",
                "local",
            }:
                continue
            gaps.append(
                _gap(
                    source,
                    "scope_unclassified",
                    "The diagnosed object's declaration scope could not be "
                    "classified, so section 2.6 does not decide it.",
                    entries,
                )
            )
            continue
        if variable["thread_local"]:
            # Thread storage duration is not a static object.
            continue
        runtime = None
        if constructor is None:
            if variable.get("constant"):
                continue
            spec = variable.get("constructor")
            if not spec or spec["constexpr"] is not False:
                gaps.append(
                    _gap(
                        source,
                        "initialization_undetermined",
                        "The object needs a global destructor, but its "
                        "initialization could not be classified as constant or "
                        "runtime.",
                        entries,
                    )
                )
                continue
            runtime = spec["name"]
        name = variable.get("name")
        results.finding(
            RULE,
            component,
            _location(source),
            f"{name or 'The object'} requires runtime initialization.",
            {
                "object": name,
                "scope": variable.get("scope"),
                "thread_local": variable.get("thread_local"),
                "global_constructor": constructor["message"] if constructor else None,
                "global_destructor": destructor["message"] if destructor else None,
                "runtime_constructor": runtime,
            },
            entries,
            name or "",
        )
    return gaps
