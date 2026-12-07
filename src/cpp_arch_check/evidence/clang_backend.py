from collections import defaultdict
from ctypes import POINTER, Structure, byref, c_char_p, c_int, c_uint, c_void_p
from itertools import repeat
from ctypes.util import find_library
import ctypes
import os
from pathlib import Path
import re
import sys

from .cindex_compat import children, cindex, kind_from, set_file_order, specialized_template

from .entities import collect as collect_entities
from .reference_evidence import order_evidence, visible_declarations


K = cindex.CursorKind
_RECORDS = {
    K.CLASS_DECL,
    K.STRUCT_DECL,
    K.UNION_DECL,
    K.CLASS_TEMPLATE,
    K.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION,
}
_TAGS = _RECORDS | {K.ENUM_DECL}
_FUNCTIONS = {K.FUNCTION_DECL, K.CXX_METHOD, K.CONVERSION_FUNCTION, K.FUNCTION_TEMPLATE}
_LAYOUT_FUNCTIONS = _FUNCTIONS | {K.CONSTRUCTOR, K.DESTRUCTOR}
_LAYOUT_USINGS = {
    K.USING_DIRECTIVE,
    K.USING_DECLARATION,
    K.TYPE_ALIAS_DECL,
    K.TYPE_ALIAS_TEMPLATE_DECL,
}
# Declarations visible outside a translation unit when made at namespace scope.
_DECLARATIONS = _TAGS | _FUNCTIONS | {K.VAR_DECL, K.TYPEDEF_DECL, K.TYPE_ALIAS_DECL}
_INTERNAL = {cindex.LinkageKind.INTERNAL, cindex.LinkageKind.INVALID}
_REFS = {K.TYPE_REF, K.TEMPLATE_REF, K.DECL_REF_EXPR, K.MEMBER_REF, K.MEMBER_REF_EXPR}
# A use of one of these names a public alias instead of the private entity.
_ALIASES = {K.TYPEDEF_DECL, K.TYPE_ALIAS_DECL, K.TYPE_ALIAS_TEMPLATE_DECL}
# Entities component property 4 can see bypassed by a local redeclaration.
_CAPTURED_USES = {K.VAR_DECL, K.FUNCTION_DECL, K.FUNCTION_TEMPLATE}
_VALUE_CASTS = {
    K.CSTYLE_CAST_EXPR,
    K.CXX_FUNCTIONAL_CAST_EXPR,
    K.CXX_STATIC_CAST_EXPR,
    K.CXX_CONST_CAST_EXPR,
    K.CXX_DYNAMIC_CAST_EXPR,
    K.CXX_REINTERPRET_CAST_EXPR,
}
_GLOBAL_OBJECT_FLAGS = ("-Wglobal-constructors", "-Wno-error=global-constructors")
_GLOBAL_OBJECT_OPTION = "-Wglobal-constructors"
_GLOBAL_MESSAGES = {
    "declaration requires a global constructor": "global_constructor",
    "declaration requires a global destructor": "global_destructor",
}
# constexpr and constinit objects are constant-initialized by language rule.
_CONSTANT_KEYWORDS = {"constexpr", "constinit"}
_INITIALIZER_WRAPPERS = {K.UNEXPOSED_EXPR} | _VALUE_CASTS
# A pragma that ignores either of these groups hides the constructor evidence.
_SUPPRESSING_GROUPS = ("global-constructors", "everything")
# Files without this text never carry such a pragma, so they are never tokenized.
_PRAGMA_HINT = re.compile(rb"global-constructors|Weverything")
_MAX_OFFSET = 1 << 62
# The values libclang reports for the kinds a walk tests before anything else.
_INCLUSION = K.INCLUSION_DIRECTIVE.value
# Offsets below this take one place in a location of libclang; a larger file
# is split, and its offsets are asked for one by one.
_PLAIN_OFFSET = 1 << 20
_FUNCTION = K.FUNCTION_DECL.value
_SCOPES = frozenset(kind.value for kind in (K.LINKAGE_SPEC, K.NAMESPACE))
_RECORD_IDS = frozenset(kind.value for kind in _RECORDS)
_TAG_IDS = frozenset(kind.value for kind in _TAGS)
_FUNCTION_IDS = frozenset(kind.value for kind in _FUNCTIONS)
_VALUE_CAST_IDS = frozenset(kind.value for kind in _VALUE_CASTS)
_TYPE_REFS = frozenset(kind.value for kind in (K.TYPE_REF, K.TEMPLATE_REF))
_UNARY_EXPRS = frozenset(kind.value for kind in (K.CXX_UNARY_EXPR, K.CXX_TYPEID_EXPR))
_FIELD_LIKE = frozenset(kind.value for kind in (K.FIELD_DECL, K.CXX_BASE_SPECIFIER))
_PARAMETER = K.PARM_DECL.value
_VARIABLE = K.VAR_DECL.value
_NEW = K.CXX_NEW_EXPR.value
_COMPOUND = K.COMPOUND_STMT.value
# The kinds the facts read from the files they watch.
_HANDLED_IDS = frozenset(
    kind.value
    for kind in (
        *_TAGS,
        *_REFS,
        *_LAYOUT_USINGS,
        *_LAYOUT_FUNCTIONS,
        K.MACRO_INSTANTIATION,
        K.OVERLOADED_DECL_REF,
        K.STRING_LITERAL,
    )
)
_LAYOUT_IDS = frozenset(kind.value for kind in _LAYOUT_USINGS | _LAYOUT_FUNCTIONS)


class _RangeList(Structure):
    _fields_ = [("count", c_uint), ("ranges", POINTER(cindex.SourceRange))]


def _diagnostic_pragma(words):
    """Return (action, warning group or None) when `words` spell a diagnostic pragma."""
    if (
        len(words) >= 3
        and words[0] in {"clang", "gcc", "GCC"}
        and words[1] == "diagnostic"
    ):
        action = words[2]
        group = (
            words[3]
            if action in {"ignored", "warning", "error", "fatal"}
            and len(words) > 3
            and words[3].startswith('"')
            else None
        )
        return action, group
    return None


def _suppression_intervals(events, skipped):
    """Offset ranges of a file where the evidence warning is ignored.

    An ``ignored`` pragma stays active until a matching ``pop`` restores the
    saved state or an explicit ``warning``; a range ending at None reaches the
    end of the file. Events inside inactive conditional regions are skipped.
    """
    active, stack, intervals, start = False, [], [], None
    for offset, action, group in events:
        if any(begin <= offset < end for begin, end in skipped):
            continue
        if action == "push":
            stack.append(active)
            continue
        if action == "pop":
            if not stack:
                # An unmatched pop leaves the state as it is.
                continue
            state = stack.pop()
        elif action == "unverifiable":
            state = True
        elif group is not None and any(name in group for name in _SUPPRESSING_GROUPS):
            state = action == "ignored"
        else:
            continue
        if state and not active:
            start = offset
        elif active and not state:
            intervals.append((start, offset))
        active = state
    if active:
        intervals.append((start, None))
    return tuple(intervals)


