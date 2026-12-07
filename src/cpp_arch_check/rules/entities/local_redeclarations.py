"""Component property 4 (section 1.11.1).

A translation unit must not bypass the header that declares an entity by
writing its own ``extern`` variable declaration or function prototype.  In
ordinary mode a local redeclaration is reported only when a use actually
depends on it, that is when the declaration in the providing component's
header is not visible at the use point.  Strict mode also reports confirmed
cross-component redeclarations that no use relies on.

The facts come from :mod:`cpp_arch_check.evidence.entity_index` for entity
identity and headers, and from the per-unit reference facts for the use points.
This module only adds the decision and its coverage diagnostics.
"""

from collections import defaultdict
from dataclasses import dataclass
import sys

from ...evidence.entity_index import Context, EntityIndex, Site, context_order
from ...inputs.config import Config
from ...reporting.results import Results


RULE = "local_redeclaration"
AMBIGUOUS_PROVIDER = "ambiguous_provider"
EXCLUSIVE_CONFIGURATION = "exclusive_configuration"

_PROTOTYPE_KINDS = {"FUNCTION_DECL", "FUNCTION_TEMPLATE"}


@dataclass(slots=True, eq=False)
class Use:
    """One reference written in a managed file, kept for the judgement.

    Only what the judgement reads is kept: where the use is, which entity it
    names, the files of the headers whose declarations were visible there,
    the compile entries and the configuration of the unit.  The reference
    facts of the unit are released with it.  ``order`` is the position of the
    use among those of the run; the judgement reports uses in it.
    """

    entity: str
    file: str
    line: int
    column: int
    offset: int
    provider_files: frozenset
    compile_entries: tuple
    context: Context
    order: int


class Uses:
    """The uses of a run, each kept under the entity it names.

    A judgement asks for the uses of one entity.  A list of every use of the
    run would be walked for each local redeclaration, which grows with the
    product of both counts.
    """

    def __init__(self):
        self.by_entity: dict[str, list[Use]] = defaultdict(list)
        # Provider file sets are shared: many uses name the same declaration.
        self._providers: dict[tuple, frozenset] = {}
        self._count = 0

    def add(self, reference: dict, entries: tuple, context: Context) -> None:
        """Keep one reference of a unit compiled as `entries` under `context`."""
        providers = tuple(
            provider.get("file") for provider in reference.get("providers", ())
        )
        files = self._providers.get(providers)
        if files is None:
            files = self._providers[providers] = frozenset(providers)
        use = Use(
            entity=sys.intern(reference["entity"]),
            file=sys.intern(reference["file"]),
            line=reference["line"],
            column=reference["column"],
            offset=reference["offset"],
            provider_files=files,
            # One tuple serves every use of the unit.
            compile_entries=entries,
            context=context,
            order=self._count,
        )
        self.by_entity[use.entity].append(use)
        self._count += 1


def _local(site: Site) -> bool:
    """Whether the site is a hand-written local redeclaration of an entity.

    Only file-scope function prototypes and ``extern`` variable declarations
    qualify.  Class members, friend declarations inside records, definitions and
    type forward declarations are not local redeclarations.
    """
    if site.definition or site.parent or site.enclosing or site.friend:
        return False
    if site.kind == "VAR_DECL":
        return site.storage == "EXTERN"
    return site.kind in _PROTOTYPE_KINDS


def _providers(index: EntityIndex, site: Site) -> dict[str, list[Site]]:
    """Return the components whose headers declare the same entity.

    Any header declaration, including an inline definition, can be the provider;
    a friend declaration or a forward declaration of a tag does not provide an
    entity.  The redeclaration itself never provides the entity.
    """
    providers: dict[str, list[Site]] = defaultdict(list)
    for other in index.matches(site):
        if other is site or other.role != "header" or other.friend or other.in_tag:
            continue
        providers[other.component].append(other)
    return providers


def _uses(uses: Uses, site: Site) -> list[Use]:
    """Return the observed uses of the entity in translation units that saw `site`."""
    entries = set(site.entries)
    found = []
    for key in site.keys():
        found.extend(
            use
            for use in uses.by_entity.get(key, ())
            if not entries.isdisjoint(use.compile_entries)
        )
    return sorted(found, key=lambda use: use.order)


def _visible(use: Use, providers: list[Site]) -> bool:
    """Whether a provider header declaration was visible at the use point."""
    return not use.provider_files.isdisjoint(site.file for site in providers)


