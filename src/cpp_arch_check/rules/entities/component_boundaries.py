"""Component-private entities and subordinate components (sections 2.6, 2.7).

A name declared in a component header that matches the component's
``private_patterns`` convention is local to that component.  A use is judged
by the declaration it names, so a public alias (``List::iterator``) is not a
use of the private entity it aliases.  Every use outside the owning component
is reported with the use site, the providing declarations and the entity
identity.

A component declared subordinate to another may only be included by that
component and its own ancestors, which is the tree of section 2.7.5.  The
relation is explicit in the configuration; nothing is inferred from a name.
The original include directive is reported for every unauthorized caller.
"""

from fnmatch import fnmatchcase
from pathlib import Path

from ...evidence.entity_index import EntityIndex, Site
from ...inputs.config import Config
from ...inputs.conventions import (
    Conventions,
    component_base,
    extra_underscore_private,
)
from ...reporting.results import Results, location


RULE = "component_boundaries"
PRIVATE_ENTITY = "private_entity"
SUBORDINATE_INCLUDE = "subordinate_include"
AMBIGUOUS_OWNER = "ambiguous_owner"
UNVERIFIED_OWNER = "unverified_owner"
UNVERIFIED_TARGET = "unverified_target"


def _names(declaration: dict):
    """The written names a private convention can match, as in property 2."""
    yield declaration.get("spelling", "")
    yield declaration.get("name", "")
    for scope in declaration.get("scopes", ()):
        yield scope.get("spelling", "")
        yield scope.get("name", "")


def _match(
    patterns: tuple[str, ...],
    declaration: dict,
    extra_underscore: bool = False,
    base: str = "",
) -> str | None:
    """Return the pattern that makes the declaration private, if one does."""
    for pattern in patterns:
        for name in _names(declaration):
            if name and fnmatchcase(name, pattern):
                return pattern
    if extra_underscore:
        for name in (declaration.get("spelling", ""), declaration.get("name", "")):
            if name and extra_underscore_private(name, base):
                return "<extra underscore>"
    return None


def _declaration_evidence(declaration: dict) -> dict:
    return {
        "location": dict(declaration.get("location", {})),
        "role": "reference",
        "kind": declaration.get("kind", ""),
        "usr": declaration.get("usr", ""),
        "name": declaration.get("name", ""),
        "type": declaration.get("type", ""),
        "canonical_type": declaration.get("canonical_type", ""),
    }


def _site_evidence(sites: list[Site]) -> list[dict]:
    return [
        site.evidence()
        for site in sorted(sites, key=lambda item: (item.order, item.kind))
    ]


def _candidates(
    index: EntityIndex, owners: dict[str, str], declaration: dict
) -> tuple[dict[str, list[Site]], bool]:
    """Return the components that may own the named entity, and whether that is proven."""
    site = index.site(declaration.get("location", {}), declaration.get("kind"))
    if site is None:
        # Fields, enumerators, aliases and the like are not entities of their
        # own in the index; the record that contains them is.
        for scope in declaration.get("scopes", ()):
            for candidate in index.identity_sites(scope.get("usr", "")):
                if candidate.in_tag:
                    site = candidate
                    break
            if site is not None:
                break
    if site is not None:
        claims = index.claimants(site)
        if claims:
            return dict(claims), True
        # A header definition is written in the component that owns the file.
        # A mere forward declaration proves no owner.
        return {site.component: [site]}, site.definition and site.role == "header"
    provider = owners.get(declaration.get("location", {}).get("file"))
    if provider is not None:
        return {provider: []}, True
    return {}, False


class PrivateConventions:
    """Tell from the configuration alone whether a reference may name a private entity.

    The judgement needs the entity index, which is complete only after the
    last unit was observed.  Two of its conditions need the configuration
    alone, so references that fail them are never kept: a use is judged only
    when it is written in a managed file and the written name of what it
    names matches the private convention of a selected component.
    """

    def __init__(self, config: Config, owners: dict[str, str]):
        conventions = Conventions(config)
        selected = sorted(config.checks[RULE])
        self.owners = owners
        self.patterns = [
            config.private_patterns.get(component, ()) for component in selected
        ]
        self.bases = [
            component_base(config, component)
            for component in selected
            if conventions.of(component).private_extra_underscore
        ]
        # With no convention nothing is private, and no reference is kept.
        self.vacuous = not any(self.patterns) and not self.bases
        self._matched: dict[tuple, bool] = {}

    def protects(self, use: dict) -> bool:
        """Whether `use` can be a use of a private entity of a selected component."""
        declaration = use.get("declaration")
        if (
            not declaration
            or use.get("macro")
            or use.get("friend_declaration")
            or not use.get("entity")
            or use["file"] not in self.owners
        ):
            return False
        names = tuple(name for name in _names(declaration) if name)
        matched = self._matched.get(names)
        if matched is None:
            matched = any(
                fnmatchcase(name, pattern)
                for patterns in self.patterns
                for pattern in patterns
                for name in names
            ) or any(
                extra_underscore_private(name, base)
                for base in self.bases
                for name in (declaration.get("spelling", ""), declaration.get("name", ""))
                if name
            )
            self._matched[names] = matched
        return matched