def _native_root() -> Path | None:
    """Return the native payload directory of this installation, if present."""
    root = Path(__file__).resolve().parent.parent / "native"
    return root if root.is_dir() else None


def _bundled_libclang(native: Path | None) -> str | None:
    if native is None:
        return None
    for name in ("libclang.so", "libclang.dylib", "libclang.dll"):
        candidate = native / name
        if candidate.is_file():
            return str(candidate)
    return None


def _bundled_resource_dir(native: Path | None) -> Path | None:
    if native is None:
        return None
    root = native / "clang"
    if not root.is_dir():
        return None
    candidates = [
        item
        for item in root.iterdir()
        if (item / "include" / "stddef.h").is_file()
    ]
    return max(candidates, key=lambda item: item.name, default=None)


def _system_libclang() -> str | None:
    """Locate libclang in a development environment on any supported OS."""
    prefix = Path(sys.prefix)
    for candidate in (
        prefix / "lib" / "libclang.so",
        prefix / "lib" / "libclang.dylib",
        prefix / "Library" / "bin" / "libclang.dll",
    ):
        if candidate.is_file():
            return str(candidate)
    return find_library("clang-21")


def _copy_location(location):
    """Copy a SourceLocation out of libclang's callback stack memory."""
    return cindex.SourceLocation.from_buffer_copy(
        ctypes.string_at(ctypes.byref(location), ctypes.sizeof(cindex.SourceLocation))
    )


class Analyzer:
    def __init__(self):
        native = _native_root()
        if not cindex.Config.loaded:
            library = (
                os.environ.get("LIBCLANG_FILE")
                or _bundled_libclang(native)
                or _system_libclang()
            )
            if library:
                cindex.Config.set_library_file(library)
        try:
            self.index = cindex.Index.create()
        except cindex.LibclangError as error:
            raise RuntimeError(
                f"Cannot load libclang; use the Pixi environment, the bundled wheel "
                f"or set LIBCLANG_FILE: {error}"
            ) from error

        library = cindex.conf.lib
        clang_version = library.clang_getClangVersion
        clang_version.argtypes = []
        clang_version.restype = cindex._CXString
        self.version = cindex._CXString.from_result(clang_version())

        self.spelling_location = library.clang_getSpellingLocation
        self.spelling_location.argtypes = [
            cindex.SourceLocation,
            POINTER(cindex.c_object_p),
            POINTER(c_uint),
            POINTER(c_uint),
            POINTER(c_uint),
        ]
        self.spelling_location.restype = None

        # Index.parse omits argv[0], which Clang uses for driver and target inference.
        self.parse = library.clang_parseTranslationUnit2FullArgv
        self.parse.argtypes = [
            cindex.Index,
            c_char_p,
            POINTER(c_char_p),
            c_int,
            POINTER(cindex._CXUnsavedFile),
            c_uint,
            c_uint,
            POINTER(cindex.c_object_p),
        ]
        self.parse.restype = c_int

        self.target_info = library.clang_getTranslationUnitTargetInfo
        self.target_info.argtypes = [cindex.TranslationUnit]
        self.target_info.restype = c_void_p
        self.target_triple = library.clang_TargetInfo_getTriple
        self.target_triple.argtypes = [c_void_p]
        self.target_triple.restype = cindex._CXString
        self.target_dispose = library.clang_TargetInfo_dispose
        self.target_dispose.argtypes = [c_void_p]
        self.target_dispose.restype = None
        self._target = None

        self.var_initializer = library.clang_Cursor_getVarDeclInitializer
        self.var_initializer.argtypes = [cindex.Cursor]
        self.var_initializer.restype = cindex.Cursor
        self.defaulted_method = library.clang_CXXMethod_isDefaulted
        self.defaulted_method.argtypes = [cindex.Cursor]
        self.defaulted_method.restype = c_uint
        self.skipped_ranges = library.clang_getAllSkippedRanges
        self.skipped_ranges.argtypes = [cindex.TranslationUnit, cindex.File]
        self.skipped_ranges.restype = POINTER(_RangeList)
        self.dispose_ranges = library.clang_disposeSourceRangeList
        self.dispose_ranges.argtypes = [POINTER(_RangeList)]
        self.dispose_ranges.restype = None
        self.pragma_events = {}
        # The walks over a unit ask libclang directly for the kind, the location
        # and the file of each node: the bindings check every cursor and build
        # an object for every access, which millions of nodes cannot afford.
        self.cursor_kind = library.clang_getCursorKind
        self.cursor_kind.argtypes = [cindex.Cursor]
        self.cursor_kind.restype = c_int
        self.cursor_location = library.clang_getCursorLocation
        self.cursor_location.argtypes = [cindex.Cursor]
        self.cursor_location.restype = cindex.SourceLocation
        self.instantiation = library.clang_getInstantiationLocation
        self.instantiation.argtypes = [
            cindex.SourceLocation,
            POINTER(cindex.c_object_p),
            POINTER(c_uint),
            POINTER(c_uint),
            POINTER(c_uint),
        ]
        self.instantiation.restype = None
        self.is_definition = library.clang_isCursorDefinition
        self.is_definition.argtypes = [cindex.Cursor]
        self.is_definition.restype = c_int

        configured = os.environ.get("CLANG_RESOURCE_DIR")
        if configured:
            self.resource_dir = Path(configured).resolve()
            if not (self.resource_dir / "include" / "stddef.h").is_file():
                raise ValueError(
                    "CLANG_RESOURCE_DIR must point to a Clang resource directory"
                )
        else:
            self.resource_dir = _bundled_resource_dir(native)
            if self.resource_dir is None and (match := re.search(r"\bclang version (\d+)", self.version)):
                major = match[1]
                for prefix in (Path(sys.prefix), Path(f"/usr/lib/llvm-{major}")):
                    for base in (
                        prefix / "lib" / "clang",
                        prefix / "Library" / "lib" / "clang",
                    ):
                        candidate = base / major
                        if (candidate / "include" / "stddef.h").is_file():
                            self.resource_dir = candidate
                            break
                    if self.resource_dir is not None:
                        break

    @property
    def target(self) -> str | None:
        """The target triple libclang uses when no ``-target`` is given."""
        if self._target is None:
            try:
                unit = self.index.parse(
                    "empty.cpp",
                    args=["-x", "c++"],
                    unsaved_files=[("empty.cpp", "")],
                )
                info = self.target_info(unit)
                if info:
                    triple = cindex._CXString.from_result(self.target_triple(info))
                    self._target = triple or ""
                    self.target_dispose(info)
            except Exception:  # libclang raises plain exceptions
                self._target = ""
        return self._target or None

    def translation_unit(
        self,
        arguments,
        directory,
        unsaved=(),
        tracked=None,
        records=False,
        global_objects=False,
        detailed=True,
    ):
        """Load a translation unit from driver arguments below a working directory.

        `unsaved` holds (path, text) pairs served from memory instead of disk.
        The path must be spelled exactly as in `arguments`.  `tracked` maps
        resolved paths to a role whose entity declarations the facts collect;
        `records` also snapshots the shape of record definitions.  `detailed`
        records every macro expansion as the facts of a unit need; a virtual
        client asks only for diagnostics and inclusions.
        """
        driver, *options = arguments
        argv = [driver, "-working-directory", directory, *options]
        if global_objects:
            # Evidence for file- and namespace-scope runtime initialization;
            # never let a project's -Werror turn it into a parse failure.
            argv.extend(_GLOBAL_OBJECT_FLAGS)
        encoded = (c_char_p * len(argv))(*map(os.fsencode, argv))
        files = (cindex._CXUnsavedFile * len(unsaved))()
        for slot, (name, contents) in zip(files, unsaved):
            data = os.fsencode(contents)
            slot.name = os.fsencode(name)
            slot.contents = data
            slot.length = len(data)
        pointer = cindex.c_object_p()
        status = self.parse(
            self.index,
            None,
            encoded,
            len(argv),
            files if unsaved else None,
            len(unsaved),
            cindex.TranslationUnit.PARSE_DETAILED_PROCESSING_RECORD if detailed else 0,
            byref(pointer),
        )
        if status or not pointer:
            raise ValueError(
                f"libclang could not load the translation unit (error {status})"
            )
        return _Translation(
            self,
            cindex.TranslationUnit(pointer, self.index),
            directory,
            tracked,
            records,
        )

    def analyze(
        self,
        directory,
        arguments,
        headers,
        clients,
        capture_first_token,
        layout_files=(),
        tracked=None,
        records=False,
        use_files=(),
        global_objects=False,
        pragma_files=frozenset(),
        naming=frozenset(),
        entry=False,
        reference_files=frozenset(),
        literal_files=frozenset(),
        first_include=False,
    ):
        return self.translation_unit(
            arguments,
            directory,
            tracked=tracked,
            records=records,
            global_objects=global_objects,
        ).facts(
            set(map(str, headers)),
            set(clients),
            capture_first_token,
            set(map(str, layout_files)),
            set(map(str, use_files)),
            global_objects=global_objects,
            pragma_files=pragma_files,
            naming=set(map(str, naming)),
            entry=entry,
            reference_files=set(map(str, reference_files)),
            literal_files=set(map(str, literal_files)),
            first_include=first_include,
        )