def _compatible_with_site(site: Site, providers: list[Site]) -> bool:
    return any(
        not provider_context.conflicts(site_context)
        for provider in providers
        for provider_context in provider.contexts
        for site_context in site.contexts
    )


def _compatible_with_use(use: Use, providers: list[Site]) -> bool:
    context = use.context
    if context is None:
        return True
    return any(
        not provider_context.conflicts(context)
        for site in providers
        for provider_context in site.contexts
    )


def _configurations(contexts) -> list[list[str]]:
    return [context.flags() for context in sorted(contexts, key=context_order)]


def _site(site: Site) -> dict:
    return {
        "location": dict(site.location),
        "component": site.component,
        "compile_entries": sorted(set(site.entries)),
    }


def _use(use: Use, providers: list[Site]) -> dict:
    return {
        "location": {
            "file": use.file,
            "line": use.line,
            "column": use.column,
            "offset": use.offset,
        },
        "compile_entries": sorted(set(use.compile_entries)),
        "provider_visible": _visible(use, providers),
    }


def _conflicts(site: Site, providers: list[Site]) -> list[str]:
    return sorted(
        {
            conflict
            for provider in providers
            for provider_context in provider.contexts
            for site_context in site.contexts
            for conflict in site_context.conflicts(provider_context)
        }
    )


def _gap(code, site: Site, message: str, entries, **details) -> dict:
    return {
        "rule": RULE,
        "code": code,
        **dict(site.location),
        "subject": site.name,
        "message": message,
        "compile_entries": sorted(set(entries)),
        **details,
    }


def _gap_key(gap: dict) -> tuple:
    """Identify a coverage gap so one entity yields one diagnostic, not one per site."""
    providers = gap.get("providers") or ([gap["provider"]] if "provider" in gap else [])
    return (
        gap["code"],
        gap["subject"],
        tuple((item["component"], item["location"]["file"]) for item in providers),
    )


def _components(components: list[str]) -> str:
    names = ", ".join(f"'{component}'" for component in components)
    return f"component {names}" if len(components) == 1 else f"components {names}"


def _evidence(site: Site, providers: list[Site], uses: list[Use], basis: str) -> dict:
    return {
        "symbol": site.name,
        "entity": site.usr,
        "kind": site.kind,
        "type": site.type,
        "canonical_type": site.canonical_type,
        "language": site.language,
        "storage": site.storage,
        "basis": basis,
        "redeclaration": _site(site),
        "provider": _site(providers[0]),
        "providers": [_site(provider) for provider in providers],
        "uses": [_use(use, providers) for use in uses],
        "configurations": {
            "redeclaration": _configurations(site.contexts),
            "provider": _configurations(
                context for provider in providers for context in provider.contexts
            ),
            "use": [use.context.flags() for use in uses if use.context is not None],
        },
    }


