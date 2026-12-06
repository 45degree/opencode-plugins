"""The analysis of one translation unit, in the main process or a worker one.

Everything an analysis returns is plain data: the rules observe translation
units in the main process, where the results of the whole run accumulate.
Two steps need the live AST of a unit beyond its facts, so they run here.
The declarations of managed files are copied into snapshots, and the findings
of ``external_definition_declared`` are decided and recorded in call order.
"""

from dataclasses import dataclass, field

from ..evidence.clang_backend import Analyzer
from ..evidence.entity_index import Friend, Observation, snapshots
from ..reporting.results import Findings
from ..rules.entities import external_definitions
from ..rules.headers.header_isolation import parse_header


# Failures the run reports for the translation unit.  Any other exception is
# a defect and stops the run in the process that hit it.
_REPORTED = (OSError, ValueError, RuntimeError)

_ANALYZER: Analyzer | None = None


def analyzer() -> Analyzer:
    """The analyzer of this process, created on first use."""
    global _ANALYZER
    if _ANALYZER is None:
        _ANALYZER = Analyzer()
    return _ANALYZER


@dataclass(frozen=True)
class Request:
    """What every translation unit of a run is analyzed for.

    The fields are the arguments :meth:`Analyzer.analyze` takes after the
    command; file sets are spelled as resolved paths.  ``owners`` maps every
    managed file to its component.  ``external_definitions`` tells whether the
    findings of that rule are decided beside the AST.
    """

    config: object
    owners: dict[str, str]
    external_definitions: bool
    headers: frozenset[str]
    clients: frozenset[str]
    layout_files: frozenset[str]
    roles: dict[str, str]
    records: bool
    use_files: frozenset[str]
    global_objects: bool
    pragma_files: frozenset[str]
    naming: frozenset[str]
    entry: bool
    reference_files: frozenset[str]
    literal_files: frozenset[str]


@dataclass
class Analysis:
    """What one translation unit showed, or why it could not be analyzed."""

    # None when `error` holds the message of the exception the analysis raised.
    facts: dict | None = None
    error: str | None = None
    # Declarations and friend grants the unit shows in managed files.
    observations: list[Observation] = field(default_factory=list)
    friends: list[Friend] = field(default_factory=list)
    # Decisions of external_definition_declared, made beside the AST.
    findings: Findings = field(default_factory=Findings)
    gaps: list[dict] = field(default_factory=list)


def analyze(task) -> Analysis:
    """Analyze one command; the worker of the serial and the parallel path."""
    command, request = task
    config = request.config
    try:
        facts = analyzer().analyze(
            command.directory,
            command.arguments,
            request.headers,
            request.clients,
            command.source in config.own_headers,
            request.layout_files,
            request.roles,
            records=request.records,
            use_files=request.use_files,
            global_objects=request.global_objects,
            pragma_files=request.pragma_files,
            naming=request.naming,
            entry=request.entry,
            reference_files=request.reference_files,
            literal_files=request.literal_files,
        )
    except _REPORTED as error:
        return Analysis(error=str(error))
    analysis = Analysis(facts=facts)
    entity_facts = facts.get("entities")
    if entity_facts is not None:
        analysis.observations, analysis.friends = snapshots(
            command, entity_facts, request.owners
        )
        if request.external_definitions:
            analysis.gaps = external_definitions.check(
                config, facts, command.entries, analysis.findings
            )
        # The snapshots are what the index keeps.  Without the entity facts
        # nothing refers to the AST, and leaving this function releases it.
        del facts["entities"]
    return analysis


def virtual_unit(task) -> tuple[dict | None, str | None]:
    """Parse a header as the only include of a virtual translation unit.

    ``task`` is the context, the arguments and the header, as
    :func:`cpp_arch_check.rules.headers.header_isolation.parse_header` takes
    them.  The facts of the unit come back with no error, or ``None`` and the
    message of the ``ValueError`` the parse raised.
    """
    context, arguments, header = task
    try:
        return parse_header(analyzer(), context, arguments, header), None
    except ValueError as error:
        return None, str(error)
