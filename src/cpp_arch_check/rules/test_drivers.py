"""Test drivers as extensions of a component (section 2.14).

A test driver is declared apart from the production sources of the component it
exercises. Its direct includes are recorded apart from the production include
graph: the driver may include the component under test and the same-package
components that component directly depends on. Includes that cross a package or
release-unit boundary consult the same declared access policy as production
code, including narrowed grants (sections 2.8, 2.9 and 2.16). When the component
under test was not fully observed, a missing actual edge is not evidence that
the dependency does not exist, so it yields a coverage gap instead of a finding.
"""

from collections import defaultdict
from pathlib import Path

from ..inputs.config import Config
from ..inputs.conventions import Conventions
from ..reporting.coverage import RuleCoverage
from ..reporting.results import Results
from .dependencies.graph import includes
from .dependencies.include_policy import Decision, authorize, explain, provenance


RULE = "test_drivers"
_LEVELS = {
    "component": "component",
    "package": "package",
    "release_unit": "release unit",
}


def _component_files(config: Config, component: str) -> tuple[set[Path], set[Path]]:
    sources = {path for path, owner in config.sources.items() if owner == component}
    headers = {path for path, owner in config.headers.items() if owner == component}
    return sources, headers


def _component_complete(
    config: Config, component: str, compiled: set[Path], observed: set[Path]
) -> bool:
    """Whether every production file of the component was successfully read."""
    sources, headers = _component_files(config, component)
    return sources <= compiled and headers <= observed


def coverage_files(config: Config, selected: frozenset[str]) -> tuple[set, set]:
    """Files the rule must analyze: the drivers and their components' code."""
    sources = {
        source
        for driver in config.test_drivers.values()
        if driver.component in selected
        for source in driver.sources
    }
    headers: set[Path] = set()
    for component in selected:
        component_sources, component_headers = _component_files(config, component)
        sources |= component_sources
        headers |= component_headers
    return sources, headers


def record_edges(
    config: Config, facts: dict, entries: list[int], results: Results
) -> None:
    """Retain direct includes written in test driver files.

    Only include directives physically located in a declared driver are
    considered; includes of headers the driver reaches belong to their own
    component's production edges, if any.
    """
    owners = config.headers | config.sources
    for include in facts["includes"]:
        driver = config.test_driver_sources.get(Path(include["file"]))
        if driver is None:
            continue
        target = owners.get(Path(include["target"]))
        if target is None:
            continue
        results.test_include_edge(driver, target, include, entries)


def _component_base(config: Config, component: str) -> str:
    package = config.component_packages.get(component)
    if package and component.startswith(package + "_"):
        return component[len(package) + 1 :]
    return component


def _structure(config: Config, results: Results) -> None:
    """Check that the declared drivers follow the configured organization."""
    options = config.test_driver_options
    selected = config.checks[RULE]
    conventions = Conventions(config)
    per_component: dict[str, list] = defaultdict(list)
    for driver in config.test_drivers.values():
        per_component[driver.component].append(driver)
    for component in sorted(selected):
        actual = len(per_component.get(component, ()))
        if actual == options.count:
            continue
        word = "test driver" if options.count == 1 else "test drivers"
        results.finding(
            RULE,
            component,
            {"file": str(config.config_file), "field": "test_drivers"},
            f"Component {component} must have exactly {options.count} {word}; "
            f"found {actual}.",
            {"component": component, "expected": options.count, "actual": actual},
            [],
            "count",
        )
    expected_directories = tuple(
        (config.root / item).resolve() for item in options.directory
    )
    for driver in sorted(config.test_drivers.values(), key=lambda item: item.name):
        if driver.component not in selected:
            continue
        convention = conventions.of(driver.component)
        template = convention.test_driver
        for source in driver.sources:
            if template is not None:
                expected = (
                    template.replace("{component}", driver.component)
                    .replace(
                        "{package}",
                        config.component_packages.get(driver.component) or "",
                    )
                    .replace("{base}", _component_base(config, driver.component))
                )
                if source.name != expected:
                    results.finding(
                        RULE,
                        driver.component,
                        {"file": str(source)},
                        f"Test driver {driver.name} must match {template!r}: "
                        f"expected {expected}, found {source.name}.",
                        {
                            "kind": "root",
                            "driver": driver.name,
                            "expected_name": expected,
                            "pattern": template,
                            "file": str(source),
                        },
                        [],
                        "root",
                    )
            if not any(source.name.endswith(suffix) for suffix in options.suffix):
                expected = " or ".join(options.suffix)
                results.finding(
                    RULE,
                    driver.component,
                    {"file": str(source)},
                    f"Test driver {driver.name} must end with {expected}: {source}.",
                    {
                        "driver": driver.name,
                        "expected_suffix": expected,
                        "file": str(source),
                    },
                    [],
                    "suffix",
                )
            if expected_directories and source.parent not in expected_directories:
                expected = " or ".join(str(item) for item in expected_directories)
                results.finding(
                    RULE,
                    driver.component,
                    {"file": str(source)},
                    f"Test driver {driver.name} must reside in {expected}: {source}.",
                    {
                        "driver": driver.name,
                        "expected_directory": expected,
                        "file": str(source),
                    },
                    [],
                    "directory",
                )


