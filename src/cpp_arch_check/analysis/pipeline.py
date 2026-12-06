"""Hand analyses to worker processes and their results back in task order.

The rules observe translation units in the order of the compilation database,
and findings merge their evidence in that order.  A parallel run keeps the
order, so ``--jobs N`` writes the report of the serial one.  With a cache,
every analysis is looked up before it is parsed, in a worker or in this
process.
"""

from collections import deque
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
import multiprocessing

from . import cache, worker
from .worker import Analysis


class WorkerCrashed(RuntimeError):
    """A worker process ended before it could return a result."""


_DONE = object()


class Pipeline:
    """Runs analyses in `jobs` processes; one job runs them in this process.

    ``store`` is the cache of the run, or ``None`` without one.  ``reuse``
    counts the analyses of each kind: how many the cache supplied and how
    many were parsed.
    """

    def __init__(self, jobs: int, store=None):
        if jobs < 1:
            raise ValueError("jobs must be at least 1")
        self.jobs = jobs
        self.store = store
        self.reuse = {"units": [0, 0], "headers": [0, 0]}
        self._executor: ProcessPoolExecutor | None = None
        # Analyses in flight beyond the workers themselves.  Results wait as
        # deflated bytes until the rules have consumed the earlier ones; two
        # per worker keep every worker busy behind a slow analysis without
        # holding much memory.
        self._depth = jobs * 3

    def __enter__(self) -> "Pipeline":
        if self.store is not None:
            self.store.open()
        if self.jobs > 1:
            # Spawned workers start the same way on every platform, and none
            # of them inherits the analyzer the main process loaded.
            self._executor = ProcessPoolExecutor(
                self.jobs, mp_context=multiprocessing.get_context("spawn")
            )
        return self

    def __exit__(self, kind, value, trace) -> bool:
        if self.store is not None and kind is None:
            self.store.close()
        executor, self._executor = self._executor, None
        if executor is not None:
            # After a failure or an interrupt, analyses not started yet are dropped.
            executor.shutdown(wait=kind is None, cancel_futures=kind is not None)
        return False

    def run(self, function, tasks):
        """Yield (task, what `function` returned for it), in the order of `tasks`."""
        tasks = iter(tasks)
        executor = self._executor
        if executor is None:
            for task in tasks:
                yield task, function(task)
            return
        # Local to this stream: the header parses of one run interleave two.
        pending, order = [], deque()
        while True:
            try:
                while len(pending) < self._depth:
                    task = next(tasks, _DONE)
                    if task is _DONE:
                        break
                    order.append(task)
                    pending.append(executor.submit(function, task))
                if not pending:
                    return
                yield order.popleft(), pending.pop(0).result()
            except BrokenProcessPool as error:
                raise WorkerCrashed(
                    "an analysis process ended before returning its result; run again"
                    " with --jobs 1 to find the analysis"
                ) from error

    def _key(self, kind: str, *parts):
        """The key of a record, ``None`` without a cache."""
        return None if self.store is None else self.store.key(kind, *parts)

    def _count(self, kind: str, reused: bool) -> None:
        self.reuse[kind][0 if reused else 1] += 1

    def report(self) -> dict:
        """The cache of the run for the report: where it lives and what it supplied."""
        return {
            "directory": str(self.store.root.resolve()),
            **{
                kind: dict(zip(("reused", "parsed"), counts))
                for kind, counts in self.reuse.items()
            },
        }

    def analyses(self, commands, request):
        """Yield (command, analysis) for each command, in the order of `commands`."""
        tasks = [
            (
                command,
                request,
                self.store,
                self._key(
                    "unit",
                    command.source,
                    command.directory,
                    command.arguments,
                    command.source in request.config.own_headers,
                ),
            )
            for command in commands
        ]
        for (command, _, _, _), (body, reused) in self.run(worker.analyze, tasks):
            self._count("units", reused)
            yield command, Analysis.decode(body, reused)

    def parse(self, requests):
        """Yield the facts of virtual translation units, in request order.

        Each result is ``(facts, error)``: the facts of one unit with no
        error, or ``None`` and the message of the ``ValueError`` its parse
        raised, see :func:`cpp_arch_check.analysis.worker.virtual_unit`.  The
        iterator is lazy: workers parse ahead while the caller judges.
        """

        def tasks():
            for context, arguments, header in requests:
                yield (
                    (context, arguments, header),
                    self.store,
                    self._key("header", context.directory, arguments, header),
                )

        for _, (body, reused) in self.run(worker.virtual_unit, tasks()):
            self._count("headers", reused)
            structure = cache.loads(body)
            yield structure["facts"], structure["error"]
