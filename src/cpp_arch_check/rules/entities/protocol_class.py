"""Explicitly marked protocol classes (Large-Scale C++ Volume I, 1.7.5).

A protocol class (1) has only pure virtual functions except for a non-inline
virtual destructor defined in the component's ``.cpp`` file, (2) has no data
members, and (3) does not derive directly or indirectly from any class that is
not itself a protocol class.

Only types a component marks in ``protocols.<component>`` are judged; ordinary
abstract classes carry no such obligation.  The shape facts come from
:mod:`cpp_arch_check.evidence.entity_index` and survive the translation units, so the
destructor definition is looked up across units instead of inferred from the
header declaration.  A base or destructor the analysis could not resolve is a
coverage gap, never a violation.
"""

from collections import defaultdict

from ...evidence.entity_index import EntityIndex, Site
from ...inputs.config import Config
from ...reporting.results import Results


RULE = "protocol_class"
DATA_MEMBER = "data_member"
NON_PURE_FUNCTION = "non_pure_function"
MISSING_DESTRUCTOR = "missing_destructor"
DESTRUCTOR_NOT_VIRTUAL = "destructor_not_virtual"
DESTRUCTOR_INLINE = "destructor_inline"
DESTRUCTOR_WRONG_COMPONENT = "destructor_wrong_component"
DESTRUCTOR_UNRESOLVED = "destructor_unresolved"
BASE_NOT_PROTOCOL = "base_not_protocol"
BASE_UNRESOLVED = "base_unresolved"
PROTOCOL_UNOBSERVED = "protocol_unobserved"

MESSAGES = {
    DATA_MEMBER: "A protocol class must not have data members.",
    NON_PURE_FUNCTION: "Every member function of a protocol class except the "
    "destructor must be pure virtual.",
    MISSING_DESTRUCTOR: "A protocol class must declare a virtual destructor.",
    DESTRUCTOR_NOT_VIRTUAL: "The destructor of a protocol class must be virtual.",
    DESTRUCTOR_INLINE: "The destructor of a protocol class must be non-inline and "
    "defined in a source file of the component.",
    DESTRUCTOR_WRONG_COMPONENT: "The destructor of a protocol class must be defined "
    "in a source file of the same component.",
    DESTRUCTOR_UNRESOLVED: "No definition of the destructor was observed in a "
    "source file of the component.",
    BASE_NOT_PROTOCOL: "A protocol class may only derive from another protocol class.",
    BASE_UNRESOLVED: "The base class could not be resolved to a protocol class "
    "definition in the analyzed translation units.",
    PROTOCOL_UNOBSERVED: "The marked protocol class was not observed as a class "
    "definition in the component.",
}


def _site(site: Site) -> dict:
    """Compact serializable identity of a declaration site."""
    return {
        "location": dict(site.location),
        "component": site.component,
        "kind": site.kind,
        "name": site.name,
        "compile_entries": sorted(set(site.entries)),
    }


def _reason_location(reason: dict) -> dict:
    point = reason.get("location")
    if point is None:
        point = reason.get("base", {}).get("location") or reason.get("protocol", {})
    return dict(point)


def _gap(code: str, point: dict, message: str, entries=(), **details) -> dict:
    diagnostic = {
        "rule": RULE,
        "code": code,
        **{
            key: point[key]
            for key in ("file", "line", "column", "offset")
            if key in point
        },
        "message": message,
        "compile_entries": sorted(set(entries)),
        **details,
    }
    return diagnostic


def _compatible(site: Site, other: Site) -> bool:
    """Whether declarations observed in both sites can be linked into one program."""
    if not site.contexts or not other.contexts:
        return True
    return any(
        not declaration.conflicts(definition)
        for declaration in site.contexts
        for definition in other.contexts
    )


