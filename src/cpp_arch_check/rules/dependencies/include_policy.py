"""Actual direct includes against the declared access policy (2.8, 2.9, 2.16).

A direct include between two components is judged at the aggregate boundary
it actually crosses: same-package components, packages of one package group
or release units. The including unit's ``allow`` list at that level decides;
an authorization never carries over levels or through a third unit, and a
virtual dependency keeps the edge without granting access.
"""

from dataclasses import dataclass

from ...inputs.config import Config, Dependency
from ...reporting.results import Results


RULE = "include_policy"
_THIRD_PARTY = "third_party"
# Verdicts that need no report: the include is granted, or no policy governs
# the code here (a same-package component without an access list, the own
# code of a third-party unit).
_SETTLED = {"allowed", "optional", "given"}
_BOUNDARIES = {
    "component": "component",
    "package": "package",
    "release_unit": "release unit",
}


@dataclass(frozen=True)
class Provenance:
    """The component a file belongs to and the aggregates declared for it."""

    component: str
    package: str | None
    release_unit: str | None

    def report(self, **extra) -> dict:
        return {
            "component": self.component,
            "package": self.package,
            "release_unit": self.release_unit,
            **extra,
        }


@dataclass(frozen=True)
class Boundary:
    """The aggregate level an include crosses and the units on either side."""

    level: str
    source: str
    target: str


@dataclass(frozen=True)
class Decision:
    """The verdict on one direct include and the policy behind it."""

    # allowed: a declared entry grants the target. denied: the policy is
    #   declared and grants nothing for the target. undeclared: the policy is
    #   missing at a level that must be validated. optional: same-package
    #   components state no access list, which is the default (2.16.2.1).
    #   given: the including code is third-party. unknown: an aggregate of
    #   one side is not declared, so no level applies.
    status: str
    crossed: Boundary | None = None
    field: str | None = None
    dependency: Dependency | None = None
    reason: str | None = None


def provenance(config: Config, component: str) -> Provenance:
    """Return the package and release unit a component is declared to be in."""
    package = config.component_packages.get(component)
    unit = (config.packages[package] or package) if package else None
    return Provenance(component, package, unit)


def policy_field(config: Config, level: str, unit: str) -> str:
    """Return the TOML field where a unit declares its ``allow`` list."""
    if level == "component":
        return f"components.{unit}.allow"
    # A standalone package is itself a release unit and declares its own
    # envelope; a package group declares the envelope of all its packages.
    return (
        f"packages.{unit}.allow"
        if level == "package" or unit in config.packages
        else f"package_groups.{unit}.allow"
    )


def authorize(config: Config, source: Provenance, target: Provenance) -> Decision:
    """Decide whether ``source`` may directly include code of ``target``.

    The policy is the ``allow`` list of the including unit at the boundary the
    include crosses. Nothing else authorizes the include: not a dependency
    declared at another level, not a path through the allowed graph.
    """
    if source.release_unit is None and target.release_unit is None:
        # No aggregates are declared: every component is a peer.
        crossed = Boundary("component", source.component, target.component)
    elif source.release_unit is None or target.release_unit is None:
        # No level names an unaggregated component, so no policy could ever
        # grant it: the configuration lacks the provenance.
        from_source = source.release_unit is None
        missing = source if from_source else target
        return Decision(
            "unknown",
            field=f"components.{missing.component}.package",
            reason="source_without_package"
            if from_source
            else "target_without_package",
        )
    elif source.release_unit != target.release_unit:
        crossed = Boundary("release_unit", source.release_unit, target.release_unit)
    elif source.package != target.package:
        crossed = Boundary("package", source.package, target.package)
    else:
        crossed = Boundary("component", source.component, target.component)
    field = policy_field(config, crossed.level, crossed.source)
    # Section 1.10 treats a third-party unit as given: its code is not ours to
    # govern, so its includes carry no policy to validate.
    if config.release_units.get(source.release_unit) == _THIRD_PARTY:
        return Decision("given", crossed, field)
    declared = config.policy(crossed.level, crossed.source)
    if declared is None:
        # Same-package components police themselves through their includes
        # (2.16.2.1) until the package opts in with an access list.
        status = "optional" if crossed.level == "component" else "undeclared"
        return Decision(status, crossed, field)
    for dependency in declared:
        if dependency.unit != crossed.target:
            continue
        if dependency.grants(target.component, target.package):
            return Decision("allowed", crossed, field, dependency)
        reason = "virtual" if dependency.virtual else "narrowed"
        return Decision("denied", crossed, field, dependency, reason)
    reason = "empty" if not declared else "not_listed"
    return Decision("denied", crossed, field, None, reason)


