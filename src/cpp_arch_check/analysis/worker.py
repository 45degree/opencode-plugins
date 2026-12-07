"""The analysis of one translation unit, in the main process or a worker one.

Everything an analysis returns is plain data, encoded as deflated JSON
whether or not it crosses a process boundary: the rules observe translation
units in the main process, and the cache keeps the same bytes.  Two steps
need the live AST of a unit beyond its facts, so they run here.  The
declarations of managed files are copied into snapshots, and the findings
of ``external_definition_declared`` are decided and recorded in call order.
"""

from dataclasses import asdict, dataclass, field
import gc
import multiprocessing
import os
import time

from .. import tune_collector
from ..evidence.clang_backend import Analyzer
from ..evidence.entity_index import Friend, Observation, Site, snapshots
from ..reporting.results import Findings
from ..rules.entities import external_definitions
from ..rules.headers.header_isolation import parse_header
from . import cache


# Failures the run reports for the translation unit.  Any other exception is
# a defect and stops the run in the process that hit it.
_REPORTED = (OSError, ValueError, RuntimeError)

_ANALYZER: Analyzer | None = None
_STARTED: float | None = None


def analyzer() -> Analyzer:
    """The analyzer of this process, created on first use."""
    global _ANALYZER
    if _ANALYZER is None:
        _ANALYZER = Analyzer()
    return _ANALYZER


def _prepare() -> float:
    """Prepare this process for its first analysis; tell when that was.

    A file modified after that moment may have been read by an analysis
    before or after the change, so no analysis that entered it is cached.
    """
    global _STARTED
    if _STARTED is None:
        tune_collector()
        _STARTED = time.time()
    return _STARTED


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
    # Whether the facts tell which header the unit includes before all else.
    first_include: bool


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
    # Whether the cache supplied the analysis instead of a parse.
    reused: bool = False
    # The header the unit includes before anything else, when its first token
    # is that include; None otherwise and when the unit was not analyzed.
    first_include: str | None = None

    def encode(self) -> bytes:
        """The analysis as deflated JSON, plain data only."""
        return cache.dumps(
            {
                "facts": self.facts,
                "observations": [
                    [asdict(item.site), item.usr, item.first]
                    for item in self.observations
                ],
                "friends": [asdict(item) for item in self.friends],
                "findings": self.findings.calls,
                "gaps": self.gaps,
                "error": self.error,
                "first_include": self.first_include,
            }
        )

    @classmethod
    def decode(cls, data: bytes, reused: bool = False) -> "Analysis":
        """The analysis a worker encoded, supplied by the cache when `reused`."""
        structure = cache.loads(data)
        return cls(
            facts=structure["facts"],
            error=structure["error"],
            observations=[
                Observation(Site(**site), usr, first)
                for site, usr, first in structure["observations"]
            ],
            friends=[Friend(**friend) for friend in structure["friends"]],
            findings=Findings(structure["findings"]),
            gaps=structure["gaps"],
            reused=reused,
            first_include=structure.get("first_include"),
        )


def _analyze(command, request: Request) -> Analysis:
    """Parse the command and decide what needs its AST."""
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
            first_include=request.first_include,
        )
    except _REPORTED as error:
        return Analysis(error=str(error))
    analysis = Analysis(facts=facts, first_include=facts.pop("first_include", None))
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


def analyze(task) -> tuple[bytes, bool]:
    """Analyze one command; the worker of the serial and the parallel path.

    ``task`` holds the command, what it is analyzed for, the cache and the
    key of its record, the last two ``None`` without a cache.  Returns the
    analysis encoded, and whether the cache supplied it instead of a parse.
    """
    command, request, store, key = task
    body = store.load(key) if store is not None else None
    if body is not None:
        return body, True
    started = _prepare()
    analysis = _analyze(command, request)
    body = analysis.encode()
    # Only a unit that parsed is kept, and only when none of the files it
    # entered changed since this process started.
    if (
        store is not None
        and analysis.error is None
        and analysis.facts["ok"]
        and (files := cache.stamps(analysis.facts["observed"], started)) is not None
    ):
        store.store(key, body, files)
    del analysis
    if multiprocessing.parent_process() is not None:
        # A worker process analyses hundreds of units and keeps nothing between
        # them: what this one left behind goes now, not at the next count.
        gc.collect()
    return body, False


def virtual_unit(task) -> tuple[bytes, bool]:
    """Parse a header as the only include of a virtual translation unit.

    ``task`` holds the context, the arguments and the header, as
    :func:`cpp_arch_check.rules.headers.header_isolation.parse_header` takes
    them, then the cache and the key of its record.  Returns the facts of the
    unit with no error, or ``None`` and the message of the ``ValueError`` the
    parse raised, encoded; and whether the cache supplied them.
    """
    (context, arguments, header), store, key = task
    body = store.load(key) if store is not None else None
    if body is not None:
        return body, True
    started = _prepare()
    try:
        facts, error = parse_header(analyzer(), context, arguments, header), None
    except ValueError as failure:
        facts, error = None, str(failure)
    body = cache.dumps({"facts": facts, "error": error})
    if (
        store is not None
        and facts is not None
        and (files := cache.stamps(_entered(facts, context), started)) is not None
    ):
        store.store(key, body, files)
    return body, False


def _entered(facts: dict, context) -> list[str]:
    """The files a virtual unit entered, without its own in-memory file."""
    virtual = os.path.realpath(context.virtual)
    return [name for name in facts["observed"] if name != virtual]