def _semantic_chain(cursor):
    """The semantic parents of a declaration, innermost first, up to the unit."""
    chain = []
    parent = cursor.semantic_parent
    while parent is not None and parent.kind != K.TRANSLATION_UNIT:
        chain.append(parent)
        parent = parent.semantic_parent
    return chain


def _qualified_name(cursor, chain=None):
    """The declaration's name with its named semantic scopes, outermost first.

    `chain` is what :func:`_semantic_chain` found for it; a declaration met
    again is not walked again.
    """
    names = [cursor.spelling]
    for parent in _semantic_chain(cursor) if chain is None else chain:
        if parent.spelling:
            names.append(parent.spelling)
    return "::".join(reversed(names))


def _identity(cursor):
    if cursor is None or not cursor.kind.is_declaration():
        return ""
    return cursor.get_usr()


def _scope(cursor):
    """Classify where a variable is declared; extern "C" is transparent.

    Section 2.6 covers static objects at file or namespace scope.  A static
    data member written out of class ("static_member") is such an object; an
    in-class declaration ("class_member") is not, and a function-local static
    ("local") has its own initialization rules.
    """
    parent = cursor.semantic_parent
    while parent is not None and parent.kind == K.LINKAGE_SPEC:
        parent = parent.semantic_parent
    if parent is None:
        return "unknown"
    if parent.kind == K.TRANSLATION_UNIT:
        return "file"
    if parent.kind == K.NAMESPACE:
        return "namespace"
    if parent.kind in _RECORDS:
        lexical = cursor.lexical_parent
        if lexical is None:
            return "unknown"
        return "class_member" if lexical.kind in _RECORDS else "static_member"
    return "local"


def _namespaces(cursor):
    """Return the named namespaces enclosing a declaration, outermost first.

    None marks a declaration inside an anonymous namespace, which is not
    visible outside the translation unit.
    """
    chain = []
    parent = cursor.semantic_parent
    while parent is not None and parent.kind != K.TRANSLATION_UNIT:
        if parent.kind == K.NAMESPACE:
            if not parent.spelling:
                return None
            chain.append(parent.spelling)
        parent = parent.semantic_parent
    return chain[::-1]


def _public_owner(cursor):
    if cursor.kind in _RECORDS:
        return _identity(cursor)
    if cursor.access_specifier == cindex.AccessSpecifier.PUBLIC:
        parent = cursor.semantic_parent
        if parent is not None and parent.kind in _RECORDS:
            return _identity(parent)
    return ""


def _ancestors(cursor):
    parent = cursor.lexical_parent
    while parent is not None and parent.kind != K.TRANSLATION_UNIT:
        yield parent
        parent = parent.lexical_parent


def _in_function_scope(cursor):
    return any(
        parent.kind in _FUNCTIONS or parent.kind == K.LAMBDA_EXPR
        for parent in _ancestors(cursor)
    )


def _in_anonymous_namespace(cursor):
    return any(
        parent.kind == K.NAMESPACE and not parent.spelling
        for parent in _ancestors(cursor)
    )


def _has_body(cursor, kind_of, unit):
    return any(kind_of(child) == _COMPOUND for child in children(cursor, unit))


def _record_scopes(cursor, chain=None):
    """The named records that hold a declaration, innermost first.

    `chain` is what :func:`_semantic_chain` found for it.
    """
    scopes = []
    chain = _semantic_chain(cursor) if chain is None else chain
    for index, parent in enumerate(chain):
        if parent.kind in _TAGS and parent.spelling:
            scopes.append(
                {
                    "usr": _identity(parent),
                    "spelling": parent.spelling,
                    "name": _qualified_name(parent, chain[index + 1 :]),
                }
            )
    return scopes


