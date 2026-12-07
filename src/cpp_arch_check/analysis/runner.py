"""Run the configured checks over one compilation database."""

from dataclasses import replace
from pathlib import Path

from ..inputs.compilation import load_commands
from ..inputs.config import Config, OutputConflict
from ..inputs.conventions import ConventionFacts, Conventions
from ..reporting.coverage import Coverage
from ..reporting.results import Results
from ..rules import procedural_interface, test_drivers
from ..rules.conventions.layout import check_application, check_layout
from ..rules.conventions.naming import check_naming
from ..rules.conventions.source_layout import LayoutTracker
from ..rules.dependencies import include_policy
from ..rules.dependencies.cycles import (
    check_aggregate_cycles,
    check_allowed_cycles,
    check_cycles,
    record_cycle_edges,
)
from ..rules.dependencies.graph import allowed_graphs, observed_graphs
from ..rules.entities.external_definitions import RULE as EXTERNAL_DEFINITIONS
from ..rules.entities.global_initialization import RULE as GLOBAL_INITIALIZATION
from ..rules.entities.global_initialization import GlobalInitializationCheck
from ..rules.headers.header_isolation import check_header_isolation, standalone_headers
from ..rules.headers.include_guards import IncludeGuardCheck
from ..rules.headers.own_header import check_own_header
from ..rules.headers.transitive_include import TransitiveIncludeCheck
from . import worker
from .cache import Store
from .cache import profile as cache_profile
from .entity_checks import EntityChecks
from .hints import HintFacts, report as hints_report
from .pipeline import Pipeline


# Production edges serve multiple checks and hints, but are recorded once.
_EDGE_CHECKS = {
    "component_cycles",
    "dependency_graph",
    "application",
    include_policy.RULE,
    test_drivers.RULE,
}


