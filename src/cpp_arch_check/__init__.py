"""Static checks for the physical architecture of C++ projects."""

import gc
import importlib.metadata
import sys

# Valid on every interpreter: the zipapp runs on whatever python3 it is given,
# and an old one would otherwise fail with an obscure import error.
if sys.version_info < (3, 13):
    raise SystemExit(
        "cpp-arch-check needs Python 3.13 to 3.15; this interpreter is "
        + ".".join(str(part) for part in sys.version_info[:3])
    )

# The distribution name; it differs from the import package name.
DISTRIBUTION = "45degree-cpp-architecture-checker"

# The collector runs by counts of allocations.  A run keeps what it observes,
# so each full collection walks more objects than the last; by these counts a
# full one runs a few times in a run instead of hundreds.  Nothing waits for
# the collector that reference counting can release: the AST of a unit leaves
# with its facts, and a worker collects what an analysis left behind.
GC_THRESHOLD = (100000, 20, 20)


def tool_version() -> str:
    """The version of the installed distribution; "unknown" without its metadata."""
    try:
        return importlib.metadata.version(DISTRIBUTION)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def tune_collector() -> None:
    """Let the cyclic garbage collector run by the counts of GC_THRESHOLD."""
    gc.set_threshold(*GC_THRESHOLD)