def _friend(above) -> bool:
    """Whether the node below the walk entry `above` is written in a friend declaration.

    A friend function body is a real use of what its statements name, so a
    compound statement clears the context for everything inside it; the rest of
    the friend declaration only grants access.
    """
    while above is not None:
        kind = above[0].kind
        if kind == K.COMPOUND_STMT:
            return False
        if kind == K.FRIEND_DECL:
            return True
        above = above[1]
    return False


def _base_type(type_):
    while type_.get_array_element_type().kind != cindex.TypeKind.INVALID:
        type_ = type_.get_array_element_type()
    return type_


def _needs_definition(declaration, cursor, parent, grandparent, kind_of, is_definition):
    """Whether the tag `declaration`, named from `cursor`, is used as a complete type.

    ``kind_of`` and ``is_definition`` ask libclang for a cursor; the walk
    passes the entries it already has for them.
    """
    if kind_of(declaration) not in _TAG_IDS or kind_of(cursor) not in _TYPE_REFS:
        return False
    kind = kind_of(parent)
    if kind in _UNARY_EXPRS:
        # libclang does not expose the operand's type for sizeof/alignof/typeid.
        for token in parent.get_tokens():
            if token.location.offset <= cursor.location.offset:
                continue
            if token.spelling == "*":
                return False
            if token.spelling in {"[", ")"}:
                break
        return True
    if kind == _PARAMETER:
        if grandparent is None or not is_definition(grandparent):
            return False
        type_ = parent.type
    elif kind in _FUNCTION_IDS and is_definition(parent):
        type_ = parent.result_type
    elif (
        kind in _FIELD_LIKE
        or (kind == _VARIABLE and is_definition(parent))
        or kind in _VALUE_CAST_IDS
    ):
        type_ = parent.type
    elif kind == _NEW:
        type_ = parent.type.get_pointee()
    else:
        return False
    used = _base_type(type_).get_declaration()
    return _identity(used) == _identity(declaration) or (
        kind_of(used) in _RECORD_IDS
        and _identity(specialized_template(used)) == _identity(declaration)
    )


# The first field of a cursor is its kind in the layout of libclang.
_KIND_FIELD = cindex.Cursor._fields_[0][0]


def kind_field(cursor):
    """The kind of `cursor`, read from the cursor instead of asked of libclang."""
    return getattr(cursor, _KIND_FIELD)


def _shifted(origin, offset):
    """The location `offset` bytes into the file that `origin` starts."""
    placed = cindex.SourceLocation()
    placed.ptr_data[0] = origin.ptr_data[0]
    placed.ptr_data[1] = origin.ptr_data[1]
    placed.int_data = origin.int_data + offset
    return placed


