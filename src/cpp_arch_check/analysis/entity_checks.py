"""Collect and judge declarations shared by the entity-based checks."""

from ..evidence.entity_index import EntityIndex, context_of
from ..rules.entities import (
    component_boundaries,
    cross_component_definitions,
    cross_component_friends,
    external_definitions,
    local_redeclarations,
    protocol_class,
)


class EntityChecks:
    def __init__(self, config, owners, coverage, advisory_headers=()):
        self.config = config
        self.coverage = coverage
        self.index = EntityIndex(config)
        self.roles = {
            str(path): "header"
            for path, owner in config.headers.items()
            if owner in advisory_headers
        }
        self.entity_rules = [
            rule
            for rule in (
                external_definitions.RULE,
                cross_component_definitions.RULE,
                cross_component_friends.RULE,
                protocol_class.RULE,
            )
            if rule in config.checks
        ]
        self.records = protocol_class.RULE in config.checks
        self.redeclarations = local_redeclarations.RULE in config.checks
        self.boundaries = component_boundaries.RULE in config.checks
        self.use_files = (
            local_redeclarations.use_files(config) if self.redeclarations else []
        )
        self.clients = set(owners) if self.boundaries else set()
        self.boundary_scan = (
            component_boundaries.IncludeScan(config, owners)
            if self.boundaries
            else None
        )
        self.private = (
            component_boundaries.PrivateConventions(config, owners)
            if self.boundaries
            else None
        )
        self.uses = local_redeclarations.Uses()
        self.private_uses = []

        if self.entity_rules or self.redeclarations or self.boundaries:
            # All headers may declare the entity; finding a definition for
            # ownership, friendship or class shape also requires all sources.
            self.roles.update((str(path), "header") for path in config.headers)
            everywhere = any(
                rule in config.checks
                for rule in (
                    cross_component_definitions.RULE,
                    cross_component_friends.RULE,
                    protocol_class.RULE,
                )
            )
            judged = config.checks.get(external_definitions.RULE, frozenset())
            judged |= config.checks.get(local_redeclarations.RULE, frozenset())
            self.roles.update(
                (str(path), "source")
                for path, owner in config.sources.items()
                if everywhere or owner in judged
            )

        for rule in (cross_component_definitions.RULE, component_boundaries.RULE):
            if rule in config.checks:
                coverage[rule].sources = set(config.sources)
                coverage[rule].headers = set(config.headers)
        if external_definitions.RULE in config.checks:
            coverage[external_definitions.RULE].headers.clear()
        if self.redeclarations:
            coverage[local_redeclarations.RULE].headers = set(config.headers)

    def observe_private_access(self, facts, entries, results):
        if self.boundary_scan is not None:
            self.boundary_scan.run(facts, entries, results)
            # Only a reference that may name a private entity is kept for the
            # judgement; the index it needs is complete after the last unit.
            if not self.private.vacuous:
                self.private_uses.extend(
                    (use, list(entries))
                    for use in facts.get("references", ())
                    if self.private.protects(use)
                )

    def observe(self, command, analysis, results):
        if not self.roles:
            return []
        context = context_of(command)
        # The index keeps the snapshots taken beside the AST, never the unit.
        self.index.observe(
            context, command.entries, analysis.observations, analysis.friends
        )
        facts = analysis.facts
        if self.redeclarations:
            local_redeclarations.record_uses(
                self.config, facts, command.entries, context, self.uses
            )
        unresolved = list(facts.get("entity_gaps", ()))
        # The findings were decided in the analysis, where the AST was alive;
        # they are recorded here, where the serial run decides them.
        results.replay(analysis.findings)
        unresolved.extend(analysis.gaps)
        diagnostics = []
        for gap in unresolved:
            for rule in self.entity_rules:
                self.coverage[rule].incomplete = True
                diagnostics.append(
                    {
                        **gap,
                        "code": "entity_unresolved",
                        "rule": rule,
                        "compile_entries": command.entries,
                    }
                )
        return diagnostics

    def finish(self, results, diagnostics):
        config, index = self.config, self.index
        for rule in (cross_component_definitions, cross_component_friends):
            if rule.RULE in config.checks:
                self._record_gaps(
                    rule.RULE, rule.check(config, index, results), diagnostics
                )
        if self.redeclarations:
            self._record_gaps(
                local_redeclarations.RULE,
                local_redeclarations.check(config, index, self.uses, results),
                diagnostics,
            )
        if self.boundary_scan is not None:
            self._record_gaps(
                component_boundaries.RULE,
                component_boundaries.check_private_access(
                    config, index, self.private_uses, results
                ),
                diagnostics,
            )
            self._record_gaps(
                component_boundaries.RULE, self.boundary_scan.finish(), diagnostics
            )
        if self.records:
            self._record_gaps(
                protocol_class.RULE,
                protocol_class.check(config, index, results),
                diagnostics,
            )

    def _record_gaps(self, rule, gaps, diagnostics):
        if gaps:
            self.coverage[rule].incomplete = True
            diagnostics.extend(gaps)