def explain(decision: Decision, component: str) -> str:
    """State why the consulted policy does not authorize ``component``."""
    unit = decision.crossed.target
    if decision.reason == "empty":
        return f"{decision.field} explicitly allows none."
    if decision.reason == "not_listed":
        return (
            f"{decision.field} does not name {unit} as an allowed direct "
            "dependency (authorization is not transitive)."
        )
    entry = decision.dependency
    if decision.reason == "virtual":
        return (
            f"{entry.field} declares {unit} as a virtual dependency, which "
            "grants no access to its code."
        )
    return (
        f"{entry.field} grants access to only part of {unit}; component "
        f"{component} is outside that scope."
    )


def evidence(
    source: Provenance, target: Provenance, decision: Decision, target_file: str
) -> dict:
    """Describe the include, the aggregates on both sides and the policy."""
    dependency = decision.dependency
    return {
        "level": decision.crossed.level,
        "reason": decision.reason,
        "source": source.report(),
        "target": target.report(file=target_file),
        "policy": {
            "field": decision.field,
            "declaration": {
                "field": dependency.field,
                "access": dependency.access(),
            }
            if dependency
            else None,
        },
    }


def check_include_policy(config: Config, edges: dict, results: Results) -> list[dict]:
    """Judge the observed includes of the selected components.

    Every include directive that crosses a boundary without a direct grant is
    a finding of the including component, carrying the include location, the
    aggregates on both sides, the policy consulted and the compile entries.
    An undeclared policy or an unknown aggregate leaves an include undecided;
    that is a coverage gap of the rule, not a violation.
    """
    selected = config.checks[RULE]
    gaps: dict[str, dict] = {}
    for (source, target), records in sorted(edges.items()):
        if source not in selected:
            continue
        origin, destination = provenance(config, source), provenance(config, target)
        decision = authorize(config, origin, destination)
        if decision.status in _SETTLED:
            continue
        if decision.status == "denied":
            _report(source, target, origin, destination, decision, records, results)
            continue
        # One gap per configuration item to declare, listing what it leaves
        # undecided.
        gap = gaps.setdefault(decision.field, _gap(config, decision, source, target))
        if decision.crossed is not None:
            gap["targets"].add(decision.crossed.target)
    reported = []
    for field in sorted(gaps):
        gap = gaps[field]
        targets = gap.pop("targets")
        if targets:
            gap["targets"] = sorted(targets)
        reported.append(gap)
    return reported


def _report(
    source: str,
    target: str,
    origin: Provenance,
    destination: Provenance,
    decision: Decision,
    records: dict,
    results: Results,
) -> None:
    """Record each include directive of the edge as an unauthorized include."""
    message = (
        f"{source} includes {target} across the "
        f"{_BOUNDARIES[decision.crossed.level]} boundary without an allowed "
        f"direct dependency: {explain(decision, target)}"
    )
    for record in records.values():
        results.finding(
            RULE,
            source,
            record["location"],
            message,
            evidence(origin, destination, decision, record["target"]),
            record["compile_entries"],
        )


def _gap(config: Config, decision: Decision, source: str, target: str) -> dict:
    """A gap located at the configuration item that would settle the includes."""
    undeclared = decision.status == "undeclared"
    if undeclared:
        crossed = decision.crossed
        message = (
            f"The allow list is not declared: includes of {crossed.target} "
            f"from {crossed.source} cannot be judged. Declare {decision.field} "
            "to state the policy."
        )
    else:
        from_source = decision.reason == "source_without_package"
        side = "from" if from_source else "to"
        message = (
            f"{source if from_source else target} belongs to no package; the "
            f"boundary crossed by includes {side} it cannot be determined. "
            f"Declare {decision.field}."
        )
    return {
        "rule": RULE,
        "code": "policy_undeclared" if undeclared else "provenance_missing",
        "file": str(config.config_file),
        "field": decision.field,
        "message": message,
        # Units whose code was included under the missing policy.
        "targets": set(),
    }
