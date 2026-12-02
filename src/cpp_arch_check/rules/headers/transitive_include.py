"""Check uses of entities provided through indirect includes (section 2.6)."""

from ...evidence.reference_evidence import ReferenceEvidence
from ...inputs.config import Config
from ...reporting.coverage import RuleCoverage
from ...reporting.results import Results, location, location_key


class TransitiveIncludeCheck:
    def __init__(self, config: Config, owners, coverage: RuleCoverage):
        self.selected = config.checks["transitive_include"]
        self.owners = owners
        self.clients = {
            path for path, owner in owners.items() if owner in self.selected
        }
        self.coverage = coverage
        self.reference_gaps = {}

    def observe(self, facts, entries, results):
        check_transitive(self.owners, facts, entries, results, self.selected)
        for gap in facts["gaps"]:
            if self.owners.get(gap.get("file")) not in self.selected:
                continue
            note = self.reference_gaps.setdefault(
                tuple(sorted(gap.items())),
                {
                    **gap,
                    "code": "unresolved_reference",
                    "rule": "transitive_include",
                    "compile_entries": set(),
                },
            )
            note["compile_entries"].update(entries)

    def finish(self):
        self.coverage.incomplete = bool(self.reference_gaps)
        return [
            {**note, "compile_entries": sorted(note["compile_entries"])}
            for note in self.reference_gaps.values()
        ]


def check_transitive(
    owners: dict[str, str],
    facts: dict,
    entries: list[int],
    results: Results,
    components: frozenset[str] | None = None,
) -> None:
    visibility = ReferenceEvidence(facts, owners)

    uses = {}
    for use in facts["references"]:
        # Uses collected only for the local-redeclaration rule are not client uses.
        if not use.get("client", True):
            continue
        key = (*location_key(use), use["order"], use["symbol"])
        if key not in uses or use["requires_definition"]:
            uses[key] = use
    for use in uses.values():
        if use.get("friend"):
            # Granting friendship names the type for access, not to use it.
            continue
        component = owners[use["file"]]
        if components is not None and component not in components:
            continue
        providers = use["providers"]
        if any(
            (
                use["local_declaration_suffices"]
                and owners.get(provider["file"]) == component
            )
            or visibility.directly_included(use, provider["file"])
            for provider in providers
        ):
            continue
        if any(
            owners.get(derived["file"]) != component
            and visibility.directly_included(use, derived["file"])
            for derived in visibility.visible_derived_classes(use)
        ):
            continue
        indirect = [
            provider
            for provider in providers
            if provider["file"] in owners
            and owners[provider["file"]] != component
            and provider["include_chain"]
        ]
        if not indirect:
            continue
        provider = min(
            indirect, key=lambda item: (len(item["include_chain"]), location_key(item))
        )
        results.finding(
            "transitive_include",
            component,
            location(use),
            f"{use['symbol']} relies on an indirectly included header.",
            {
                "symbol": use["symbol"],
                "provider": location(provider),
                "provider_component": owners[provider["file"]],
                "include_chain": provider["include_chain"],
                "requires_definition": use["requires_definition"],
            },
            entries,
            use["symbol"],
        )
