"""Dependency graphs: projection onto aggregates, cycles and level numbers."""

from collections import deque
from dataclasses import dataclass, field

from ...inputs.config import Config


def adjacency(edges: dict, nodes) -> dict[str, list[str]]:
    graph = {node: [] for node in nodes}
    for source, target in sorted(edges):
        graph[source].append(target)
    return graph


def includes(records: dict) -> list[dict]:
    """Return include evidence in a stable order with unique compile entries."""
    return [
        {**record, "compile_entries": sorted(set(record["compile_entries"]))}
        for _, record in sorted(records.items())
    ]


def path_evidence(edges: dict, path: list[str]) -> tuple[list[dict], list[int]]:
    """Describe each edge of a closed path; return the edges and their entries."""
    described = []
    entries = set()
    for source, target in zip(path, path[1:]):
        evidence = includes(edges[source, target])
        entries.update(
            entry for record in evidence for entry in record["compile_entries"]
        )
        described.append({"source": source, "target": target, "includes": evidence})
    return described, sorted(entries)


def strongly_connected(graph: dict[str, list[str]]) -> list[list[str]]:
    """Return strongly connected groups using two iterative traversals."""
    reverse: dict[str, list[str]] = {node: [] for node in graph}
    for source, targets in graph.items():
        for target in targets:
            reverse[target].append(source)

    ordered = []
    visited = set()
    for node in sorted(graph):
        if node in visited:
            continue
        visited.add(node)
        stack = [(node, iter(graph[node]))]
        while stack:
            current, children = stack[-1]
            child = next(children, None)
            if child is None:
                stack.pop()
                ordered.append(current)
            elif child not in visited:
                visited.add(child)
                stack.append((child, iter(graph[child])))

    groups = []
    visited.clear()
    for node in reversed(ordered):
        if node in visited:
            continue
        visited.add(node)
        group = []
        pending = [node]
        while pending:
            current = pending.pop()
            group.append(current)
            for neighbor in reverse[current]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    pending.append(neighbor)
        groups.append(sorted(group))
    return groups


def closed_path(graph: dict[str, list[str]], group: set[str], start: str) -> list[str]:
    # In this group, every outgoing neighbor can reach the starting vertex.
    first = next(target for target in graph[start] if target in group)
    parents: dict[str, str] = {first: start}
    queue = deque([first])
    while queue:
        current = queue.popleft()
        for neighbor in graph[current]:
            if neighbor == start:
                path = [start, current]
                while parents[path[-1]] != start:
                    path.append(parents[path[-1]])
                path.append(start)
                return list(reversed(path))
            if neighbor in group and neighbor not in parents:
                parents[neighbor] = current
                queue.append(neighbor)
    raise AssertionError(
        "strongly connected group has no cycle through the selected member"
    )


def cycles(graph: dict[str, list[str]]) -> list[dict]:
    """Return every cyclic group with a closed path through its first member."""
    return [
        {"members": members, "cycle": closed_path(graph, set(members), members[0])}
        for members in strongly_connected(graph)
        if len(members) > 1
    ]


def level_numbers(
    graph: dict[str, list[str]],
    external: set[str] = frozenset(),
    undeclared: set[str] = frozenset(),
) -> tuple[dict[str, int], list[str], list[str], list[str]]:
    """Assign level numbers as in section 1.10.

    External nodes count as 0, a local leaf is 1 and every other node is one
    above its highest dependency. Nodes on a cycle, nodes of ``undeclared``
    policy and nodes that depend on either have no level number. Return the
    levels, the cyclic nodes, their dependents and the remaining nodes held
    back by an undeclared policy.
    """
    cyclic = set()
    for members in strongly_connected(graph):
        if len(members) > 1:
            cyclic.update(members)
    reverse: dict[str, list[str]] = {node: [] for node in graph}
    for source, targets in graph.items():
        for target in targets:
            reverse[target].append(source)

    def held_back(seeds: set[str]) -> set[str]:
        """Return the seeds and every node that depends on one of them."""
        blocked = set(seeds)
        pending = list(seeds)
        while pending:
            for dependent in reverse[pending.pop()]:
                if dependent not in blocked:
                    blocked.add(dependent)
                    pending.append(dependent)
        return blocked

    from_cycle = held_back(cyclic)
    from_undeclared = held_back(undeclared - external)
    blocked = from_cycle | from_undeclared

    levels = {}
    # A node is ready once every dependency that has a level number has one.
    degree = {
        node: sum(target not in blocked for target in targets)
        for node, targets in graph.items()
    }
    queue = deque(
        node for node in sorted(graph) if node not in blocked and not degree[node]
    )
    while queue:
        current = queue.popleft()
        if current in external:
            levels[current] = 0
        else:
            levels[current] = 1 + max(
                (levels[target] for target in graph[current] if target not in external),
                default=0,
            )
        for dependent in reverse[current]:
            if dependent not in blocked:
                degree[dependent] -= 1
                if not degree[dependent]:
                    queue.append(dependent)
    return (
        levels,
        sorted(cyclic),
        sorted(from_cycle - cyclic),
        sorted(from_undeclared - from_cycle),
    )


def project(edges: dict, key, keep=lambda *_: True) -> dict[tuple[str, str], dict]:
    """Collapse component edges whose aggregates differ; keep the source edges."""
    projected: dict[tuple[str, str], dict] = {}
    for source, target in sorted(edges):
        source_unit, target_unit = key(source), key(target)
        if source_unit is None or target_unit is None or source_unit == target_unit:
            continue
        if not keep(source_unit, target_unit):
            continue
        records = projected.setdefault((source_unit, target_unit), {})
        for evidence, record in edges[source, target].items():
            records[(*evidence, source, target)] = {
                **record,
                "components": [source, target],
            }
    return projected


