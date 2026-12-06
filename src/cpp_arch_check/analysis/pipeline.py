"""Hand analyses to worker processes and their results back in task order.

The rules observe translation units in the order of the compilation database,
and findings merge their evidence in that order.  A parallel run keeps the
order, so ``--jobs N`` writes the report of the serial run.
"""

from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
import multiprocessing

from .worker import virtual_unit


class WorkerCrashed(RuntimeError):
    """A worker process ended before it could return a result."""


# Analyses in flight beyond the workers: results wait in the main process
# until the rules have consumed the earlier ones.  Two keep every worker busy
# behind a slow analysis without holding many large results.
_BACKLOG = 2

_DONE = object()


class Pipeline:
    """Runs analyses in `jobs` processes; one job runs them in this process."""

    def __init__(self, jobs: int):
        if jobs < 1:
            raise ValueError("jobs must be at least 1")
        self.jobs = jobs
        self._executor: ProcessPoolExecutor | None = None

    def __enter__(self) -> "Pipeline":
        if self.jobs > 1:
            # Spawned workers start the same way on every platform, and none
            # of them inherits the analyzer the main process loaded.
            self._executor = ProcessPoolExecutor(
                self.jobs, mp_context=multiprocessing.get_context("spawn")
            )
        return self

    def __exit__(self, kind, value, trace) -> bool:
        executor, self._executor = self._executor, None
        if executor is not None:
            # After a failure or an interrupt, analyses not started yet are dropped.
            executor.shutdown(wait=kind is None, cancel_futures=kind is not None)
        return False

    def map(self, function, tasks):
        """Yield ``function(task)`` for every task, in the order of `tasks`."""
        tasks = iter(tasks)
        executor = self._executor
        if executor is None:
            for task in tasks:
                yield function(task)
            return
        pending: list = []
        while True:
            try:
                while len(pending) < self.jobs + _BACKLOG:
                    task = next(tasks, _DONE)
                    if task is _DONE:
                        break
                    pending.append(executor.submit(function, task))
                if not pending:
                    return
                yield pending.pop(0).result()
            except BrokenProcessPool as error:
                raise WorkerCrashed(
                    "an analysis process ended before returning its result; run again"
                    " with --jobs 1 to find the translation unit"
                ) from error

    def parse(self, requests):
        """Return an iterator over the facts of virtual translation units.

        The results come in request order; each is the facts of one unit with
        no error, or ``None`` and the message of the ``ValueError`` its parse
        raised, see :func:`cpp_arch_check.analysis.worker.virtual_unit`.  The
        iterator is lazy: workers parse ahead while the caller judges.
        """
        return self.map(virtual_unit, requests)
