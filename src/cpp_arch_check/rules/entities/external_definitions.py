"""Component property 2 (section 1.6.2).

Every external-linkage definition written in a source file of a component must
be preceded, in the same translation unit, by a matching declaration in one of
the headers owned by that component.  The decision relies on the entity facts
from :mod:`cpp_arch_check.evidence.entities`; this module only adds ownership and the
exemptions the component convention configures.
"""

from fnmatch import fnmatchcase

from ...evidence.entities import FUNCTION_KINDS, RECORD_KINDS, Declaration, EntityFacts
from ...inputs.conventions import Conventions, component_base, extra_underscore_private


RULE = "external_definition_declared"
_ENTRY = "main"


def _convention_matches(patterns: tuple[str, ...], declaration: Declaration) -> bool:
    return any(
        fnmatchcase(name, pattern)
        for pattern in patterns
        for name in (declaration.spelling, declaration.name)
    )


def _private(
    declaration: Declaration,
    facts: EntityFacts,
    patterns: tuple[str, ...],
    extra_underscore: bool = False,
    base: str = "",
) -> bool:
    """Tell whether a naming convention renders the entity private to its component.

    The convention applies to the entity itself or to any record that contains
    it, either as a member or lexically inside its body.
    """
    if _convention_matches(patterns, declaration):
        return True
    if extra_underscore and any(
        extra_underscore_private(name, base)
        for name in (declaration.spelling, declaration.name)
        if name
    ):
        return True
    pending = [key for key in (declaration.parent, declaration.enclosing) if key]
    seen = set()
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        record = facts.record(key)
        if record is None:
            continue
        if _convention_matches(patterns, record):
            return True
        if extra_underscore and any(
            extra_underscore_private(name, base)
            for name in (record.spelling, record.name)
            if name
        ):
            return True
        pending.extend(item for item in (record.parent, record.enclosing) if item)
    return False


class _Checker:
    """Decide the definitions written in the sources of one component."""

    def __init__(self, config, facts: EntityFacts, component, entries, results):
        self.config = config
        self.facts = facts
        self.component = component
        self.owned = sorted(
            str(path)
            for path, owner in config.headers.items()
            if owner == component
        )
        self.owned_paths = frozenset(self.owned)
        self.header_owners = {str(path): owner for path, owner in config.headers.items()}
        self.source_owners = {str(path): owner for path, owner in config.sources.items()}
        self.patterns = config.private_patterns.get(component, ())
        convention = Conventions(config).of(component)
        self.private_extra = convention.private_extra_underscore
        self.base = component_base(config, component)
        self.entries = entries
        self.results = results
        self.gaps: list[dict] = []
        self.fates: dict[str, str] = {}

    def _record_fate(self, identity: str) -> str | None:
        """Classify a record defined in a source of the component.

        The result is ``reported`` or ``exempt``; members written outside the
        class follow the fate of their class, so an undeclared class yields a
        single finding.  ``None`` means the component defines no such record.
        """
        if identity in self.fates:
            return self.fates[identity]
        definitions = [
            item
            for item in self.facts.related_key(identity)
            if item.definition
            and item.kind in RECORD_KINDS
            and self.source_owners.get(item.point["file"]) == self.component
        ]
        if not definitions:
            return None
        record = definitions[0]
        if record.in_class_body:
            fate = self._record_fate(record.enclosing)
        elif (
            _private(
                record,
                self.facts,
                self.patterns,
                self.private_extra,
                self.base,
            )
            or self._instantiated(record)
        ):
            fate = "exempt"
        else:
            fate = "reported"
        self.fates[identity] = fate
        return fate

    def _instantiated(self, declaration: Declaration) -> bool:
        """Tell whether a specialization is an explicit instantiation directive.

        An explicit instantiation defines no new logical construct, so the
        template declaration in the header covers it.  When the tokens needed
        to tell the two apart are unavailable the entity is recorded as a gap.
        """
        if declaration.instantiation is None:
            self.gaps.append(
                {
                    **declaration.point,
                    "subject": declaration.name,
                    "message": (
                        "The specialization cannot be told apart from an "
                        "explicit instantiation."
                    ),
                }
            )
            return True
        return declaration.instantiation

    def _declared(self, definition: Declaration) -> bool:
        return any(
            item.role == "header"
            and item.point["file"] in self.owned_paths
            and item.precedes(definition)
            for item in self.facts.related(definition)
        )

    def run(self) -> list[dict]:
        definitions = [
            item
            for item in self.facts.declarations
            if item.definition
            and self.source_owners.get(item.point["file"]) == self.component
        ]
        for definition in definitions:
            if definition.in_class_body:
                # Written inside a record; the enclosing record decides.
                continue
            if (
                definition.kind in FUNCTION_KINDS
                and not definition.parent
                and definition.spelling == _ENTRY
            ):
                continue
            if definition.parent and self._record_fate(definition.parent) is not None:
                continue
            if _private(
                definition,
                self.facts,
                self.patterns,
                self.private_extra,
                self.base,
            ):
                continue
            if definition.specializes and self._instantiated(definition):
                continue
            if not self._declared(definition):
                self._report(definition)
        return self.gaps

    def _report(self, definition: Declaration) -> None:
        others = []
        for item in self.facts.related(definition):
            if item is definition:
                continue
            others.append(
                {
                    "location": dict(item.point),
                    "role": item.role,
                    "component": self.header_owners.get(item.point["file"])
                    or self.source_owners.get(item.point["file"]),
                    "before_definition": item.precedes(definition),
                }
            )
        others.sort(
            key=lambda item: (item["location"]["file"], item["location"]["offset"])
        )
        self.results.finding(
            RULE,
            self.component,
            definition.point,
            f"{definition.name} is defined here without a preceding declaration "
            f"in a header of component '{self.component}'.",
            {
                "symbol": definition.name,
                "entity": definition.usr,
                "kind": definition.kind,
                "linkage": "EXTERNAL",
                "linkage_spec": definition.linkage_spec,
                "type": definition.type,
                "result_type": definition.result_type,
                "declarations": others,
                "headers_examined": self.facts.header_states(definition, self.owned),
            },
            self.entries,
            definition.name,
        )


def check(config, facts, entries, results) -> list[dict]:
    """Report undeclared external definitions observed in one translation unit.

    ``facts`` must carry the entity facts gathered with the registered headers
    and the sources of the selected components tracked.  Every definition is
    judged for the component owning the file it is written in, so a unit that
    includes sources of several components decides each one separately.  The
    returned items are coverage gaps that could not be decided.
    """
    entity_facts = facts.get("entities")
    if entity_facts is None:
        return []
    owners = {str(path): owner for path, owner in config.sources.items()}
    selected = config.checks.get(RULE, frozenset())
    components = sorted(
        {
            owners[item.point["file"]]
            for item in entity_facts.declarations
            if item.definition
            and owners.get(item.point["file"]) in selected
        }
    )
    gaps = []
    for component in components:
        gaps.extend(_Checker(config, entity_facts, component, entries, results).run())
    return gaps