class _Translation:
    def __init__(self, analyzer, unit, directory, tracked=None, records=False):
        self.analyzer = analyzer
        self.unit = unit
        self.directory = directory
        # Resolved paths of the files whose entity declarations are collected.
        self.tracked = tracked or {}
        self.records = records
        # Resolved paths of the files the unit names, each resolved once.  The
        # cache is a plain dictionary: a function bound to this object by a
        # closure would form a reference cycle, and the AST would wait for a
        # cyclic collection instead of leaving with the unit.
        self._paths: dict[str, str] = {}
        self.main = self.path(unit.spelling)
        self.includes = []
        self.chains = defaultdict(list)
        self.observed = {self.main}
        self.references = []
        self.inheritance = []
        self.gaps = []
        self.layout_functions = []
        self.layout_usings = []
        # String literals written in declared test drivers, for advisory hints.
        self.literals = []
        # The resolved path of each file libclang names, found once: a walk
        # meets thousands of nodes of the same file.
        self._pointers: dict[int, str] = {}
        # libclang answers the four questions about a location at once, into
        # these; the same bytes read as an address tell the file.
        self._handle = cindex.c_object_p()
        self._address = (c_void_p * 1).from_buffer(self._handle)
        self._line, self._column, self._offset = c_uint(), c_uint(), c_uint()
        self._spelling = cindex.c_object_p()
        self._spelled = (c_void_p * 1).from_buffer(self._spelling)
        # The names of the files a lookup handed back, each asked for once.
        self._names: dict[int, str] = {}
        self._answers = (
            byref(self._handle),
            byref(self._line),
            byref(self._column),
            byref(self._offset),
        )
        # The kind of a cursor is its first field, when the binding lays a
        # cursor out as libclang does; else libclang is asked.
        self.kind_of = analyzer.cursor_kind
        if kind_field(self.unit.cursor) == self.kind_of(self.unit.cursor):
            self.kind_of = kind_field
        self.is_definition = analyzer.is_definition
        # Whether a file is a system header, asked once per file.
        self._system: dict[str, bool] = {}
        # Where a file begins, for the files whose offsets libclang pairs with
        # it plainly.
        self._starts: dict[str, cindex.SourceLocation] = {}

    def path(self, name):
        """The resolved path of a file the unit names."""
        try:
            return self._paths[name]
        except KeyError:
            path = self._paths[name] = str((self.directory / name).resolve())
            return path

    def file_at(self, location):
        """The resolved path of the file `location` is in, None when it is in none.

        Where the location lies in that file is asked of :meth:`point_here`.
        """
        self.analyzer.instantiation(location, *self._answers)
        # The address libclang hands back is the identity of the file.
        address = self._address[0]
        if address is None:
            return None
        path = self._pointers.get(address)
        if path is None:
            path = self._pointers[address] = self.path(cindex.File(self._handle).name)
        return path

    def point_here(self, file):
        """The position record of the location :meth:`file_at` just answered for."""
        return {
            "file": file,
            "line": self._line.value,
            "column": self._column.value,
            "offset": self._offset.value,
        }

    def place(self, location):
        """Where `location` is, as (resolved path, line, column, offset).

        None when the location is in no file.
        """
        file = self.file_at(location)
        if file is None:
            return None
        return file, self._line.value, self._column.value, self._offset.value

    @staticmethod
    def point(placed):
        """The position record of a placed location."""
        path, line, column, offset = placed
        return {"file": path, "line": line, "column": column, "offset": offset}

    def position(self, location):
        """The position record of `location`, or None when it is in no file."""
        placed = self.place(location)
        return None if placed is None else self.point(placed)

    def extent(self, file, first, last):
        """The range from offset `first` to offset `last` in `file`.

        libclang searches the unit for the file behind every offset it is
        asked about.  Its locations pair the file with the offset, so the
        location of the first byte serves every offset of a file whose pairing
        is checked to be plain; any other offset is asked for as before.
        """
        unit = self.unit
        if last >= _PLAIN_OFFSET:
            return unit.get_extent(file.name, (first, last))
        name = file.name
        start = self._starts.get(name)
        if start is None:
            lookup = cindex.SourceLocation.from_offset
            start = lookup(unit, file, 0)
            size = Path(self.path(name)).stat().st_size
            plain = all(
                lookup(unit, file, probe).int_data - start.int_data == probe
                for probe in {min(size - 1, 4000), size - 1}
                if 0 < probe
            )
            if not plain:
                return unit.get_extent(name, (first, last))
            self._starts[name] = start
        return cindex.SourceRange.from_locations(
            _shifted(start, first), _shifted(start, last)
        )

    def explicit_location(self, location):
        """Whether `location` lies where its token is written, outside any macro.

        A macro token spells out in the file of its definition and lies in
        the file of its expansion, so the two files are told apart by name.
        """
        self.analyzer.spelling_location(
            location, byref(self._spelling), None, None, None
        )
        if self._spelled[0] is None or self.file_at(location) is None:
            return False
        return self._name(self._spelling, self._spelled) == self._name(
            self._handle, self._address
        )

    def _name(self, handle, address):
        """The name libclang gives the file a lookup handed back in `handle`."""
        found = self._names.get(address[0])
        if found is None:
            found = self._names[address[0]] = cindex.File(handle).name
        return found

    def collect_chains(self):
        def visit(file, stack, depth, _):
            if not depth:
                return
            path = self.path(cindex.File(file).name)
            self.observed.add(path)
            # libclang owns the callback's stack memory.
            points = [_copy_location(stack[index]) for index in range(depth)]
            self.chains[path].append(points)

        factory = getattr(cindex, "translation_unit_includes_callback", None)
        if factory is not None:
            callback = factory(visit)
        else:
            callback = cindex.callbacks["translation_unit_includes"](visit)
        cindex.conf.lib.clang_getInclusions(self.unit, callback, [])
        order = {self.main: 0}
        for path, chains in self.chains.items():
            if chains:
                order[path] = min(chain[0].offset for chain in chains if chain)
        set_file_order(order, self.main, self.directory)

    def first_tokens(self):
        size = Path(self.main).stat().st_size
        end = min(4096, size)
        while end:
            extent = self.unit.get_extent(self.unit.spelling, (0, end))
            tokens = (
                token
                for token in self.unit.get_tokens(extent=extent)
                if token.kind != cindex.TokenKind.COMMENT
            )
            first = next(tokens, None)
            if first is not None:
                if first.spelling not in {"#", "%:"}:
                    return {
                        **self.position(first.location),
                        "spelling": first.spelling,
                    }, ""
                keyword = next(tokens, None)
                if keyword is not None or end == size:
                    directive = keyword.spelling if keyword is not None else ""
                    return {
                        **self.position(first.location),
                        "spelling": first.spelling,
                    }, directive
            if end == size:
                break
            end = min(end * 2, size)
        return None, ""

    def _overloads(self, cursor):
        for index in range(cindex.conf.lib.clang_getNumOverloadedDecls(cursor)):
            declaration = cindex.conf.lib.clang_getOverloadedDecl(cursor, index)
            declaration._tu = self.unit
            yield declaration

    def system_header(self, file):
        """Whether `file` is a system header, None when libclang cannot tell.

        libclang searches the unit for the file on every question, so each
        file is asked about once.
        """
        name = file.name
        verdict = self._system.get(name)
        if verdict is None:
            try:
                location = cindex.SourceLocation.from_offset(self.unit, file, 0)
                verdict = location.is_in_system_header
            except (AssertionError, ValueError, cindex.LibclangError):
                return None
            self._system[name] = verdict
        return verdict

    def include_spelling(self, cursor):
        tokens = [token.spelling for token in cursor.get_tokens()]
        if len(tokens) < 3:
            return None, None
        if tokens[2].startswith('"') and tokens[2].endswith('"'):
            return tokens[2][1:-1], False
        if tokens[2] != "<":
            return None, None
        parts = []
        for token in tokens[3:]:
            if token == ">":
                break
            parts.append(token)
        return "".join(parts), True

    def collect_layout(self, cursor, kind, point):
        if kind in _LAYOUT_USINGS:
            if kind in {K.TYPE_ALIAS_DECL, K.TYPE_ALIAS_TEMPLATE_DECL}:
                using_kind = "alias"
            elif kind == K.USING_DIRECTIVE:
                using_kind = "directive"
            else:
                using_kind = "declaration"
            self.layout_usings.append(
                {
                    **point,
                    "kind": using_kind,
                    "spelling": cursor.spelling,
                    "in_function": _in_function_scope(cursor),
                }
            )
        if kind not in _LAYOUT_FUNCTIONS:
            return
        parent = cursor.semantic_parent
        lexical = cursor.lexical_parent
        definition = self.is_definition(cursor)
        body = definition and _has_body(cursor, self.kind_of, self.unit)
        internal = _in_anonymous_namespace(cursor)
        try:
            internal = internal or cursor.storage_class == cindex.StorageClass.STATIC
        except (AttributeError, ValueError):
            pass
        self.layout_functions.append(
            {
                **point,
                "usr": _identity(cursor),
                "spelling": _qualified_name(cursor),
                "definition": definition,
                "has_body": body,
                "free": parent is not None and parent.kind not in _RECORDS,
                "internal": internal,
                "local": _in_function_scope(cursor),
                "class_inline": body
                and lexical is not None
                and lexical.kind in _RECORDS,
                "qualified_free": body
                and lexical is not None
                and lexical.kind == K.TRANSLATION_UNIT
                and parent is not None
                and parent.kind == K.NAMESPACE,
                "unqualified_free": body
                and lexical is not None
                and lexical.kind == K.NAMESPACE
                and parent is not None
                and parent.kind == K.NAMESPACE,
            }
        )

    def collect(
        self,
        headers,
        clients,
        layout_files,
        use_files,
        reference_files=(),
        literal_files=(),
    ):
        """Walk the unit as the bindings expose it and keep what the facts read.

        Every node is visited, also those of the files nothing reads: libclang
        reports what a reference names below the reference, wherever it is
        written, so the children of a node can lie in another file than the
        node.  Dropping a subtree by its file would lose them.  Millions of
        nodes of a large unit lie in such files; each costs two libclang
        calls, for its location and its file, before it is dropped.
        """
        declarations = defaultdict(list)
        references = []
        records = []
        root = self.unit.cursor
        location_of, kind_of, file_at, point_here = (
            self.analyzer.cursor_location,
            self.kind_of,
            self.file_at,
            self.point_here,
        )
        # The files whose nodes the facts read from, beyond the includes.
        watched = (
            clients.union(use_files, reference_files, headers, layout_files, literal_files)
        )
        # Whether any rule reads references: without one, a node of a file
        # that is not watched still counts as a record definition.
        referenced = bool(clients or use_files or reference_files)
        # Each entry holds a node and the entry of the node that lexically
        # encloses it, None below the unit.  What a node needs of its
        # ancestors follows from the chain when it is read.  The children of
        # a node go on the stack backwards, so that they come off in order.
        pending = [(node, None) for node in reversed(children(root, self.unit))]
        push = pending.extend
        while pending:
            entry = pending.pop()
            cursor, above = entry
            at = location_of(cursor)
            file = file_at(at)
            if file is None:
                continue
            kind_id = kind_of(cursor)
            if kind_id == _INCLUSION:
                point = point_here(file)
                target = cursor.get_included_file()
                if target:
                    include = {
                        **point,
                        "target": self.path(target.name),
                        "directive": "include",
                    }
                    if file in layout_files:
                        spelling, angled = self.include_spelling(cursor)
                        include.update(
                            spelling=spelling,
                            angled=angled,
                            system=self.system_header(target),
                        )
                    self.includes.append((at, include))
                continue
            if file not in watched:
                if referenced or kind_id not in _RECORD_IDS:
                    continue
            if file not in layout_files and kind_id not in _HANDLED_IDS:
                # Nothing reads the node; only its children can matter.
                push(zip(reversed(children(cursor, self.unit)), repeat(entry)))
                continue
            kind = kind_from(kind_id)
            parent = root if above is None else above[0]
            point = point_here(file)

            if kind == K.STRING_LITERAL and file in literal_files:
                self.literals.append(
                    {
                        **point,
                        "value": cursor.spelling,
                        "parent_kind": parent.kind.name if parent is not None else "",
                        "parent_name": parent.spelling if parent is not None else "",
                        "ancestors": [
                            {"kind": node.kind.name, "name": node.spelling}
                            for node in self._ancestors(entry)
                        ],
                    }
                )

            if (
                not clients
                and not use_files
                and not layout_files
                and not reference_files
                and file not in literal_files
            ):
                continue
            if (
                at.is_in_system_header
                and file not in layout_files
                and file not in literal_files
            ):
                continue
            if (
                (clients or use_files or reference_files)
                and file not in clients
                and file not in use_files
                and file not in reference_files
                and file not in headers
                and file not in layout_files
            ):
                continue

            if file in layout_files and kind_id in _LAYOUT_IDS:
                self.collect_layout(cursor, kind, point)

            if kind in _TAGS and (file in clients or file in headers):
                declarations[_identity(cursor)].append(cursor)
            if kind_id in _RECORD_IDS and self.is_definition(cursor):
                records.append(cursor)
            if file in clients or file in use_files or file in reference_files:
                if kind in _REFS or kind == K.MACRO_INSTANTIATION:
                    declaration = cursor.referenced
                    if declaration is not None and (
                        kind == K.MACRO_INSTANTIATION or self.explicit_location(at)
                    ):
                        complete = _needs_definition(
                            declaration,
                            cursor,
                            parent,
                            root if above is None or above[1] is None else above[1][0],
                            kind_of,
                            self.is_definition,
                        )
                        references.append((cursor, declaration, complete, _friend(above)))
                    elif (
                        declaration is None
                        and kind == K.MEMBER_REF_EXPR
                        and self.explicit_location(at)
                    ):
                        self.gaps.append(
                            {
                                **point,
                                "message": "member has no resolved provider in this AST",
                            }
                        )
                elif (
                    kind == K.OVERLOADED_DECL_REF and parent.kind == K.USING_DECLARATION
                ):
                    references.extend(
                        (cursor, declaration, False, _friend(above))
                        for declaration in self._overloads(cursor)
                    )
                elif kind == K.OVERLOADED_DECL_REF:
                    self.gaps.append(
                        {
                            **point,
                            "message": "lookup has no selected declaration in this AST",
                        }
                    )

            push(zip(reversed(children(cursor, self.unit)), repeat(entry)))

        for cursor, declaration, complete, friend in references:
            self._reference(
                headers,
                clients,
                use_files,
                declarations,
                cursor,
                declaration,
                complete,
                friend,
            )
        self._public_inheritance(records)

    def _ancestors(self, entry, count=4):
        """The nearest lexical ancestors of a node, outermost first, at most `count`."""
        chain = []
        while entry[1] is not None and len(chain) < count:
            entry = entry[1]
            chain.append(entry[0])
        return reversed(chain)

    def _reference(
        self,
        headers,
        clients,
        use_files,
        declarations,
        cursor,
        declaration,
        complete,
        friend=False,
    ):
        macro = cursor.kind == K.MACRO_INSTANTIATION
        if macro:
            identity = ""
            candidates = [declaration]
        else:
            identity = _identity(declaration)
            if not identity:
                return
            candidates = (
                [declaration.get_definition()]
                if complete
                else [
                    declaration,
                    declaration.canonical,
                    *declarations[identity],
                ]
            )
        at = cursor.location
        point = self.position(at)
        positions = visible_declarations(candidates, at, self.position)
        visible = any(item["file"] in headers for _, item in positions)
        capture = point["file"] in use_files and declaration.kind in _CAPTURED_USES
        if visible or capture:
            # Naming the befriended type only grants access; it does not use the
            # type.  References inside a friend function body are written below
            # the function, not directly inside the friend declaration.
            # The scopes of the declaration are walked once, for its name.
            chain = _semantic_chain(declaration)
            symbol = declaration.spelling if macro else _qualified_name(declaration, chain)
            declaration_point = self.position(declaration.location) or {}
            try:
                type_ = declaration.type.spelling
                canonical_type = declaration.type.get_canonical().spelling
            except (AttributeError, ValueError):
                type_ = canonical_type = ""
            self.references.append(
                (
                    at,
                    {
                        **point,
                        "symbol": symbol,
                        "entity": identity,
                        "client": point["file"] in clients,
                        "owner": _public_owner(declaration),
                        "requires_definition": complete,
                        "local_declaration_suffices": declaration.kind in _TAGS
                        and not complete,
                        # Identity evidence for the encapsulation rule; the
                        # declaration itself may be an alias or a member, so
                        # the index is not always able to record it.
                        "declaration_kind": declaration.kind.name,
                        "declaration": {
                            "location": declaration_point,
                            "usr": identity,
                            "kind": declaration.kind.name,
                            "spelling": declaration.spelling,
                            "name": _qualified_name(declaration, chain),
                            "type": type_,
                            "canonical_type": canonical_type,
                            "scopes": _record_scopes(declaration, chain),
                        },
                        "alias": declaration.kind in _ALIASES,
                        "friend": friend,
                        "friend_declaration": friend,
                        "macro": macro,
                    },
                    list(positions),
                )
            )

    def _public_inheritance(self, records):
        bases = {}
        for cursor in records:
            edges = [
                _identity(child.referenced)
                for child in cursor.get_children()
                if child.kind == K.CXX_BASE_SPECIFIER
                and child.access_specifier == cindex.AccessSpecifier.PUBLIC
            ]
            bases[_identity(cursor)] = set(filter(None, edges))
        for cursor in records:
            pending = list(bases[_identity(cursor)])
            inherited = set()
            while pending:
                base = pending.pop()
                if base not in inherited:
                    inherited.add(base)
                    pending.extend(bases.get(base, ()))
            if inherited:
                self.inheritance.append(
                    (
                        cursor.location,
                        {**self.position(cursor.location), "bases": sorted(inherited)},
                    )
                )

    def _global_object(self, diagnostic, point):
        requires = _GLOBAL_MESSAGES.get(diagnostic.spelling, "unknown")
        cursor = cindex.Cursor.from_location(self.unit, diagnostic.location)
        variable = None
        if requires != "unknown" and cursor is not None and cursor.kind == K.VAR_DECL:
            variable = {
                "name": _qualified_name(cursor),
                "scope": _scope(cursor),
                "thread_local": cursor.tls_kind != cindex.TLSKind.NONE,
                **self._initialization(cursor),
            }
        return {
            **(point or {}),
            "requires": requires,
            "message": diagnostic.spelling,
            "variable": variable,
        }

    def _initialization(self, cursor):
        # constexpr and constinit objects are constant-initialized by language rule.
        if _CONSTANT_KEYWORDS & {token.spelling for token in cursor.get_tokens()}:
            return {"constant": True, "constructor": None}
        return {"constant": False, "constructor": self._selected_constructor(cursor)}

    def _selected_constructor(self, cursor):
        """Describe the constructor a plain constructor initializer calls.

        Clang maps CXXConstructExpr to CALL_EXPR. None means the initializer is
        not a plain constructor call (aggregate, array literal, ...). In the
        result, a "constexpr" of None means defaulted, implicit or without
        tokens, so only the compiler's constant evaluator can decide.
        """
        node = cindex.Cursor.from_cursor_result(
            self.analyzer.var_initializer(cursor), cursor
        )
        while node is not None and node.kind in _INITIALIZER_WRAPPERS:
            children = [
                child for child in node.get_children() if child.kind != K.TYPE_REF
            ]
            if len(children) != 1:
                return None
            node = children[0]
        if node is None or node.kind != K.CALL_EXPR:
            return None
        constructor = node.referenced
        if constructor is None or constructor.kind != K.CONSTRUCTOR:
            return None
        declarations = {constructor, constructor.get_definition()} - {None}
        keywords = {
            token.spelling
            for declaration in declarations
            for token in declaration.get_tokens()
        }
        if keywords & {"constexpr", "consteval"}:
            constexpr = True
        elif not keywords or self.analyzer.defaulted_method(constructor):
            # Instantiations from system headers carry no tokens, and defaulted
            # or implicit constructors may be constexpr without saying so.
            constexpr = None
        else:
            constexpr = False
        return {"name": _qualified_name(constructor), "constexpr": constexpr}

    def _pragma_events(self, file):
        """Cached (offset, action, warning group) of the diagnostic pragmas in `file`.

        Raw tokens do not depend on the translation unit; a file that cannot be
        tokenized reports an unverifiable event instead of a clean result.
        """
        if file in self.analyzer.pragma_events:
            return self.analyzer.pragma_events[file]
        events = ()
        try:
            data = Path(file).read_bytes()
            if _PRAGMA_HINT.search(data):
                tokens = list(
                    self.unit.get_tokens(
                        extent=self.unit.get_extent(file, (0, len(data)))
                    )
                )
                words = [token.spelling for token in tokens]
                events = []
                for index, word in enumerate(words):
                    if word == "pragma":
                        parsed = _diagnostic_pragma(words[index + 1 : index + 5])
                    elif word == "_Pragma":
                        # _Pragma ( "clang diagnostic ignored \"...\"" )
                        literal = next(
                            (
                                item
                                for item in words[index + 1 : index + 4]
                                if item.startswith('"')
                            ),
                            None,
                        )
                        if literal is None:
                            continue
                        parsed = _diagnostic_pragma(
                            literal[1:-1].replace('\\"', '"').split()
                        )
                    else:
                        continue
                    if parsed:
                        events.append((tokens[index].location.offset, *parsed))
                events = tuple(events)
        except (
            OSError,
            ValueError,
            RuntimeError,
            AssertionError,
            cindex.LibclangError,
        ):
            events = ((0, "unverifiable", None),)
        self.analyzer.pragma_events[file] = events
        return events

    def _skipped_ranges(self, file):
        """Offset ranges of `file` that inactive conditionals skip in this unit."""
        handle = cindex.File.from_name(self.unit, file)
        if handle is None:
            return ()
        pointer = self.analyzer.skipped_ranges(self.unit, handle)
        try:
            if not pointer:
                return ()
            listing = pointer.contents
            return tuple(
                (item.start.offset, item.end.offset)
                for item in listing.ranges[: listing.count]
            )
        finally:
            self.analyzer.dispose_ranges(pointer)

    def _position(self, chain):
        """The inclusion points from the main file down to a file, as a sort key."""
        return tuple(
            (self.path(point.file.name), point.offset)
            if point.file is not None
            else ("", -1)
            for point in reversed(chain)
        )

    def suppressed(self, files):
        """Pragmas that hide the rule's evidence in `files` and what they affect.

        Inclusion chains order the files of a unit: the main file starts every
        chain and an included file sits at the point its includer enters it. A
        pragma active until the end of its file stays active for the rest of
        the unit, so every file not entirely before that point is unverified; a
        pragma closed by ``pop`` affects its own file and the files entered
        from it while active. A ``pop`` written in another file is not tracked,
        so it does not restore coverage.
        """
        chains = None
        found = []
        for file in sorted(files & self.observed):
            events = self._pragma_events(file)
            if not events:
                continue
            intervals = _suppression_intervals(events, self._skipped_ranges(file))
            if not intervals:
                continue
            if chains is None:
                chains = {
                    self.main: [()],
                    **{
                        path: [self._position(chain) for chain in entries]
                        for path, entries in self.chains.items()
                    },
                }
            # The pragma acts in every inclusion of its file; the first one
            # stands for them all.
            base = min(chains[file])
            depth = len(base)
            affected = {file}
            for path, keys in chains.items():
                for key in keys:
                    if len(key) <= depth or key[:depth] != base:
                        continue
                    if any(
                        start <= key[depth][1]
                        and (stop is None or key[depth][1] < stop)
                        for start, stop in intervals
                    ):
                        affected.add(path)
            if intervals[-1][1] is None:
                end = base + ((file, _MAX_OFFSET),)
                affected.update(
                    path
                    for path, keys in chains.items()
                    if min(keys) + ((path, _MAX_OFFSET),) > end
                )
            found.append(
                {
                    **self.position(self.unit.get_location(file, intervals[0][0])),
                    "open": intervals[-1][1] is None,
                    "unverifiable": any(
                        action == "unverifiable" for _, action, _ in events
                    ),
                    "affects": sorted(affected & files),
                }
            )
        return found

    def declarations(self, headers, entry):
        """Collect naming facts: namespace-scope declarations and macro
        definitions of ``headers``, and the definition of ``main`` if asked."""
        result = {"entities": [], "macros": [], "main": None}
        kind_of, location_of = self.kind_of, self.analyzer.cursor_location
        # Only namespaces and linkage specifications enclose namespace scope.
        pending = [
            (node, False) for node in reversed(children(self.unit.cursor, self.unit))
        ]
        while pending:
            cursor, nested = pending.pop()
            kind_id = kind_of(cursor)
            if kind_id in _SCOPES:
                kind = kind_from(kind_id)
                if kind == K.LINKAGE_SPEC or cursor.spelling:
                    pending.extend(
                        (child, nested or kind == K.NAMESPACE)
                        for child in reversed(children(cursor, self.unit))
                    )
                    continue
            file = self.file_at(location_of(cursor))
            point = None if file is None else self.point_here(file)
            if (
                entry
                and not nested
                and kind_id == _FUNCTION
                and cursor.spelling == "main"
                and cursor.is_definition()
            ):
                result["main"] = point
            if file is None or file not in headers:
                continue
            kind = kind_from(kind_id)
            if kind == K.MACRO_DEFINITION:
                result["macros"].append({"name": cursor.spelling, **point})
            elif kind in _DECLARATIONS and cursor.linkage not in _INTERNAL:
                chain = _namespaces(cursor)
                if chain is not None:
                    result["entities"].append(
                        {
                            "kind": kind.name,
                            "name": cursor.spelling,
                            "namespaces": chain,
                            # Signatures tell overloads apart; other entities
                            # are identified by their qualified name.
                            "usr": cursor.get_usr() if kind in _FUNCTIONS else "",
                            # A tag that is only declared does not make the
                            # entity this component's own.
                            "definition": cursor.is_definition()
                            or kind in {K.TYPEDEF_DECL, K.TYPE_ALIAS_DECL},
                            "tag": kind in _TAGS,
                            **point,
                        }
                    )
        return result

    def diagnostics(self, routed=None):
        """Warning and error diagnostics; `routed` receives global-object facts."""
        diagnostics = []
        for diagnostic in self.unit.diagnostics:
            if diagnostic.severity < cindex.Diagnostic.Warning:
                continue
            if (
                routed is not None
                and diagnostic.severity == cindex.Diagnostic.Warning
                and diagnostic.option == _GLOBAL_OBJECT_OPTION
            ):
                point = self.position(diagnostic.location)
                routed.append(self._global_object(diagnostic, point))
                continue
            item = {
                "severity": "error"
                if diagnostic.severity >= cindex.Diagnostic.Error
                else "warning",
                "message": diagnostic.spelling,
            }
            if point := self.position(diagnostic.location):
                item["location"] = point
            diagnostics.append(item)
        return diagnostics

    def isolation_chain(self, file):
        """Evidence from the main file down to the first inclusion of `file`."""
        evidence = []
        for include in self.chains.get(file, [[]])[0]:
            point = self.position(include)
            if point is None:
                evidence.append({"kind": "forced_include", "target": file})
                break
            if point["file"] == self.main:
                evidence.append({"kind": "virtual_translation_unit", "target": file})
                break
            evidence.append({**point, "target": file})
            file = point["file"]
        return list(reversed(evidence))

    def forced_includes(self):
        """Files entered without an include directive, i.e. by -include/-imacros."""
        return sorted(
            file
            for file, chains in self.chains.items()
            if any(self.position(chain[0]) is None for chain in chains)
        )

    def isolation(self):
        """Facts of a virtual translation unit that only includes one header."""
        diagnostics = self.diagnostics()
        errors = [item for item in diagnostics if item["severity"] == "error"]
        self.collect_chains()
        first = errors[0] if errors else {}
        return {
            "ok": not errors,
            "main_file": self.main,
            "observed": sorted(self.observed),
            "errors": errors,
            "include_chain": self.isolation_chain(first["location"]["file"])
            if "location" in first
            else [],
            "forced_includes": self.forced_includes(),
        }

    def facts(
        self,
        headers,
        clients,
        capture_first_token,
        layout_files=(),
        use_files=(),
        global_objects=False,
        pragma_files=frozenset(),
        naming=frozenset(),
        entry=False,
        reference_files=frozenset(),
        literal_files=frozenset(),
        first_include=False,
    ):
        objects = [] if global_objects else None
        diagnostics = self.diagnostics(objects)
        ok = not any(item["severity"] == "error" for item in diagnostics)
        self.collect_chains()
        if ok:
            self.collect(
                headers,
                clients,
                layout_files,
                use_files,
                reference_files=reference_files,
                literal_files=literal_files,
            )
            order_evidence(
                self.includes,
                self.inheritance,
                self.references,
                self.chains,
                self.position,
            )
        result = {
            "ok": ok,
            "main_file": self.main,
            "observed": sorted(self.observed),
            "includes": [edge for _, edge in self.includes],
            "references": [use for _, use, _ in self.references],
            "inheritance": [edge for _, edge in self.inheritance],
            "layout_functions": self.layout_functions,
            "layout_usings": self.layout_usings,
            "literals": self.literals,
            "diagnostics": diagnostics,
            "gaps": self.gaps,
        }
        if global_objects:
            result["global_objects"] = objects
            if pragma_files:
                result["suppressed"] = self.suppressed(pragma_files)
        if ok and (naming or entry):
            result["naming"] = self.declarations(naming, entry)
        if ok and self.tracked:
            entities, gaps = collect_entities(
                self, self.tracked, self.chains, self.records
            )
            result["entities"] = entities
            result["entity_gaps"] = gaps
        if ok and (capture_first_token or first_include):
            token, directive = self.first_tokens()
            if token:
                leading = next(
                    (
                        include
                        for _, include in self.includes
                        if include["file"] == self.main
                        and include["offset"] == token["offset"]
                    ),
                    None,
                )
                if capture_first_token:
                    result["first_token"] = token
                    if leading is not None:
                        leading["directive"] = directive
                if first_include:
                    # The header the unit includes before anything else, when
                    # its first token is that include directive.
                    result["first_include"] = (
                        leading["target"]
                        if leading is not None and directive == "include"
                        else None
                    )
        return result
