"""Section 2.6: friendship may not span component boundaries.

A ``friend`` declaration grants access to an entity.  When the granting record
and the befriended entity are proven to live in different components the
declaration is reported with both components and the ownership evidence.  A
friend granted inside one component passes, and a relationship that cannot be
proven is a coverage gap rather than a violation.  The facts come from
:mod:`cpp_arch_check.evidence.entity_index`; this module only adds the decision.
"""

from ...evidence.entity_index import EntityIndex, Friend, Site
from ...inputs.config import Config
from ...reporting.results import Results


RULE = "cross_component_friends"
AMBIGUOUS_OWNER = "ambiguous_owner"


def _site(site: Site) -> dict:
    return {
        "location": dict(site.location),
        "component": site.component,
        "definition": site.definition,
        "compile_entries": sorted(set(site.entries)),
    }


def _gap(friend: Friend, message: str, **details) -> dict:
    return {
        "rule": RULE,
        "code": AMBIGUOUS_OWNER,
        **dict(friend.location),
        "subject": friend.target_name,
        "message": message,
        "granting_component": friend.component,
        "granting_record": friend.granter_name,
        "compile_entries": sorted(set(friend.entries)),
        **details,
    }


def _receiver(friend: Friend, index: EntityIndex) -> tuple[str | None, list, str]:
    """Return the receiving component, its evidence and whether it is a definition.

    A definition settles the owner.  Without one, exactly one component whose
    header claims the entity may.  Anything else leaves the owner undecided
    (``None``) and returns the competing sites as evidence.
    """
    definitions = index.definitions_of(friend)
    if definitions:
        components = sorted({site.component for site in definitions})
        if len(components) == 1:
            return components[0], definitions, "definition"
        return None, definitions, "definition"
    owners = index.owner_components(friend)
    if len(owners) == 1:
        ((component, sites),) = owners.items()
        return component, sites, "declaration"
    return None, [site for sites in owners.values() for site in sites], "declaration"


def check(config: Config, index: EntityIndex, results: Results) -> list[dict]:
    """Report selected components granting friendship across a boundary.

    The returned items are coverage diagnostics: a befriended entity whose
    owning component is not unique or cannot be proven.  Same-component
    friendship is proven and produces neither a finding nor a gap.
    """
    selected = config.checks[RULE]
    gaps = []
    for friend in sorted(
        index.friends.values(),
        key=lambda item: (
            item.location["file"],
            item.location["offset"],
            item.target_name,
        ),
    ):
        if friend.component not in selected:
            continue
        receiver, sites, evidence = _receiver(friend, index)
        if receiver is None:
            names = sorted({site.component for site in sites})
            if len(names) > 1:
                message = (
                    f"{friend.granter_name} grants friendship to "
                    f"{friend.target_name}, whose owning component is not unique."
                )
            else:
                message = (
                    f"{friend.granter_name} grants friendship to "
                    f"{friend.target_name}, whose owning component cannot be determined."
                )
            gaps.append(
                _gap(
                    friend,
                    message,
                    candidates=names,
                    sites=[_site(site) for site in sites],
                )
            )
            continue
        if receiver == friend.component:
            continue
        results.finding(
            RULE,
            friend.component,
            dict(friend.location),
            f"Component '{friend.component}' grants friendship to "
            f"{friend.target_name} of component '{receiver}'.",
            {
                "symbol": friend.target_name,
                "entity": friend.target_usr,
                "kind": friend.target_kind,
                "granting_component": friend.component,
                "granting_record": {
                    "entity": friend.granter,
                    "name": friend.granter_name,
                },
                "receiving_component": receiver,
                "ownership": evidence,
                "receiver_sites": [_site(site) for site in sites],
            },
            [*friend.entries, *(entry for site in sites for entry in site.entries)],
            friend.target_name,
        )
    return gaps