class _Shaper:
    """Decide whether a record definition is a protocol class.

    The result has two lists: ``invalid`` reasons that directly violate the
    definition, and ``unresolved`` reasons that prevented a decision.  A base
    that is not a protocol becomes one ``base_not_protocol`` reason carrying
    the problems found in that base; a base that cannot be resolved becomes a
    ``base_unresolved`` reason.  Shapes are memoized by entity identity.
    """

    def __init__(self, index: EntityIndex):
        self.index = index
        self.definitions: dict[str, list[Site]] = defaultdict(list)
        self.destructors: dict[str, list[Site]] = defaultdict(list)
        for site in index.sites.values():
            if site.definition and site.record is not None:
                for key in {site.usr, site.first}:
                    if key:
                        self.definitions[key].append(site)
            if site.kind == "DESTRUCTOR" and site.parent:
                self.destructors[site.parent].append(site)
        self.memo: dict[str, dict] = {}
        self.visiting: set[str] = set()

    def definition(self, *keys: str, from_site: Site | None = None) -> Site | None:
        for key in keys:
            if not key or key not in self.definitions:
                continue
            candidates = [
                site
                for site in self.definitions[key]
                if from_site is None or _compatible(from_site, site)
            ]
            if candidates:
                return min(candidates, key=lambda site: (site.order, site.kind))
        return None

    def shape(self, site: Site) -> dict:
        key = site.usr or f"{site.file}:{site.location['offset']}"
        if key in self.memo:
            return self.memo[key]
        if key in self.visiting:
            return {
                "invalid": [],
                "unresolved": [
                    {
                        "kind": BASE_UNRESOLVED,
                        "location": dict(site.location),
                        "base": {"name": site.name, "location": dict(site.location)},
                        "message": "The inheritance graph contains a cycle.",
                    }
                ],
            }
        self.visiting.add(key)
        try:
            result = self._shape(site)
        finally:
            self.visiting.discard(key)
        self.memo[key] = result
        return result

    def _shape(self, site: Site) -> dict:
        record = site.record or {}
        invalid = []
        unresolved = []
        for member in record.get("data_members", ()):
            invalid.append(
                {
                    "kind": DATA_MEMBER,
                    "location": dict(member["location"]),
                    "protocol": _site(site),
                    "member": member,
                }
            )
        destructor_seen = False
        for method in record.get("methods", ()):
            if method["kind"] == "DESTRUCTOR":
                destructor_seen = True
                continue
            if method["pure"]:
                continue
            invalid.append(
                {
                    "kind": NON_PURE_FUNCTION,
                    "location": dict(method["location"]),
                    "protocol": _site(site),
                    "function": method,
                }
            )
        if not destructor_seen:
            invalid.append(
                {
                    "kind": MISSING_DESTRUCTOR,
                    "location": dict(site.location),
                    "protocol": _site(site),
                }
            )
        else:
            self._destructor(site, record, invalid, unresolved)
        self._bases(site, record, invalid, unresolved)
        return {"invalid": invalid, "unresolved": unresolved}

    def _destructor(self, site, record, invalid, unresolved):
        methods = [
            method
            for method in record.get("methods", ())
            if method["kind"] == "DESTRUCTOR"
        ]
        sites = self.destructors.get(site.usr, ())
        definitions = []
        for declaration in sites:
            definitions.extend(self.index.definitions(declaration))
        inline = False
        defined = False
        wrong = None
        for method in methods:
            if not method["virtual"]:
                invalid.append(
                    {
                        "kind": DESTRUCTOR_NOT_VIRTUAL,
                        "location": dict(method["location"]),
                        "protocol": _site(site),
                        "declarator": method,
                    }
                )
            if method["inline"]:
                inline = True
                defined = True
        seen = set()
        for definition in definitions:
            identity = (definition.file, definition.location["offset"], definition.kind)
            if identity in seen:
                continue
            seen.add(identity)
            if not _compatible(site, definition):
                continue
            defined = True
            if definition.role == "header":
                inline = True
            elif definition.component != site.component:
                wrong = definition
        if inline:
            invalid.append(
                {
                    "kind": DESTRUCTOR_INLINE,
                    "location": dict(
                        methods[0]["location"] if methods else site.location
                    ),
                    "protocol": _site(site),
                    "declarator": methods[0] if methods else None,
                }
            )
        if wrong is not None:
            invalid.append(
                {
                    "kind": DESTRUCTOR_WRONG_COMPONENT,
                    "location": dict(wrong.location),
                    "protocol": _site(site),
                    "definition": _site(wrong),
                    "expected_component": site.component,
                }
            )
        if not defined:
            unresolved.append(
                {
                    "kind": DESTRUCTOR_UNRESOLVED,
                    "location": dict(
                        methods[0]["location"] if methods else site.location
                    ),
                    "protocol": _site(site),
                }
            )

    def _bases(self, site, record, invalid, unresolved):
        for base in record.get("bases", ()):
            target = self.definition(
                base.get("usr", ""), base.get("template_usr", ""), from_site=site
            )
            if target is None:
                unresolved.append(
                    {
                        "kind": BASE_UNRESOLVED,
                        "location": dict(base["location"]),
                        "protocol": _site(site),
                        "base": base,
                        "definition": _site(target) if target is not None else None,
                    }
                )
                continue
            shape = self.shape(target)
            if shape["invalid"]:
                invalid.append(
                    {
                        "kind": BASE_NOT_PROTOCOL,
                        "location": dict(base["location"]),
                        "protocol": _site(site),
                        "base": base,
                        "definition": _site(target),
                        "problems": shape["invalid"],
                    }
                )
            if shape["unresolved"]:
                unresolved.append(
                    {
                        "kind": BASE_UNRESOLVED,
                        "location": dict(base["location"]),
                        "protocol": _site(site),
                        "base": base,
                        "definition": _site(target),
                        "problems": shape["unresolved"],
                    }
                )