def _judge(
    config: Config, site: Site, providers: dict[str, list[Site]], uses, results, gaps
):
    provider_sites = sorted(
        (provider for group in providers.values() for provider in group),
        key=lambda provider: provider.order,
    )
    if len(providers) > 1:
        gaps.append(
            _gap(
                AMBIGUOUS_PROVIDER,
                site,
                f"{site.name} is declared locally in component '{site.component}' but "
                f"headers of {_components(sorted(providers))} declare it; the providing "
                "component is not unique.",
                [
                    *site.entries,
                    *(entry for item in provider_sites for entry in item.entries),
                ],
                providers=[_site(provider) for provider in provider_sites],
            )
        )
        return
    (provider_component, provider_component_sites) = next(iter(providers.items()))
    provider_sites = sorted(
        provider_component_sites, key=lambda provider: provider.order
    )
    if not _compatible_with_site(site, provider_sites):
        gaps.append(
            _gap(
                EXCLUSIVE_CONFIGURATION,
                provider_sites[0],
                f"{site.name} is declared locally in component '{site.component}' and in "
                f"a header of component '{provider_component}' under compile configurations "
                "that exclude each other; the provider cannot be confirmed.",
                [
                    *site.entries,
                    *(entry for item in provider_sites for entry in item.entries),
                ],
                conflicts=_conflicts(site, provider_sites),
                redeclaration={
                    **_site(site),
                    "configurations": _configurations(site.contexts),
                },
                provider={
                    **_site(provider_sites[0]),
                    "configurations": _configurations(
                        context for item in provider_sites for context in item.contexts
                    ),
                },
            )
        )
        return
    observed = _uses(uses, site)
    unconfirmed = [
        use
        for use in observed
        if not _visible(use, provider_sites)
        and not _compatible_with_use(use, provider_sites)
    ]
    if unconfirmed:
        gaps.append(
            _gap(
                EXCLUSIVE_CONFIGURATION,
                provider_sites[0],
                f"{site.name} is used locally in component '{site.component}' under a "
                f"compile configuration that excludes the header of component "
                f"'{provider_component}'; the provider cannot be confirmed for this use.",
                [
                    *site.entries,
                    *(entry for use in unconfirmed for entry in use.compile_entries),
                ],
                conflicts=sorted(
                    {
                        conflict
                        for use in unconfirmed
                        for item in provider_sites
                        for context in item.contexts
                        for conflict in use.context.conflicts(context)
                    }
                ),
                redeclaration={
                    **_site(site),
                    "configurations": _configurations(site.contexts),
                },
                provider={
                    **_site(provider_sites[0]),
                    "configurations": _configurations(
                        context for item in provider_sites for context in item.contexts
                    ),
                },
                uses=[
                    {
                        "location": {
                            "file": use.file,
                            "line": use.line,
                            "column": use.column,
                            "offset": use.offset,
                        },
                        "configurations": [use.context.flags()],
                    }
                    for use in unconfirmed
                ],
            )
        )
    substitutions = [
        use
        for use in observed
        if not _visible(use, provider_sites) and use not in unconfirmed
    ]
    strict = config.local_redeclaration.strict
    cross_component = site.component != provider_component
    if strict and cross_component:
        selected = observed
        basis = "strict"
    elif substitutions:
        selected = substitutions
        basis = "use"
    else:
        return
    if basis == "strict":
        message = (
            f"{site.name} is declared locally in component '{site.component}' although "
            f"a header of component '{provider_component}' declares it."
        )
    else:
        message = (
            f"{site.name} is declared locally in component '{site.component}' and used "
            f"while the declaration in a header of component '{provider_component}' is "
            "not visible."
        )
    entries = [
        *site.entries,
        *(entry for item in provider_sites for entry in item.entries),
        *(entry for use in selected for entry in use.compile_entries),
    ]
    results.finding(
        RULE,
        site.component,
        dict(site.location),
        message,
        _evidence(site, provider_sites, selected, basis),
        entries,
        site.name,
    )


def use_files(config: Config) -> list[str]:
    """Return the files of the selected components whose uses are judged."""
    selected = config.checks.get(RULE, frozenset())
    return sorted(
        str(path)
        for path, component in (config.headers | config.sources).items()
        if component in selected
    )


def record_uses(
    config: Config, facts: dict, entries, context: Context, uses: Uses
) -> None:
    """Keep the uses observed in the files of the selected components.

    The per-unit facts are released with their AST, so what the judgement
    reads of each reference is copied here, with the compile entries and the
    context that decide whether a providing header could have been visible.
    """
    files = set(use_files(config))
    entries = tuple(entries)
    for reference in facts.get("references", ()):
        if reference.get("file") in files:
            uses.add(reference, entries, context)


def check(
    config: Config, index: EntityIndex, uses: Uses, results: Results
) -> list[dict]:
    """Report local redeclarations that bypass a providing header.

    ``uses`` holds the reference facts recorded for the files of the selected
    components, one item per use with its entity identity, compile entries and
    context.  The returned items are coverage diagnostics: a providing
    component that is not unique, or a provider observed only under compile
    configurations that exclude the redeclaration or its use.
    """
    selected = config.checks.get(RULE, frozenset())
    gaps = []
    reported = set()
    for site in sorted(
        index.sites.values(),
        key=lambda item: (item.file, item.location["offset"], item.kind),
    ):
        if site.component not in selected or not _local(site):
            continue
        providers = _providers(index, site)
        if not providers:
            # No managed header declares the entity, so no header is bypassed.
            continue
        before = len(gaps)
        _judge(config, site, providers, uses, results, gaps)
        for gap in gaps[before:]:
            key = _gap_key(gap)
            if key in reported:
                gaps.pop(gaps.index(gap))
            else:
                reported.add(key)
    return gaps