def run(config: Config, report: dict, jobs: int = 1, cache_dir=None) -> int:
    """Check the compilation database; `jobs` processes analyze the units.

    With `cache_dir`, analyses are reused from it while every file they
    entered keeps its size and modification time.
    """
    analyzer = worker.analyzer()
    report["clang_version"] = analyzer.version
    commands, invalid, excluded = load_commands(
        config, analyzer.resource_dir, analyzer.target
    )
    diagnostics = report["diagnostics"]
    diagnostics.extend(invalid)
    counts = report["translation_units"]
    counts["failed"] = len(invalid)
    # Entries sharing a command reuse its outcome.
    entry_counts = report["compilation"]["entries"]
    entry_counts.update(
        total=excluded
        + len(invalid)
        + sum(len(command.entries) for command in commands),
        invalid=len(invalid),
        excluded=excluded,
        reused=sum(len(command.entries) - 1 for command in commands),
    )

    checks = config.checks
    coverage = Coverage(config)
    owners = {
        str(path): component
        for path, component in (config.headers | config.sources).items()
    }
    hints = HintFacts(config) if config.hints else None
    entities = EntityChecks(
        config, owners, coverage, hints.entity_components if hints is not None else ()
    )
    transitive = (
        TransitiveIncludeCheck(config, owners, coverage["transitive_include"])
        if checks.get("transitive_include")
        else None
    )
    global_init = (
        GlobalInitializationCheck(config, owners, coverage[GLOBAL_INITIALIZATION])
        if GLOBAL_INITIALIZATION in checks
        else None
    )
    guards = (
        IncludeGuardCheck(config, coverage["include_guards"])
        if "include_guards" in checks
        else None
    )
    clients = sorted(entities.clients | (transitive.clients if transitive else set()))
    headers = (
        config.headers
        if clients or entities.use_files or (hints and hints.needs_headers)
        else ()
    )
    need_edges = bool(_EDGE_CHECKS & checks.keys()) or (
        hints is not None and hints.needs_edges
    )
    conventions = Conventions(config)
    naming_headers = set(map(str, conventions.naming_headers))
    convention_facts = ConventionFacts()
    layout = LayoutTracker(config)
    results = Results()
    if "own_header_first" in checks:
        coverage["own_header_first"].sources = set(config.own_headers)
        coverage["own_header_first"].headers.clear()
    compiled, observed = set(), set()
    analyzed, entered = [], []
    # Only the headers a virtual client may parse are kept from the files a
    # unit entered; the virtual parses that follow ask for no other.
    isolation = (
        {str(header) for header in standalone_headers(config)}
        if "header_isolation" in checks
        else frozenset()
    )
    interfaces = (
        {
            str(header)
            for header in procedural_interface.c_headers(
                config, procedural_interface.selected(config)
            )
        }
        if procedural_interface.RULE in checks
        else frozenset()
    )
    # What every translation unit is analyzed for, in this process or a worker.
    request = worker.Request(
        config=config,
        owners=owners,
        external_definitions=EXTERNAL_DEFINITIONS in checks,
        headers=frozenset(map(str, headers)),
        clients=frozenset(clients),
        layout_files=frozenset(map(str, layout.layout_files)),
        roles=entities.roles,
        records=entities.records,
        use_files=frozenset(map(str, entities.use_files)),
        global_objects=global_init is not None,
        pragma_files=global_init.pragma_files if global_init else frozenset(),
        naming=frozenset(naming_headers),
        entry=conventions.entry,
        reference_files=frozenset(map(str, hints.reference_files))
        if hints
        else frozenset(),
        literal_files=frozenset(map(str, hints.literal_files))
        if hints
        else frozenset(),
        first_include="header_isolation" in checks,
    )
    store = None
    if cache_dir is not None:
        store = Store(
            cache_dir,
            cache_profile(config, replace(request, config=None, owners=None), analyzer),
        )
    with Pipeline(jobs, store) as pipeline:
        for command, analysis in pipeline.analyses(commands, request):
            try:
                if analysis.error is not None:
                    raise ValueError(analysis.error)
                facts = analysis.facts
                diagnostics.extend(
                    {
                        **item,
                        "code": "clang_diagnostic",
                        "compile_entries": command.entries,
                        "translation_unit": str(command.source),
                    }
                    for item in facts["diagnostics"]
                )
                files = {Path(file) for file in facts.get("observed", ())}
                if config.output in files:
                    raise OutputConflict(
                        "output conflicts with a file entered by the preprocessor"
                    )
                if procedural_interface.RULE in checks:
                    # A failed C client can still lend the context to check its header.
                    entered.append(
                        (
                            command,
                            [name for name in facts.get("observed", ()) if name in interfaces],
                        )
                    )
                if not facts["ok"]:
                    raise ValueError(
                        "Clang did not successfully parse the translation unit."
                    )
                if Path(facts["main_file"]) != command.source:
                    raise ValueError(
                        "Compiler input does not match the database file: "
                        f"{facts['main_file']}"
                    )
                compiled.add(command.source)
                observed.update(files)
                if "header_isolation" in checks:
                    analyzed.append(
                        (
                            command,
                            [
                                name
                                for name in facts.get("observed", ())
                                if name in isolation
                            ],
                            analysis.first_include,
                        )
                    )
                counts["analyzed"] += 1
                entry_counts["analyzed"] += len(command.entries)
                if hints is not None:
                    hints.observe(facts, command.entries)
            except OutputConflict:
                raise
            except (OSError, ValueError, RuntimeError) as error:
                counts["failed"] += 1
                entry_counts["failed"] += len(command.entries)
                diagnostics.append(
                    {
                        "code": "analysis_failed",
                        "file": str(command.source),
                        "compile_entries": command.entries,
                        "message": str(error),
                    }
                )
                continue

            check_own_header(config, facts, command.source, command.entries, results)
            convention_facts.observe(facts, command.entries)
            if guards is not None:
                guards.observe(facts, command.entries, results)
            if need_edges:
                record_cycle_edges(owners, facts, command.entries, results)
            if test_drivers.RULE in checks:
                test_drivers.record_edges(config, facts, command.entries, results)
            if procedural_interface.RULE in checks:
                procedural_interface.record_includes(
                    config, owners, facts, command.entries, results
                )
            if transitive is not None:
                transitive.observe(facts, command.entries, results)
            entities.observe_private_access(facts, command.entries, results)
            if global_init is not None:
                diagnostics.extend(global_init.observe(command, facts, files, results))
            layout.run(facts, command.entries, results)
            diagnostics.extend(entities.observe(command, analysis, results))
            del facts, analysis

        if transitive is not None:
            diagnostics.extend(transitive.finish())
        diagnostics.extend(layout.finish())
        for rule in layout.incomplete:
            coverage[rule].incomplete = True
        if "component_cycles" in checks:
            check_cycles(config, owners, results, coverage["component_cycles"])
        if "naming" in checks:
            check_naming(config, conventions, convention_facts, results, coverage["naming"])
        if "directory_layout" in checks:
            check_layout(config, conventions, results, coverage["directory_layout"])
        if "application" in checks:
            check_application(
                config, conventions, convention_facts, results, coverage["application"]
            )
        entities.finish(results, diagnostics)
        if hints is not None:
            report["hints"] = hints_report(
                config, results, entities.index, hints, compiled, observed
            )
        # Release entity snapshots before checking virtual header clients.
        del entities

        graphs = allowed = None
        if "dependency_graph" in checks:
            coverage["dependency_graph"].sources = set(config.sources)
            coverage["dependency_graph"].headers = set(config.headers)
            graphs = observed_graphs(config, results.edges, set(owners.values()))
            check_aggregate_cycles(config, graphs, results)
            allowed = allowed_graphs(config)
            check_allowed_cycles(config, allowed, results)
        if include_policy.RULE in checks:
            gaps = include_policy.check_include_policy(config, results.edges, results)
            coverage[include_policy.RULE].incomplete = bool(gaps)
            diagnostics.extend(gaps)
        if test_drivers.RULE in checks:
            report["test_drivers"], gaps = test_drivers.check(
                config, results, compiled, observed, coverage[test_drivers.RULE]
            )
            diagnostics.extend(gaps)
        if "header_isolation" in checks:
            diagnostics.extend(
                check_header_isolation(
                    config,
                    pipeline.parse,
                    analyzed,
                    results,
                    coverage["header_isolation"],
                )
            )
        if procedural_interface.RULE in checks:
            diagnostics.extend(
                procedural_interface.check(
                    config,
                    pipeline.parse,
                    entered,
                    observed,
                    results,
                    coverage[procedural_interface.RULE],
                )
            )
        if pipeline.store is not None:
            report["compilation"]["cache"] = pipeline.report()
        guard_gaps = guards.finish(results) if guards is not None else ()
        report["findings"] = results.ordered_findings()
        diagnostics.extend(guard_gaps)
        if global_init is not None:
            diagnostics.extend(global_init.finish())
        complete = coverage.finish(compiled, observed, report, counts["failed"])
        if graphs is not None:
            # Incomplete levels rest only on the observed edges.
            basis = (
                "complete"
                if report["checks"]["dependency_graph"]["complete"]
                else "observed_edges"
            )
            report["dependencies"] = {
                "observed": {level: graph.report(basis) for level, graph in graphs.items()},
                "allowed": {level: graph.report() for level, graph in allowed.items()},
            }
        if not complete or counts["failed"]:
            report["status"] = "incomplete"
            return 2
        if report["findings"]:
            report["status"] = "violations"
            return 1
        report["status"] = "passed"
        return 0
