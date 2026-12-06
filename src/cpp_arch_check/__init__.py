"""Static checks for the physical architecture of C++ projects."""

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


def tool_version() -> str:
    """The version of the installed distribution; "unknown" without its metadata."""
    try:
        return importlib.metadata.version(DISTRIBUTION)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"
