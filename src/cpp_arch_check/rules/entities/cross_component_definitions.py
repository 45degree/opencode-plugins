"""Component property 3 (section 1.6.3).

A declaration in a header of component C must be defined inside C.  When a
header declaration with a clear owner is defined by another managed component,
both components and both locations are reported.  A forward declaration of a
class only names a type and claims nothing, and a declaration without an
observed definition is not a violation.  The facts come from
:mod:`cpp_arch_check.evidence.entity_index`; this module only adds the decision.
"""

from ...evidence.entity_index import Context, EntityIndex, Site, context_order
from ...inputs.config import Config
from ...reporting.results import Results


RULE = "cross_component_definition"
AMBIGUOUS_OWNER = "ambiguous_owner"
EXCLUSIVE_CONFIGURATION = "exclusive_configuration"


def _associate(declaration: Site, definition: Site) -> tuple[dict, list]:
    """Relate the configurations observing `definition` to those of `declaration`.

    Returns the definition configurations that can be linked with at least one
    configuration observing the declaration, mapped to the declaration entries
    they can be linked with, and the configurations that conflict with every
    configuration observing the declaration as (context, entries, conflicts)
    triples.
    """
    linked: dict[Context, list[int]] = {}
    excluded = []
    for context in sorted(definition.contexts, key=context_order):
        definition_entries = definition.contexts[context]
        compatible = [
            declaration_entries
            for other, declaration_entries in declaration.contexts.items()
            if not context.conflicts(other)
        ]
        if compatible:
            linked[context] = sorted({entry for group in compatible for entry in group})
        else:
            excluded.append(
                (
                    context,
                    definition_entries,
                    sorted(
                        {
                            conflict
                            for other in declaration.contexts
                            for conflict in other.conflicts(context)
                        }
                    ),
                )
            )
    return linked, excluded


def _site(site: Site, entries) -> dict:
    return {
        "location": dict(site.location),
        "component": site.component,
        "compile_entries": sorted(set(entries)),
    }


def _configurations(contexts) -> list[list[str]]:
    return [context.flags() for context in sorted(contexts, key=context_order)]


def _gap(code, anchor, message, entries, **details) -> dict:
    return {
        "rule": RULE,
        "code": code,
        **dict(anchor.location),
        "subject": anchor.name,
        "message": message,
        "compile_entries": sorted(set(entries)),
        **details,
    }


def _components(components: list[str]) -> str:
    """Name one or several components: "component 'a'" or "components 'a', 'b'"."""
    names = ", ".join(f"'{component}'" for component in components)
    return f"component {names}" if len(components) == 1 else f"components {names}"


def _headers(sites: list[Site]) -> str:
    """Describe where the entity is declared: "a header of component 'a'"."""
    components = sorted({site.component for site in sites})
    if len(components) == 1:
        return f"a header of component '{components[0]}'"
    return "headers of " + _components(components)


def _decide(config: Config, group: list[Site], results: Results) -> list[dict]:
    """Judge one entity; return its coverage diagnostics."""
    selected = config.checks[RULE]
    claims: dict[str, list[Site]] = {}
    for site in group:
        if site.claims():
            claims.setdefault(site.component, []).append(site)
    if not set(claims).intersection(selected):
        return []
    definitions = [site for site in group if site.definition]
    if not definitions:
        # The rule does not require a definition; none was observed.
        return []
    claim_sites = sorted(
        (site for sites in claims.values() for site in sites),
        key=lambda site: site.order,
    )
    anchor = min(
        (site for site in claim_sites if site.component in selected),
        key=lambda site: site.order,
    )
    gaps = []
    evidence = []
    for definition in definitions:
        linked, excluded = [], None
        for claim in claim_sites:
            contexts, unreachable = _associate(claim, definition)
            if contexts:
                linked.append((claim, contexts))
            elif excluded is None:
                excluded = unreachable
        if not linked:
            conflicts = sorted(
                {conflict for _, _, items in excluded for conflict in items}
            )
            gaps.append(
                _gap(
                    EXCLUSIVE_CONFIGURATION,
                    anchor,
                    f"{anchor.name} is declared in {_headers(claim_sites)} and defined "
                    f"in component '{definition.component}' under compile configurations "
                    "that exclude each other; the definition cannot be related to the "
                    "declaration.",
                    [*anchor.entries, *definition.entries],
                    declaration={
                        **_site(anchor, anchor.entries),
                        "configurations": _configurations(anchor.contexts),
                    },
                    definition={
                        **_site(definition, definition.entries),
                        "configurations": _configurations(
                            context for context, _, _ in excluded
                        ),
                    },
                    conflicts=conflicts,
                )
            )
            continue
        reachable = set().union(*(contexts for _, contexts in linked))
        definition_entries = sorted(
            {entry for context in reachable for entry in definition.contexts[context]}
        )
        for claim, contexts in linked:
            evidence.append(
                (
                    claim,
                    definition,
                    sorted(
                        {entry for entries in contexts.values() for entry in entries}
                    ),
                    definition_entries,
                )
            )
    if len(claims) > 1:
        # Ownership only matters once a definition can be related to a claim.
        if evidence:
            defined = sorted(
                {definition for _, definition, _, _ in evidence},
                key=lambda site: site.order,
            )
            definers = sorted({site.component for site in defined})
            gaps.append(
                _gap(
                    AMBIGUOUS_OWNER,
                    anchor,
                    f"{anchor.name} is declared in {_headers(claim_sites)} and defined in "
                    + _components(definers)
                    + "; the owning component is not unique.",
                    [entry for site in group for entry in site.entries],
                    declarations=[_site(site, site.entries) for site in claim_sites],
                    definitions=[_site(site, site.entries) for site in defined],
                )
            )
        return gaps
    (owner,) = claims
    for claim, definition, declaration_entries, definition_entries in sorted(
        evidence, key=lambda item: (item[0].order, item[1].order)
    ):
        if definition.component == owner:
            continue
        results.finding(
            RULE,
            owner,
            dict(anchor.location),
            f"{anchor.name} is declared in a header of component '{owner}' but defined "
            f"in component '{definition.component}'.",
            {
                "symbol": anchor.name,
                "entity": anchor.usr,
                "kind": anchor.kind,
                "type": anchor.type,
                "canonical_type": anchor.canonical_type,
                "language": anchor.language,
                "declaration": _site(claim, declaration_entries),
                "definition": _site(definition, definition_entries),
                "declarations": [
                    _site(site, site.entries)
                    for site in group
                    if site is not claim and site is not definition
                ],
            },
            [*declaration_entries, *definition_entries],
            anchor.name,
        )
    return gaps


def check(config: Config, index: EntityIndex, results: Results) -> list[dict]:
    """Report header declarations of selected components defined by other components.

    ``index`` must hold the declarations observed in every analyzed
    translation unit.  The returned items are coverage diagnostics: an entity
    claimed by several components, or a definition observed only under compile
    configurations that exclude those of its declaration.
    """
    gaps = []
    seen: set[Site] = set()
    for site in sorted(
        index.sites.values(),
        key=lambda item: (item.name, item.usr, item.order, item.kind),
    ):
        if site in seen:
            continue
        group = index.matches(site)
        seen.update(group)
        gaps.extend(_decide(config, group, results))
    return gaps