def _reachable(edges: dict, start: str, goal: str) -> bool:
    """Whether ``start`` reaches ``goal`` through production edges only."""
    pending = [start]
    seen = {start}
    while pending:
        current = pending.pop()
        for source, target in edges:
            if source != current or target in seen:
                continue
            if target == goal:
                return True
            seen.add(target)
            pending.append(target)
    return False


def _policy(decision: Decision | None) -> dict | None:
    if decision is None:
        return None
    dependency = decision.dependency
    return {
        "field": decision.field,
        "declaration": {
            "field": dependency.field,
            "access": dependency.access(),
        }
        if dependency
        else None,
    }


def _decide(
    config: Config,
    driver,
    target: str,
    production_edges: dict,
    compiled: set[Path],
    observed: set[Path],
) -> dict:
    """Classify one direct include of a test driver."""
    tested = driver.component
    destination = provenance(config, target)
    origin = provenance(config, tested)
    if target == tested:
        return {
            "verdict": "allowed",
            "basis": "component_under_test",
            "reason": None,
            "target": destination,
            "decision": None,
        }
    same_package = config.component_packages.get(
        tested
    ) == config.component_packages.get(target)
    if same_package:
        # Section 2.14.4: the driver inherits the component's direct physical
        # dependencies. An indirect dependency is coincidental, not a grant.
        if (tested, target) in production_edges:
            return {
                "verdict": "allowed",
                "basis": "same_package_direct_dependency",
                "reason": None,
                "target": destination,
                "decision": None,
            }
        if not _component_complete(config, tested, compiled, observed):
            return {
                "verdict": "undecided",
                "basis": "same_package_direct_dependency",
                "reason": "coverage",
                "target": destination,
                "decision": None,
            }
        return {
            "verdict": "denied",
            "basis": "same_package_direct_dependency",
            "reason": "indirect"
            if _reachable(production_edges, tested, target)
            else "not_direct",
            "target": destination,
            "decision": None,
        }
    decision = authorize(config, origin, destination)
    if decision.status in {"allowed", "optional", "given"}:
        return {
            "verdict": "allowed",
            "basis": "access_policy",
            "reason": decision.reason,
            "target": destination,
            "decision": decision,
        }
    if decision.status == "denied":
        return {
            "verdict": "denied",
            "basis": "access_policy",
            "reason": decision.reason,
            "target": destination,
            "decision": decision,
        }
    return {
        "verdict": "undecided",
        "basis": "access_policy",
        "reason": decision.reason or decision.status,
        "target": destination,
        "decision": decision,
    }


def _target(provenance_report, file: str) -> dict:
    return {**provenance_report.report(), "file": file}


def _report_denial(
    config: Config,
    driver,
    target: str,
    verdict: dict,
    records: dict,
    results: Results,
) -> None:
    tested = driver.component
    decision = verdict["decision"]
    if decision is None:
        if verdict["reason"] == "indirect":
            message = (
                f"{driver.name} includes {target} from the same package, but "
                f"{tested} depends on it only indirectly; a test driver may add "
                "only direct same-package dependencies of the component under "
                "test (2.14.4)."
            )
        else:
            message = (
                f"{driver.name} includes {target} from the same package, but "
                f"{tested} does not directly depend on it; a test driver may add "
                "only direct same-package dependencies of the component under "
                "test (2.14.4)."
            )
        policy = None
        level = "component"
    else:
        level = decision.crossed.level
        message = (
            f"{driver.name} includes {target} across the {_LEVELS[level]} "
            "boundary without an allowed direct dependency: "
            f"{explain(decision, target)}"
        )
        policy = _policy(decision)
    for record in includes(records):
        results.finding(
            RULE,
            tested,
            record["location"],
            message,
            {
                "driver": driver.name,
                "basis": verdict["basis"],
                "reason": verdict["reason"],
                "level": level,
                "source": provenance(config, tested).report(),
                "target": _target(verdict["target"], record["target"]),
                "policy": policy,
            },
            record["compile_entries"],
            driver.name,
        )


