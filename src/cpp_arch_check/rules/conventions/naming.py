"""The naming rule: names of units and component files (sections 2.2.23, 2.4.6, 2.10, 2.12, 2.15).

Configuration-level checks read the registered files; the declaration checks
of the logical names live in ``declarations``.
"""

from collections import defaultdict
from pathlib import Path
import re

from ...inputs.conventions import (
    ConventionFacts,
    Conventions,
    file_point,
    join_names,
)
from ...reporting.coverage import RuleCoverage
from ...reporting.results import Results
from .declarations import check_declarations


def _config_point(config) -> dict:
    """Locate a configuration-level violation at the configuration file."""
    return {"file": str(config.config_file), "line": 1, "column": 1, "offset": 0}


def check_aggregate_names(
    config, conventions: Conventions, selected, results: Results
) -> None:
    """Check package group and package names against sections 2.10 and 2.13."""
    package_members: dict[str, set[str]] = defaultdict(set)
    unit_members: dict[str, set[str]] = defaultdict(set)
    for component in sorted(selected):
        package = config.component_packages.get(component)
        if package is not None:
            package_members[package].add(component)
            unit_members[config.packages[package] or package].add(component)
    groups = {group for group in config.packages.values() if group is not None}
    point = _config_point(config)

    for unit in sorted(unit_members):
        kind = config.release_units[unit]
        convention = conventions.kinds[kind]
        field = f"package_groups.{unit}" if unit in groups else f"packages.{unit}"
        if unit in groups:
            pattern, subject = convention.group_pattern, "Package group name"
        elif kind == "application":
            pattern, subject = (
                convention.application_pattern,
                "Application package name",
            )
        else:
            pattern, subject = convention.standalone_pattern, "Standalone package name"
        reserved = (
            unit not in groups
            and kind != "application"
            and convention.application_pattern is not None
            and convention.application_pattern.fullmatch(unit)
        )
        if reserved:
            results.finding(
                "naming",
                min(unit_members[unit]),
                point,
                f"Package name `{unit}` is reserved for application packages.",
                {"kind": "reserved_name", "field": field, "name": unit},
                [],
                unit,
            )
        elif pattern is not None and not pattern.fullmatch(unit):
            results.finding(
                "naming",
                min(unit_members[unit]),
                point,
                f"{subject} `{unit}` does not match the name pattern {pattern.pattern}.",
                {
                    "kind": "unit_name",
                    "field": field,
                    "name": unit,
                    "pattern": pattern.pattern,
                },
                [],
                unit,
            )

    for package in sorted(package_members):
        group = config.packages[package]
        if group is None:
            continue
        convention = conventions.kinds[config.release_units[group]]
        pattern = convention.package_matches(group)
        if pattern is None or pattern.fullmatch(package):
            continue
        results.finding(
            "naming",
            min(package_members[package]),
            point,
            f"Package name `{package}` in package group `{group}` does not match the "
            f"package name pattern {convention.package_pattern}.",
            {
                "kind": "package_name",
                "field": f"packages.{package}",
                "name": package,
                "group": group,
                "pattern": convention.package_pattern,
            },
            [],
            package,
        )


def _component_file_pattern(template: str, package: str) -> re.Pattern:
    """Compile a component-file template; ``{base}`` is the component base name."""
    parts = re.split(r"(\{package\}|\{base\})", template)
    pattern = "".join(
        re.escape(package)
        if part == "{package}"
        else "[a-z0-9_.]+"
        if part == "{base}"
        else re.escape(part)
        for part in parts
    )
    return re.compile(pattern)


def _paired(source: str, header: str) -> bool:
    # Section 2.2.12: partitioned sources keep the component name as a prefix.
    return source == header or source.startswith(header + ".")


