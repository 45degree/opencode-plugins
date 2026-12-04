"""The ``directory_layout`` and ``application`` rules.

``directory_layout`` (section 2.8.1) checks where component files live;
``application`` (section 2.13) checks entry files and keeps application
packages private. Both read the configuration; the application rule also
reads the observed include edges and the entry functions that the backend
found in compiled sources.
"""

from collections import defaultdict
from pathlib import Path

from ...inputs.conventions import ConventionFacts, Conventions, file_point
from ...reporting.coverage import RuleCoverage
from ...reporting.results import Results
from ..dependencies.graph import includes


def _relative(path: Path, root: Path) -> str:
    """POSIX spelling below the root; other paths keep the platform spelling."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def check_layout(
    config, conventions: Conventions, results: Results, coverage: RuleCoverage
) -> None:
    """Check that component files reside in their package directory (section 2.8.1)."""
    coverage.sources.clear()
    coverage.headers.clear()
    for component in sorted(config.checks["directory_layout"]):
        convention = conventions.of(component)
        package = config.component_packages.get(component)
        if convention.directory is None or package is None:
            continue
        parts = convention.directory_parts(package, config.packages[package])
        by_directory: dict[Path, list[Path]] = defaultdict(list)
        for file in (
            conventions.headers_of[component] + conventions.sources_of[component]
        ):
            by_directory[file.parent].append(file)
        for directory, files in sorted(by_directory.items()):
            if directory.parts[-len(parts) :] == parts:
                continue
            files.sort()
            results.finding(
                "directory_layout",
                component,
                file_point(files[0]),
                f"Component `{component}` files reside in "
                f"`{_relative(directory, config.root)}`; package `{package}` "
                f"requires a directory ending with `{'/'.join(parts)}`.",
                {
                    "kind": "directory",
                    "directory": str(directory),
                    "expected": "/".join(parts),
                    "pattern": convention.directory,
                    "package": package,
                    "files": [str(file) for file in files],
                },
                [],
                str(directory),
            )


def _entry_files_outside_applications(config, conventions, results: Results) -> None:
    """Section 2.13: entry files live in application packages only."""
    for component in sorted(config.checks["application"]):
        convention = conventions.of(component)
        kind = conventions.kind(component)
        if convention.entry_suffix is None or kind == "application":
            continue
        for file in conventions.sources_of[component]:
            if file.name.endswith(convention.entry_suffix):
                results.finding(
                    "application",
                    component,
                    file_point(file),
                    f"Entry file `{file.name}` belongs to package "
                    f"`{conventions.unit(component)}` of kind {kind}, not to an "
                    "application package.",
                    {
                        "kind": "entry_location",
                        "unit": conventions.unit(component),
                        "unit_kind": kind,
                    },
                    [],
                    file.name,
                )


def _check_entry_function(
    config, conventions, main_file: str, main: dict, results: Results
) -> None:
    """Section 2.13: ``main`` lives in an entry file and an entry file holds ``main``."""
    component = config.sources.get(Path(main_file))
    if component not in config.checks["application"]:
        return
    kind = conventions.kind(component)
    own_suffix = conventions.of(component).entry_suffix
    is_entry = own_suffix is not None and Path(main_file).name.endswith(own_suffix)
    suffix = conventions.kinds["application"].entry_suffix
    if main["definition"] is not None and not is_entry:
        # An entry file outside an application package is reported above.
        results.finding(
            "application",
            component,
            main["definition"],
            f"Function `main` is defined in `{Path(main_file).name}`, which is not an "
            f"application entry file (`{suffix}` in an application package).",
            _entry_evidence(main, main_file, suffix, component, conventions, kind),
            sorted(main["compile_entries"]),
            Path(main_file).name,
        )
    elif main["definition"] is None and is_entry and kind == "application":
        results.finding(
            "application",
            component,
            file_point(Path(main_file)),
            f"Entry file `{Path(main_file).name}` defines no `main` routine.",
            _entry_evidence(main, main_file, suffix, component, conventions, kind),
            sorted(main["compile_entries"]),
            Path(main_file).name,
        )


def _entry_evidence(main, main_file, suffix, component, conventions, kind) -> dict:
    return {
        "kind": "entry_function",
        "definition": main["definition"],
        "translation_unit": main_file,
        "entry_suffix": suffix,
        "unit": conventions.unit(component),
        "unit_kind": kind,
    }


def _check_application_privacy(config, conventions, results: Results) -> None:
    """Section 2.13: nothing outside an application package may depend on it."""
    applications = {
        conventions.unit(component)
        for component in config.checks["application"]
        if conventions.kind(component) == "application"
    }
    for (source, target), records in sorted(results.edges.items()):
        unit = conventions.unit(target)
        if unit not in applications or conventions.unit(source) == unit:
            continue
        evidence = includes(records)
        results.finding(
            "application",
            source,
            evidence[0]["location"],
            f"Component `{source}` directly includes "
            f"`{Path(evidence[0]['target']).name}` of the application package `{unit}`, "
            "which no other unit may depend on.",
            {"kind": "application_dependency", "unit": unit, "includes": evidence},
            sorted({entry for edge in evidence for entry in edge["compile_entries"]}),
            unit,
        )


def check_application(
    config,
    conventions: Conventions,
    evidence: ConventionFacts,
    results: Results,
    coverage: RuleCoverage,
) -> None:
    """Check application entry files and the privacy of application packages (section 2.13)."""
    # An incoming include or a misplaced entry can occur in any managed file.
    coverage.sources = set(config.sources)
    coverage.headers = set(config.headers)
    _entry_files_outside_applications(config, conventions, results)
    for main_file, main in sorted(evidence.mains.items()):
        _check_entry_function(config, conventions, main_file, main, results)
    _check_application_privacy(config, conventions, results)