def _gap(
    code: str,
    point: dict,
    subject: str,
    message: str,
    entries: list[int],
    **details,
) -> dict:
    return {
        "rule": RULE,
        "code": code,
        **location(point),
        "subject": subject,
        "message": message,
        "compile_entries": sorted(set(entries)),
        **details,
    }


def _private_names(components: list[str]) -> str:
    names = ", ".join(f"'{component}'" for component in components)
    return f"component {names}" if len(components) == 1 else f"components {names}"


def check_private_access(
    config: Config,
    index: EntityIndex,
    uses: list[tuple[dict, list[int]]],
    results: Results,
) -> list[dict]:
    """Report direct uses of component-private entities from other components.

    ``uses`` holds the reference facts gathered from every analyzed translation
    unit; the entity index then relates the named declaration to its providers.
    The selected components are the ones whose private entities are protected;
    every managed file is still searched for their use.  Ambiguous or unproven
    ownership is a coverage gap, not a violation.
    """
    selected = config.checks[RULE]
    conventions = Conventions(config)
    gaps: dict[tuple, dict] = {}
    for use, entries in uses:
        declaration = use.get("declaration")
        if (
            not declaration
            or use.get("macro")
            or use.get("friend_declaration")
            or not use.get("entity")
        ):
            continue
        user = index.owners.get(use["file"])
        if user is None:
            continue
        candidates, proven = _candidates(index, index.owners, declaration)
        matches = {}
        for component in candidates:
            convention = conventions.of(component)
            pattern = _match(
                config.private_patterns.get(component, ()),
                declaration,
                extra_underscore=convention.private_extra_underscore,
                base=component_base(config, component),
            )
            if pattern is not None:
                matches[component] = pattern
        if not matches:
            # No component treats this name as private, so nothing is at stake.
            continue
        if not set(matches) & selected:
            # The rule is limited to the components it protects.
            continue
        if len(candidates) > 1:
            key = (
                AMBIGUOUS_OWNER,
                str(use["file"]),
                use["offset"],
                declaration.get("usr", ""),
            )
            gap = gaps.get(key)
            if gap is None:
                gap = _gap(
                    AMBIGUOUS_OWNER,
                    use,
                    declaration.get("name", use.get("symbol", "")),
                    f"{declaration.get('name', use.get('symbol', ''))} is declared "
                    f"by {_private_names(sorted(candidates))}; the providing "
                    "component is not unique.",
                    entries,
                    declarations=_site_evidence(
                        [site for sites in candidates.values() for site in sites]
                    )
                    or [_declaration_evidence(declaration)],
                )
                gaps[key] = gap
            else:
                gap["compile_entries"] = sorted(
                    set(gap["compile_entries"]) | set(entries)
                )
            continue
        (owner, pattern) = next(iter(matches.items()))
        if not proven:
            key = (
                UNVERIFIED_OWNER,
                str(use["file"]),
                use["offset"],
                declaration.get("usr", ""),
            )
            gap = gaps.get(key)
            if gap is None:
                gap = _gap(
                    UNVERIFIED_OWNER,
                    use,
                    declaration.get("name", use.get("symbol", "")),
                    f"{declaration.get('name', use.get('symbol', ''))} matches "
                    f"component '{owner}' private naming convention, but no "
                    "declaration establishes that component as its provider.",
                    entries,
                    declarations=[_declaration_evidence(declaration)],
                )
                gaps[key] = gap
            else:
                gap["compile_entries"] = sorted(
                    set(gap["compile_entries"]) | set(entries)
                )
            continue
        if owner == user:
            continue
        provider = [
            *candidates[owner],
            *(
                site
                for sites in candidates.values()
                for site in sites
                if site.component != owner
            ),
        ]
        results.finding(
            RULE,
            user,
            dict(location(use)),
            f"{declaration.get('name', use.get('symbol', ''))} is private to "
            f"component '{owner}' but used directly in component '{user}'.",
            {
                "kind": PRIVATE_ENTITY,
                "symbol": declaration.get("name", use.get("symbol", "")),
                "entity": declaration.get("usr", use.get("entity", "")),
                "declaration_kind": declaration.get("kind", ""),
                "type": declaration.get("type", ""),
                "canonical_type": declaration.get("canonical_type", ""),
                "use": {"component": user, **location(use)},
                "provider": {
                    "component": owner,
                    "matched_pattern": pattern,
                    "patterns": list(config.private_patterns.get(owner, ())),
                    "declaration": _declaration_evidence(declaration),
                    "declarations": _site_evidence(provider),
                },
            },
            entries,
            declaration.get("usr", "") or declaration.get("name", ""),
        )
    return sorted(
        gaps.values(),
        key=lambda gap: (gap["file"], gap["line"], gap["code"], gap["subject"]),
    )


