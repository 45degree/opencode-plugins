"""Logical naming of header declarations and macros (sections 2.2.23 and 2.4)."""

from collections import defaultdict
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from ...inputs.conventions import Convention, ConventionFacts, Conventions, join_names
from ...reporting.results import Results, location

# Section 2.4.8 exempts free operators and operator-like aspect functions.
_ASPECT_FUNCTIONS = frozenset({"begin", "end", "swap"})


def _qualified(record: dict) -> str:
    return "::".join([*record["namespaces"], record["name"]])


def _by_line(records) -> list[dict]:
    return sorted(
        records, key=lambda record: (record["line"], record["column"], record["name"])
    )


def _report_shared(
    results: Results,
    conventions: Conventions,
    kind: str,
    subject: str,
    symbol: str,
    owners: dict,
) -> None:
    """Report one logical or macro name that several components define.

    Section 2.13: two application packages never share a program, so a name
    may repeat across them.
    """
    if all(conventions.kind(owner) == "application" for owner in owners) and len(
        {conventions.unit(owner) for owner in owners}
    ) == len(owners):
        return
    ordered = [owners[name] for name in sorted(owners)]
    results.finding(
        "naming",
        min(owners),
        location(ordered[0]),
        f"{subject} `{symbol}` is defined in components {join_names(owners)}.",
        {
            "kind": kind,
            "symbol": symbol,
            "definitions": [
                {
                    "component": owner,
                    **{key: owners[owner][key] for key in ("file", "line", "column")},
                }
                for owner in sorted(owners)
            ],
        },
        sorted({entry for record in ordered for entry in record["compile_entries"]}),
        symbol,
    )


@dataclass
class _Header:
    """What the checks of one header's declarations depend on."""

    path: Path
    component: str
    convention: Convention
    package: str | None
    reported: set = field(default_factory=set)

    def once(self, kind: str, symbol: str) -> bool:
        """Return whether a ``kind`` violation about ``symbol`` is unreported."""
        if (kind, symbol) in self.reported:
            return False
        self.reported.add((kind, symbol))
        return True

    @property
    def base(self) -> str | None:
        """The base name after the package prefix (section 2.4.8)."""
        root = self.path.stem
        if self.package and root.startswith(f"{self.package}_"):
            return root[len(self.package) + 1 :]
        return None

    @property
    def namespace_prefix(self) -> list[str]:
        enterprise = self.convention.enterprise_namespace
        return [enterprise] if enterprise else []


def _check_entity(header: _Header, record: dict, results: Results) -> tuple | None:
    """Check one declaration; return its identity when it is a definition."""
    qualified, chain = _qualified(record), record["namespaces"]
    package, convention = header.package, header.convention
    entries = sorted(record["compile_entries"])
    # Sections 2.4.6 and 2.4.7: every entity nests in the package namespace,
    # which nests in the enterprise namespace.
    prefix = header.namespace_prefix
    nested = package is not None and any(
        chain[:index] == prefix and chain[index] == package
        for index in range(len(chain))
    )
    if (
        convention.namespace
        and package is not None
        and not nested
        and header.once("namespace", qualified)
    ):
        expected = "::".join([*prefix, package])
        # Without a configured enterprise namespace the package namespace
        # sits at global scope.
        enclosing = not prefix and package in chain and chain.index(package) > 0
        message = (
            f"Entity `{qualified}` nests the package namespace `{package}` in "
            f"{join_names(chain[: chain.index(package)])}; declare the enterprise "
            "namespace in conventions.enterprise_namespace to permit it."
            if enclosing
            else f"Entity `{qualified}` must be nested in the package namespace `{expected}`."
        )
        results.finding(
            "naming",
            header.component,
            location(record),
            message,
            {
                "kind": "namespace",
                "symbol": qualified,
                "namespaces": chain,
                "expected": expected,
            },
            entries,
            qualified,
        )
    # Section 2.4.8: constructs at package-namespace scope carry the component
    # base name; a tag that is only declared is not this component's own.
    direct = nested and chain[-1] == package
    own = record["definition"] or not record["tag"]
    exempt = (
        record["name"].startswith("operator") or record["name"] in _ASPECT_FUNCTIONS
    )
    if (
        (convention.entity_prefix or convention.entity_pattern is not None)
        and direct
        and own
        and not exempt
        and header.base is not None
    ):
        if convention.entity_pattern is not None:
            pattern = convention.entity_pattern.replace("{base}", header.base)
            matches = fnmatchcase(record["name"].lower(), pattern.lower())
            message = (
                f"Entity `{qualified}` must match the configured entity pattern "
                f"`{convention.entity_pattern}`."
            )
        else:
            matches = record["name"].lower().startswith(header.base.lower())
            message = (
                f"Entity `{qualified}` must begin with the base name `{header.base}` of "
                f"its component file `{header.path.name}`."
            )
        if not matches and header.once("entity_prefix", qualified):
            results.finding(
                "naming",
                header.component,
                location(record),
                message,
                {
                    "kind": "entity_prefix",
                    "symbol": qualified,
                    "base": header.base,
                    **(
                        {"pattern": convention.entity_pattern}
                        if convention.entity_pattern is not None
                        else {}
                    ),
                    "file": str(header.path),
                },
                entries,
                qualified,
            )
    if convention.unique_names and record["definition"]:
        # Signatures tell overloads apart; other entities share one name.
        return qualified, record["usr"]
    return None


