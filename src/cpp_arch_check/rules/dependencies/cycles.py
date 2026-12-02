"""Observed include cycles and cycles in declared dependency policies."""

from ...inputs.config import Config
from ...reporting.coverage import RuleCoverage
from ...reporting.results import Results
from .graph import (
    AllowedGraph,
    ObservedGraph,
    closed_path,
    path_evidence,
    strongly_connected,
)


def record_cycle_edges(
    owners: dict[str, str], facts: dict, entries: list[int], results: Results
) -> None:
    for include in facts["includes"]:
        source = owners.get(include["file"])
        target = owners.get(include["target"])
        if source and target and source != target:
            results.include_edge(source, target, include, entries)


def check_cycles(
    config: Config, owners: dict[str, str], results: Results, coverage: RuleCoverage
) -> None:
    # A cycle anchored at selected components can traverse any managed file.
    coverage.sources = set(config.sources)
    coverage.headers = set(config.headers)
    graph: dict[str, list[str]] = {component: [] for component in owners.values()}
    for source, target in sorted(results.edges):
        graph[source].append(target)
    selected = config.checks["component_cycles"]
    for members in strongly_connected(graph):
        anchors = selected.intersection(members)
        if len(members) < 2 or not anchors:
            continue
        path = closed_path(graph, set(members), min(anchors))
        edge_list, entries = path_evidence(results.edges, path)
        point = edge_list[0]["includes"][0]["location"]
        results.finding(
            "component_cycles",
            path[0],
            point,
            "Active includes form a cycle between components.",
            {"members": members, "cycle": path, "edges": edge_list},
            entries,
        )


_AGGREGATE_MESSAGES = {
    "package": "Active includes form a cycle between packages of a package group.",
    "release_unit": "Active includes form a cycle between release units.",
}


def check_aggregate_cycles(
    config: Config, graphs: dict[str, ObservedGraph], results: Results
) -> None:
    selected = config.checks["dependency_graph"]
    for level, message in _AGGREGATE_MESSAGES.items():
        observed = graphs[level]
        for members in strongly_connected(observed.graph):
            anchors = [unit for unit in members if selected & observed.members[unit]]
            if len(members) < 2 or not anchors:
                continue
            path = closed_path(observed.graph, set(members), min(anchors))
            edge_list, entries = path_evidence(observed.edges, path)
            first = edge_list[0]["includes"][0]
            results.finding(
                "dependency_graph",
                first["components"][0],
                first["location"],
                message,
                {"level": level, "members": members, "cycle": path, "edges": edge_list},
                entries,
                f"{level}:{'/'.join(path)}",
            )


_ALLOWED_MESSAGES = {
    "component": "Declared dependencies form a cycle between components of a package.",
    "package": "Declared dependencies form a cycle between packages of a package group.",
    "release_unit": "Declared dependencies form a cycle between release units.",
}


def check_allowed_cycles(
    config: Config, graphs: dict[str, AllowedGraph], results: Results
) -> None:
    """Report each cycle of declared dependencies with the fields closing it.

    Sections 2.8.2 and 2.9.1 make the declared cycle itself the violation, so
    a unit needs no component for its cycle to count when the rule runs for
    every component; such a finding carries no component. An explicit
    component selection keeps only the cycles through a selected component.
    """
    selected = config.checks["dependency_graph"]
    everywhere = selected == config.components
    for level, message in _ALLOWED_MESSAGES.items():
        allowed = graphs[level]
        for members in strongly_connected(allowed.graph):
            if len(members) < 2:
                continue
            anchors = [unit for unit in members if selected & allowed.members[unit]]
            if not anchors and not everywhere:
                continue
            # Close the path through a unit holding a selected component; a
            # cycle of units without any component starts at its first member.
            start = min(anchors) if anchors else members[0]
            path = closed_path(allowed.graph, set(members), start)
            edges = [
                {
                    "source": source,
                    "target": target,
                    "declaration": allowed.edges[source, target],
                }
                for source, target in zip(path, path[1:])
            ]
            results.finding(
                "dependency_graph",
                min(selected & allowed.members[start]) if anchors else None,
                {
                    "file": str(config.config_file),
                    "field": edges[0]["declaration"]["field"],
                },
                message,
                {"level": level, "members": members, "cycle": path, "edges": edges},
                [],
                f"allowed:{level}:{'/'.join(path)}",
            )