def _check_pairing(config, component, convention, headers, sources, results: Results) -> None:
    def is_entry(file: Path) -> bool:
        suffix = convention.entry_suffix
        return suffix is not None and file.name.endswith(suffix)

    # Fragments extend a header; they are not component headers of their own.
    component_headers = sorted(
        file for file in headers if config.standalone(file)
    )
    roots = [file.stem for file in component_headers]
    # Section 2.13: an entry file need not share a component's root name.
    sources = [file for file in sources if not is_entry(file)]

    if convention.pairing != "strict":
        for file in sources:
            if not any(_paired(file.stem, root) for root in roots):
                results.finding(
                    "naming",
                    component,
                    file_point(file),
                    f"Source `{file.name}` has no header with the same root name in "
                    f"component `{component}`.",
                    {"kind": "source_pairing", "root": file.stem, "headers": roots},
                    [],
                    file.name,
                )
        return

    if len(component_headers) != 1:
        first = (
            component_headers[0]
            if component_headers
            else sources[0]
            if sources
            else headers[0]
        )
        count = len(component_headers)
        message = (
            f"Component `{component}` registers {count} headers; the strict convention "
            "allows exactly one."
            if count > 1
            else f"Component `{component}` registers no header; the strict convention "
            "requires exactly one."
        )
        results.finding(
            "naming",
            component,
            file_point(first),
            message,
            {
                "kind": "header_count",
                "headers": [str(file) for file in component_headers],
            },
            [],
        )
        return
    (header,) = component_headers
    root = header.stem
    if not any(file.stem == root for file in sources):
        results.finding(
            "naming",
            component,
            file_point(header),
            f"Component `{component}` has no source with the root name `{root}`.",
            {"kind": "source_pairing", "root": root, "headers": [root]},
            [],
        )
    for file in sources:
        if not _paired(file.stem, root):
            results.finding(
                "naming",
                component,
                file_point(file),
                f"Source `{file.name}` does not share the component root name `{root}`.",
                {"kind": "source_root", "root": file.stem, "component_root": root},
                [],
                file.name,
            )


def check_component_files(config, conventions, selected, results: Results) -> None:
    """Check component file roots against sections 2.2.11 to 2.2.13 and 2.4.6."""
    for component in sorted(selected):
        convention = conventions.of(component)
        headers = sorted(conventions.headers_of[component])
        sources = sorted(conventions.sources_of[component])
        package = config.component_packages.get(component)
        roots: dict[str, list[Path]] = defaultdict(list)
        for file in headers + sources:
            roots[file.stem].append(file)
        if package is None and (convention.package_prefix or convention.namespace):
            results.finding(
                "naming",
                component,
                _config_point(config),
                f"Component `{component}` declares no package; every component must "
                "reside within a package.",
                {"kind": "no_package", "field": f"components.{component}"},
                [],
                component,
            )
        if package is not None and convention.package_prefix:
            template = convention.component_file or "{package}_{base}"
            expected = _component_file_pattern(template, package)
            for root, files in sorted(roots.items()):
                if expected.fullmatch(root):
                    continue
                if template == "{package}_{base}":
                    message = (
                        f"File root `{root}` of component `{component}` must begin with "
                        f"its package name `{package}`, followed by an underscore, in "
                        "lowercase."
                    )
                else:
                    message = (
                        f"File root `{root}` of component `{component}` does not match "
                        f"the component file pattern `{template}`."
                    )
                results.finding(
                    "naming",
                    component,
                    file_point(files[0]),
                    message,
                    {
                        "kind": "package_prefix",
                        "root": root,
                        "package": package,
                        "pattern": template,
                        "files": [str(file) for file in files],
                    },
                    [],
                    root,
                )
        if convention.pairing != "off":
            _check_pairing(config, component, convention, headers, sources, results)


def check_file_names(config, conventions, selected, results: Results) -> None:
    """Check that file names are unique irrespective of directory (section 2.2.23)."""
    names: dict[str, dict[str, Path]] = defaultdict(dict)
    for kind in ("sources", "headers"):
        for file, owner in getattr(config, kind).items():
            if owner in selected and conventions.of(owner).unique_files:
                names[file.name][owner] = file
    for name, owners in sorted(names.items()):
        if len(owners) < 2:
            continue
        # Section 2.13: two application packages never share a program, so
        # their names only need to be distinct within one package; a library
        # name conflicts with every application package.
        libraries = {
            owner for owner in owners if conventions.kind(owner) != "application"
        }
        applications: dict[str, set[str]] = defaultdict(set)
        for owner in owners.keys() - libraries:
            applications[conventions.unit(owner)].add(owner)
        groups = ([libraries | owners.keys()] if libraries else []) + [
            group for group in applications.values() if len(group) > 1
        ]
        for group in sorted(groups, key=min):
            files = sorted(owners[owner] for owner in group)
            results.finding(
                "naming",
                min(group),
                file_point(files[0]),
                f"File name `{name}` is used by components {join_names(group)}.",
                {
                    "kind": "file_name",
                    "name": name,
                    "files": [
                        {"component": owner, "file": str(owners[owner])}
                        for owner in sorted(group)
                    ],
                },
                [],
                name,
            )


def check_naming(
    config,
    conventions: Conventions,
    facts: ConventionFacts,
    results: Results,
    coverage: RuleCoverage,
) -> None:
    coverage.sources.clear()
    coverage.headers = set(conventions.naming_headers)
    selected = config.checks["naming"]
    check_aggregate_names(config, conventions, selected, results)
    check_component_files(config, conventions, selected, results)
    check_file_names(config, conventions, selected, results)
    check_declarations(config, conventions, facts, results)
