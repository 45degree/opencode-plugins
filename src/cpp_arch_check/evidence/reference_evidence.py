"""Visibility at a reference point and the include paths that support it."""

from collections import defaultdict


def _location_key(location):
    return (*location.ptr_data, location.int_data)


def visible_declarations(candidates, at, position):
    """Keep source locations actually available when the reference occurs."""
    positions = {}
    for candidate in candidates:
        if candidate is None:
            continue
        point = position(candidate.location)
        if point and candidate.location <= at:
            positions[_location_key(candidate.location)] = (candidate.location, point)
    return positions.values()


def _include_chain(at, file, chains, order, directives, position):
    candidates = [
        chain for chain in chains[file] if order[_location_key(chain[0])] <= at
    ]
    if not candidates:
        return []
    chain = max(candidates, key=lambda item: order[_location_key(item[0])])
    evidence = []
    for include in chain:
        point = position(include)
        if point is None:
            evidence.append({"kind": "forced_include", "target": file})
            break
        directive = directives.get((point["file"], point["line"], file))
        if directive:
            point = {
                key: directive[key] for key in ("file", "line", "column", "offset")
            }
        evidence.append({**point, "target": file})
        file = point["file"]
    return list(reversed(evidence))


def order_evidence(includes, inheritance, references, chains, position):
    """Encode Clang locations as comparable orders and plain-data include paths."""
    points = {}
    for at, _ in [*includes, *inheritance]:
        points[_location_key(at)] = at
    for at, _, providers in references:
        points[_location_key(at)] = at
        points.update((_location_key(location), location) for location, _ in providers)
    for paths in chains.values():
        for path in paths:
            points[_location_key(path[0])] = path[0]
    order = {
        _location_key(point): index
        for index, point in enumerate(sorted(points.values()))
    }
    directives = {
        (edge["file"], edge["line"], edge["target"]): edge for _, edge in includes
    }
    for at, edge in [*includes, *inheritance]:
        edge["order"] = order[_location_key(at)]
    for at, use, providers in references:
        use["order"] = order[_location_key(at)]
        use["providers"] = [
            {
                **point,
                "include_chain": _include_chain(
                    order[_location_key(location)],
                    point["file"],
                    chains,
                    order,
                    directives,
                    position,
                ),
            }
            for location, point in providers
        ]


def has_visible_provider(use, files):
    return any(provider.get("file") in files for provider in use.get("providers", ()))


class ReferenceEvidence:
    """Query ordered include and provider facts without accessing Clang."""

    def __init__(self, facts, owners):
        self.owners = owners
        self.direct = defaultdict(dict)
        for include in facts["includes"]:
            if owner := owners.get(include["file"]):
                targets = self.direct[owner]
                order = include["order"]
                targets[include["target"]] = min(
                    order, targets.get(include["target"], order)
                )
        self.derived = defaultdict(list)
        for derived in facts["inheritance"]:
            for base in derived["bases"]:
                self.derived[base].append(derived)

    def directly_included(self, use, file):
        owner = self.owners[use["file"]]
        order = self.direct[owner].get(file, use["order"])
        return order < use["order"]

    def visible_derived_classes(self, use):
        return (
            derived
            for derived in self.derived[use["owner"]]
            if derived["order"] < use["order"]
        )