def _policy_gaps(config: Config, keyed: dict[str, dict]) -> list[dict]:
    gaps = []
    for field in sorted(keyed):
        gap = keyed[field]
        targets = sorted(gap.pop("targets"))
        if gap["code"] == "policy_undeclared":
            message = (
                f"The allow list is not declared: test-driver includes of "
                f"{', '.join(targets)} cannot be judged. Declare {field} to "
                "state the policy."
            )
        else:
            message = (
                f"The provenance needed to judge test-driver includes of "
                f"{', '.join(targets)} is missing. Declare {field}."
            )
        gaps.append(
            {
                "rule": RULE,
                "code": gap["code"],
                "file": str(config.config_file),
                "field": field,
                "message": message,
                "targets": targets,
            }
        )
    return gaps


def _coverage_gaps(config: Config, components: dict[str, set[str]]) -> list[dict]:
    return [
        {
            "rule": RULE,
            "code": "dependency_unproven",
            "file": str(config.config_file),
            "component": component,
            "message": (
                f"Component {component} is not fully analyzed; the absence of a "
                "direct dependency on "
                f"{', '.join(sorted(targets))} is not proven, so these "
                "test-driver includes are not judged."
            ),
            "targets": sorted(targets),
        }
        for component, targets in sorted(components.items())
    ]


def check(
    config: Config,
    results: Results,
    compiled: set[Path],
    observed: set[Path],
    coverage: RuleCoverage,
) -> tuple[dict, list[dict]]:
    """Judge declared test drivers and return their report and gaps."""
    _structure(config, results)
    selected = config.checks[RULE]
    coverage.sources, coverage.headers = coverage_files(config, selected)
    production_edges = results.edges
    undecided_coverage: dict[str, set[str]] = defaultdict(set)
    undecided_policy: dict[str, dict] = {}
    drivers = []
    for driver in sorted(config.test_drivers.values(), key=lambda item: item.name):
        if driver.component not in selected:
            continue
        entries = []
        for (name, target), records in sorted(results.test_edges.items()):
            if name != driver.name:
                continue
            verdict = _decide(
                config, driver, target, production_edges, compiled, observed
            )
            if verdict["verdict"] == "denied":
                _report_denial(config, driver, target, verdict, records, results)
            elif verdict["verdict"] == "undecided":
                decision = verdict["decision"]
                if decision is None:
                    undecided_coverage[driver.component].add(target)
                else:
                    gap = undecided_policy.setdefault(
                        decision.field,
                        {
                            "code": "policy_undeclared"
                            if decision.status == "undeclared"
                            else "provenance_missing",
                            "targets": set(),
                        },
                    )
                    gap["targets"].add(
                        decision.crossed.target
                        if decision.crossed is not None
                        else target
                    )
            for record in includes(records):
                entries.append(
                    {
                        "location": record["location"],
                        "target": _target(verdict["target"], record["target"]),
                        "verdict": verdict["verdict"],
                        "basis": verdict["basis"],
                        "reason": verdict["reason"],
                        "policy": _policy(verdict["decision"]),
                        "compile_entries": record["compile_entries"],
                    }
                )
        target_provenance = provenance(config, driver.component)
        drivers.append(
            {
                "name": driver.name,
                "component": driver.component,
                "package": target_provenance.package,
                "release_unit": target_provenance.release_unit,
                "sources": [str(source) for source in driver.sources],
                "coverage": {
                    "complete": _component_complete(
                        config, driver.component, compiled, observed
                    )
                },
                "includes": entries,
            }
        )
    report = {
        "options": {
            "count": config.test_driver_options.count,
            "suffix": (
                config.test_driver_options.suffix[0]
                if len(config.test_driver_options.suffix) == 1
                else list(config.test_driver_options.suffix)
            ),
            "directory": (
                config.test_driver_options.directory[0]
                if len(config.test_driver_options.directory) == 1
                else (
                    list(config.test_driver_options.directory)
                    if config.test_driver_options.directory
                    else None
                )
            ),
        },
        "drivers": drivers,
    }
    gaps = _policy_gaps(config, undecided_policy)
    gaps.extend(_coverage_gaps(config, dict(undecided_coverage)))
    coverage.incomplete = bool(gaps)
    return report, gaps
