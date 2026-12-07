"""Small compatibility layer for the Clang Python bindings.

The conda python-clang package exposes a few convenience properties that the
PyPI clang package does not.  Keep those differences here so the rest of the
code can run with either binding.
"""

from ctypes import c_int
from pathlib import Path

try:  # The platform wheel vendors the bindings next to the native library.
    from .._vendor.clang import cindex
except ImportError:  # Editable and source installs use the environment bindings.
    from clang import cindex


_before = None
_file_order = {}
_main_file = None
_directory = None


_kind_from_id = getattr(cindex.CursorKind, "from_id", None) or cindex.CursorKind.from_value


def children(cursor, unit):
    """The children of `cursor`, as the bindings list them.

    The bindings check every child for null and build a callback for each
    call; a walk over the nodes of a large unit pays for neither.
    """
    found = []
    cindex.conf.lib.clang_visitChildren(cursor, _KEEP, found)
    for child in found:
        # Tokens of a child come from the unit, which must outlive it.
        child._tu = unit
    return found


def _keep(child, parent, found):
    found.append(child)
    return 1


_KEEP = cindex.cursor_visit_callback(_keep)


_kinds: dict[int, object] = {}


def kind_from(value: int):
    """The cursor kind whose libclang value is `value`; the same object each time."""
    kind = _kinds.get(value)
    if kind is None:
        kind = _kinds[value] = _kind_from_id(value)
    return kind


def set_file_order(order, main=None, directory=None):
    """Set the include-order fallback used by older libclang builds."""
    global _file_order, _main_file, _directory
    _file_order = {str(path): value for path, value in order.items()}
    _main_file = str(main) if main is not None else None
    _directory = directory


def _fallback_key(location):
    file = str(location.file) if location.file is not None else ""
    if file and _directory is not None:
        path = Path(file)
        if not path.is_absolute():
            file = str((_directory / path).resolve())
    if file == _main_file:
        return (location.offset, 1, location.offset)
    # Content of an included header is visible at the include directive, not
    # at its own file offset.  The main file keeps its own offset.
    return (_file_order.get(file, 0), 0, location.offset)


def _is_before(left, right):
    global _before
    if _before is None:
        try:
            _before = cindex.conf.lib.clang_isBeforeInTranslationUnit
        except AttributeError:
            # Older libclang builds omit this symbol; use the include map
            # installed by the translation-unit collector.
            _before = False
        else:
            _before.argtypes = [cindex.SourceLocation, cindex.SourceLocation]
            _before.restype = c_int
    if _before is False:
        return _fallback_key(left) < _fallback_key(right)
    return bool(_before(left, right))


def _install_location_order():
    """Give standard bindings the LLVM translation-unit ordering."""
    cindex.SourceLocation.__lt__ = lambda self, other: _is_before(self, other)
    cindex.SourceLocation.__le__ = lambda self, other: _is_before(
        self, other
    ) or self == other
    cindex.SourceLocation.__gt__ = lambda self, other: _is_before(other, self)
    cindex.SourceLocation.__ge__ = lambda self, other: _is_before(
        other, self
    ) or self == other


_install_location_order()


def specialized_template(cursor):
    """Return the class template specialized by cursor, when observable."""
    if cursor is None:
        return None
    try:
        return cursor.specialized_template
    except AttributeError:
        return cindex.conf.lib.clang_getSpecializedCursorTemplate(cursor)