def _message(reason: dict) -> str:
    kind = reason["kind"]
    message = MESSAGES[kind]
    if kind == BASE_NOT_PROTOCOL:
        message = f"{message} Base '{reason['base']['name']}' is not one."
    elif kind == BASE_UNRESOLVED:
        message = f"{message} Base '{reason['base']['name']}' is unresolved."
    elif kind == DESTRUCTOR_WRONG_COMPONENT:
        message = (
            f"{message} It is defined in component "
            f"'{reason['definition']['component']}'."
        )
    return message


def _evidence(reason: dict) -> dict:
    evidence = {key: value for key, value in reason.items() if key != "location"}
    return evidence


def _subject(reason: dict) -> str:
    point = _reason_location(reason)
    anchor = f"{point.get('file')}:{point.get('offset')}"
    protocol = reason.get("protocol", {}).get("name", "")
    if reason["kind"] == DATA_MEMBER:
        return f"{protocol}:member:{reason['member']['name']}:{anchor}"
    if reason["kind"] == NON_PURE_FUNCTION:
        return f"{protocol}:function:{reason['function']['spelling']}:{anchor}"
    if reason["kind"] == BASE_NOT_PROTOCOL:
        return f"{protocol}:base:{reason['base']['name']}:{anchor}"
    return f"{protocol}:{reason['kind']}:{anchor}"


def _record_findings(
    results: Results, site: Site, shape: dict, gaps: list[dict]
) -> None:
    for reason in shape["invalid"]:
        entries = list(site.entries)
        if "definition" in reason:
            entries.extend(reason["definition"]["compile_entries"])
        results.finding(
            RULE,
            site.component,
            _reason_location(reason),
            _message(reason),
            _evidence(reason),
            entries,
            _subject(reason),
        )
    for reason in shape["unresolved"]:
        gaps.append(
            _gap(
                reason["kind"],
                _reason_location(reason),
                _message(reason),
                site.entries,
                component=site.component,
                subject=reason.get("base", {}).get("name", site.name),
                evidence=_evidence(reason),
            )
        )


def check(config: Config, index: EntityIndex, results: Results) -> list[dict]:
    """Judge every protocol class a selected component explicitly marked."""
    shaper = _Shaper(index)
    definitions = [
        site
        for site in index.sites.values()
        if site.definition and site.record is not None
    ]
    gaps = []
    for component, names in sorted(config.protocols.items()):
        if not config.in_scope(RULE, component):
            continue
        for name in names:
            sites = sorted(
                (
                    site
                    for site in definitions
                    if site.component == component and site.name == name
                ),
                key=lambda site: site.order,
            )
            if not sites:
                gaps.append(
                    _gap(
                        PROTOCOL_UNOBSERVED,
                        {"file": str(config.config_file)},
                        f"{MESSAGES[PROTOCOL_UNOBSERVED]} Marked type: {name}.",
                        field=f"protocols.{component}",
                        component=component,
                        subject=name,
                    )
                )
                continue
            for site in sites:
                _record_findings(results, site, shaper.shape(site), gaps)
    return gaps