@dataclass
class DependencyGraph:
    """Direct dependencies between the units of one aggregation level."""

    nodes: dict[str, dict]
    members: dict[str, set[str]]
    edges: dict[tuple[str, str], dict]
    external: set[str]
    graph: dict[str, list[str]] = field(init=False)

    def __post_init__(self):
        self.graph = adjacency(self.edges, self.nodes)


@dataclass
class ObservedGraph(DependencyGraph):
    """Active direct includes."""

    def report(self, basis: str) -> dict:
        levels, cyclic, dependents, _ = level_numbers(self.graph, self.external)
        return {
            "nodes": self.nodes,
            "edges": [
                {"source": source, "target": target, "includes": includes(records)}
                for (source, target), records in sorted(self.edges.items())
            ],
            "cycles": cycles(self.graph),
            "levels": {
                "basis": basis,
                "values": levels,
                "unlevelized": {"cycle": cyclic, "depends_on_cycle": dependents},
            },
        }


@dataclass
class AllowedGraph(DependencyGraph):
    """Declared direct dependencies; ``undeclared`` units state no policy."""

    undeclared: set[str] = field(default_factory=set)

    def report(self) -> dict:
        levels, cyclic, dependents, held = level_numbers(
            self.graph, self.external, self.undeclared
        )
        return {
            "nodes": self.nodes,
            "edges": [
                {"source": source, "target": target, "declaration": declaration}
                for (source, target), declaration in sorted(self.edges.items())
            ],
            "cycles": cycles(self.graph),
            "levels": {
                "basis": "declared",
                "values": levels,
                "unlevelized": {
                    "cycle": cyclic,
                    "depends_on_cycle": dependents,
                    "undeclared": sorted(self.undeclared),
                    "depends_on_undeclared": sorted(set(held) - self.undeclared),
                },
            },
        }


def membership(units: dict[str, str]) -> dict[str, set[str]]:
    """Return unit -> member components for a component -> unit map."""
    members: dict[str, set[str]] = {}
    for component, name in units.items():
        members.setdefault(name, set()).add(component)
    return members


def observed_graphs(
    config: Config, edges: dict, components: set[str]
) -> dict[str, ObservedGraph]:
    """Project the observed component edges onto the declared aggregates."""
    package = config.component_packages
    group = config.packages
    kind = config.release_units
    components = sorted(components)
    grouped = {
        component: name
        for component, name in package.items()
        if component in components and group[name]
    }
    unit = {
        component: group[name] or name
        for component, name in package.items()
        if component in components
    }

    # Section 1.10 treats what a third-party release unit provides as given.
    def given(unit_name: str) -> bool:
        return kind[unit_name] == "third_party"

    package_members, unit_members = membership(grouped), membership(unit)
    return {
        "component": ObservedGraph(
            nodes={
                component: {"package": package.get(component)}
                for component in components
            },
            members={component: {component} for component in components},
            edges=dict(edges),
            external={component for component, name in unit.items() if given(name)},
        ),
        # Packages are peers only within their package group (section 2.8).
        "package": ObservedGraph(
            nodes={name: {"group": group[name]} for name in sorted(package_members)},
            members=package_members,
            edges=project(
                edges, grouped.get, lambda first, second: group[first] == group[second]
            ),
            external={name for name in package_members if given(group[name])},
        ),
        "release_unit": ObservedGraph(
            nodes={
                name: {
                    "kind": kind[name],
                    "packages": sorted({package[component] for component in inside}),
                }
                for name, inside in sorted(unit_members.items())
            },
            members=unit_members,
            edges=project(edges, unit.get),
            external={name for name in unit_members if given(name)},
        ),
    }


def allowed_graphs(config: Config) -> dict[str, AllowedGraph]:
    """Build the declared dependency graph of each aggregation level.

    The nodes are the declared units whether or not they own managed files,
    so a declared cycle is found before any code realizes it. A third-party
    unit is given whatever its policy says.
    """
    package = config.component_packages
    group = config.packages
    kind = config.release_units
    policy = config.allowed
    components = sorted(config.components)
    grouped = {component: name for component, name in package.items() if group[name]}
    unit = {component: group[name] or name for component, name in package.items()}

    def given(unit_name: str) -> bool:
        return kind[unit_name] == "third_party"

    def graph(
        level: str, nodes: dict[str, dict], units: dict[str, str], external: set[str]
    ) -> AllowedGraph:
        edges = {
            (name, dependency.unit): {
                "field": dependency.field,
                "access": dependency.access(),
            }
            for name in nodes
            for dependency in policy.get((level, name), ())
        }
        inside = membership(units)
        return AllowedGraph(
            nodes,
            # A declared unit may own no component yet.
            {name: inside.get(name, set()) for name in nodes},
            edges,
            external,
            {name for name in nodes if (level, name) not in policy} - external,
        )

    units = sorted(kind)
    return {
        "component": graph(
            "component",
            {
                component: {"package": package.get(component)}
                for component in components
            },
            {component: component for component in components},
            {component for component in unit if given(unit[component])},
        ),
        "package": graph(
            "package",
            {name: {"group": home} for name, home in sorted(group.items()) if home},
            grouped,
            {name for name in grouped.values() if given(group[name])},
        ),
        "release_unit": graph(
            "release_unit",
            {
                name: {
                    "kind": kind[name],
                    "packages": sorted(
                        {
                            peer
                            for peer, home in group.items()
                            if home == name or peer == name
                        }
                    ),
                }
                for name in units
            },
            unit,
            {name for name in units if given(name)},
        ),
    }