def _check_macro(header: _Header, record: dict, results: Results) -> str | None:
    """Check one macro definition; return its name for the uniqueness rule."""
    name = record["name"]
    exempt = any(name.startswith(item) for item in header.convention.macro_exempt)
    if (
        (header.convention.macro_prefix or header.convention.macro_pattern is not None)
        and header.base is not None
        and not exempt
    ):
        root = header.path.stem.upper()
        if header.convention.macro_pattern is not None:
            pattern = (
                header.convention.macro_pattern.replace("{component_upper}", root)
                .replace("{package_upper}", (header.package or "").upper())
                .replace("{base_upper}", header.base.upper())
            )
            matches = (
                fnmatchcase(name, pattern)
                if any(character in pattern for character in "*?[")
                else name.startswith(pattern)
            )
            message = (
                f"Macro `{name}` must match the configured macro pattern "
                f"`{header.convention.macro_pattern}`."
            )
        else:
            matches = name.startswith(root)
            message = (
                f"Macro `{name}` must begin with the uppercased component root name "
                f"`{root}`."
            )
        if not matches and header.once("macro_prefix", name):
            results.finding(
                "naming",
                header.component,
                location(record),
                message,
                {
                    "kind": "macro_prefix",
                    "symbol": name,
                    "root": root,
                    **(
                        {"pattern": header.convention.macro_pattern}
                        if header.convention.macro_pattern is not None
                        else {}
                    ),
                    "file": str(header.path),
                },
                sorted(record["compile_entries"]),
                name,
            )
    return name if header.convention.unique_names else None


def check_declarations(
    config, conventions: Conventions, evidence: ConventionFacts, results: Results
) -> None:
    """Check header declarations and macros against sections 2.2.23 and 2.4."""
    selected = config.checks["naming"]
    entities: dict[str, list[dict]] = defaultdict(list)
    macros: dict[str, list[dict]] = defaultdict(list)
    for record in evidence.entities.values():
        entities[record["file"]].append(record)
    for record in evidence.macros.values():
        macros[record["file"]].append(record)
    definitions: dict[tuple, dict[str, dict]] = defaultdict(dict)
    macro_definitions: dict[str, dict[str, dict]] = defaultdict(dict)

    for file in sorted(entities.keys() | macros.keys()):
        component = config.headers.get(Path(file))
        if component not in selected:
            continue
        header = _Header(
            Path(file),
            component,
            conventions.of(component),
            config.component_packages.get(component),
        )
        for record in _by_line(entities[file]):
            if identity := _check_entity(header, record, results):
                definitions[identity].setdefault(component, record)
        for record in _by_line(macros[file]):
            if name := _check_macro(header, record, results):
                macro_definitions[name].setdefault(component, record)

    for (qualified, _), owners in sorted(definitions.items()):
        if len(owners) > 1:
            _report_shared(
                results, conventions, "symbol_name", "Logical entity", qualified, owners
            )
    for name, owners in sorted(macro_definitions.items()):
        if len(owners) > 1:
            _report_shared(results, conventions, "macro_name", "Macro", name, owners)