class IncludeScan:
    """Judge direct includes of configured subordinate components.

    The scan runs on every analyzed translation unit; the result keeps the
    original include directive and its compile entries.  The selected
    components are the subordinate components being protected, together with
    their ancestors; every caller is still examined.  A project header named
    like a subordinate but registered to no component leaves the target
    unverified, which is a coverage gap.
    """

    def __init__(self, config: Config, owners: dict[str, str]):
        self.config = config
        self.owners = owners
        self.selected = config.checks[RULE]
        self.gaps: dict[tuple, dict] = {}

    def _ancestors(self, component: str) -> list[str]:
        ancestors = []
        parent = self.config.subordinates.get(component)
        while parent is not None:
            ancestors.append(parent)
            parent = self.config.subordinates.get(parent)
        return ancestors

    def _protected(self, component: str) -> bool:
        return component in self.selected or bool(
            set(self._ancestors(component)) & self.selected
        )

    def _lookalike(self, target: str) -> str | None:
        path = Path(target)
        if not path.is_relative_to(self.config.root) or self.config.excluded(path):
            return None
        for name in self.config.subordinates:
            if not self._protected(name):
                continue
            if path.stem == name or path.stem.startswith(name + "_"):
                return name
        return None

    def _gap(self, include: dict, entries: list[int], target: str, name: str) -> None:
        key = (UNVERIFIED_TARGET, include["file"], include["line"], target)
        gap = self.gaps.get(key)
        if gap is not None:
            gap["compile_entries"] = sorted(set(gap["compile_entries"]) | set(entries))
            return
        self.gaps[key] = {
            "rule": RULE,
            "code": UNVERIFIED_TARGET,
            **location(include),
            "target": target,
            "message": (
                f"The include target {Path(target).name} is not registered to a "
                f"component; whether it belongs to subordinate component '{name}' "
                "cannot be verified."
            ),
            "compile_entries": sorted(set(entries)),
        }

    def run(self, facts: dict, entries: list[int], results: Results) -> None:
        for include in facts["includes"]:
            source = self.owners.get(include["file"])
            if source is None:
                continue
            target = self.owners.get(include["target"])
            if target is None:
                if name := self._lookalike(include["target"]):
                    self._gap(include, entries, include["target"], name)
                continue
            if source == target or target not in self.config.subordinates:
                continue
            if not self._protected(target):
                continue
            allowed = sorted(self._ancestors(target))
            if source in allowed:
                continue
            parent = self.config.subordinates[target]
            names = ", ".join(f"'{name}'" for name in allowed)
            results.finding(
                RULE,
                source,
                dict(location(include)),
                f"Component '{source}' includes subordinate component "
                f"'{target}', which may only be included by {names}.",
                {
                    "kind": SUBORDINATE_INCLUDE,
                    "include": {
                        **location(include),
                        "spelling": include.get("spelling"),
                        "angled": include.get("angled"),
                        "directive": include.get("directive"),
                        "target": include["target"],
                    },
                    "source": {"component": source, "file": include["file"]},
                    "target": {
                        "component": target,
                        "file": include["target"],
                        "subordinate_to": parent,
                        "allowed_callers": allowed,
                    },
                },
                entries,
                target,
            )

    def finish(self) -> list[dict]:
        return sorted(
            self.gaps.values(),
            key=lambda gap: (gap["file"], gap["line"], gap["code"]),
        )
