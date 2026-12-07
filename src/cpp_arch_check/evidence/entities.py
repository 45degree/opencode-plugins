"""Entity facts gathered from one parsed translation unit.

The facts record what the AST shows about externally linkable entities: their
identity, where each declaration and definition is written, the linkage and the
type.  Rules that reason about declarations and definitions (component
properties 2, 3 and 4) share these facts; ownership and exemptions are decided
by the rules, not here.
"""

from dataclasses import dataclass
from itertools import islice
from pathlib import Path
import re

from .cindex_compat import children, cindex, kind_from, specialized_template


K = cindex.CursorKind
EXTERNAL = cindex.LinkageKind.EXTERNAL.name

RECORDS = {
    K.CLASS_DECL,
    K.STRUCT_DECL,
    K.UNION_DECL,
    K.CLASS_TEMPLATE,
    K.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION,
}
FUNCTIONS = {
    K.FUNCTION_DECL,
    K.CXX_METHOD,
    K.CONSTRUCTOR,
    K.DESTRUCTOR,
    K.CONVERSION_FUNCTION,
    K.FUNCTION_TEMPLATE,
}
# The same kinds by the name reported in Declaration.kind.
RECORD_KINDS = frozenset(kind.name for kind in RECORDS)
FUNCTION_KINDS = frozenset(kind.name for kind in FUNCTIONS)
_MEMBERS = RECORDS | FUNCTIONS | {K.VAR_DECL, K.ENUM_DECL, K.UNEXPOSED_DECL}
_ENTITIES = _MEMBERS | {K.CONCEPT_DECL}
_IGNORED = {
    K.FIELD_DECL,
    K.ENUM_CONSTANT_DECL,
    K.PARM_DECL,
    K.TYPEDEF_DECL,
    K.TYPE_ALIAS_DECL,
    K.TYPE_ALIAS_TEMPLATE_DECL,
    K.NAMESPACE,
    K.NAMESPACE_ALIAS,
    K.USING_DIRECTIVE,
    K.USING_DECLARATION,
    K.LINKAGE_SPEC,
    K.TEMPLATE_TYPE_PARAMETER,
    K.TEMPLATE_NON_TYPE_PARAMETER,
    K.TEMPLATE_TEMPLATE_PARAMETER,
    K.CXX_ACCESS_SPEC_DECL,
    K.STATIC_ASSERT,
    K.FRIEND_DECL,
    K.MODULE_IMPORT_DECL,
}
_CONTAINERS = {K.NAMESPACE, K.LINKAGE_SPEC, K.FRIEND_DECL}
_CONTAINER_IDS = frozenset(kind.value for kind in _CONTAINERS)
_SPECIALIZABLE = RECORDS | {K.FUNCTION_DECL, K.CXX_METHOD, K.VAR_DECL, K.UNEXPOSED_DECL}
_WITH_RESULT = {
    K.FUNCTION_DECL,
    K.CXX_METHOD,
    K.CONVERSION_FUNCTION,
    K.FUNCTION_TEMPLATE,
}
_INSTANTIATION_PREFIXES = {"extern", "inline", "constexpr", "static"}
_LINKAGE_SPEC_LANGUAGES = {'"C"': "C", '"C++"': "C++"}
_DEFINITION_SPECIFIER = re.compile(r' = (?:default|delete(?:\("(?:[^"\\]|\\.)*"\))?)$')


def _qualified_name(cursor, leaf: str = "") -> str:
    names = [leaf or cursor.spelling]
    parent = cursor.semantic_parent
    while parent is not None and parent.kind != K.TRANSLATION_UNIT:
        if parent.spelling:
            names.append(parent.spelling)
        parent = parent.semantic_parent
    return "::".join(reversed(names))


@dataclass
class FriendGrant:
    """A ``friend`` declaration written in a tracked file.

    Friend declarations grant access to an entity whose own declaration may
    live in another translation unit.  ``granter`` is the USR of the record
    that contains the declaration and ``target_*`` describes the entity being
    befriended.  The snapshot holds no AST cursor, so the unit can be released.
    """

    location: dict
    granter: str
    granter_name: str
    target_usr: str
    target_first: str
    target_name: str
    target_kind: str
    target_type: str
    target_canonical_type: str
    linkage_spec: str | None


@dataclass
class Declaration:
    """One declaration of an externally linkable entity written in a tracked file.

    ``usr`` identifies the written declaration and ``first`` the first
    declaration of the same entity in this unit; redeclarations share at least
    one of the two.  ``parent`` is the record owning the entity as a member and
    ``enclosing`` the record whose body contains it lexically.
    """

    usr: str
    first: str
    name: str
    spelling: str
    kind: str
    definition: bool
    role: str
    point: dict
    at: cindex.SourceLocation
    type: str
    result_type: str
    storage: str
    linkage_spec: str | None
    canonical_type: str
    parent: str
    enclosing: str
    specializes: str
    instantiation: bool | None
    # Shape of a record definition: its data members, member functions and
    # direct bases.  Plain data so it survives the translation unit.
    record: dict | None = None
    # Position in the observed AST; include order is more reliable than raw
    # source locations when a header is included after a definition.
    order: int = -1

    @property
    def in_class_body(self) -> bool:
        return bool(self.enclosing)

    def precedes(self, other: "Declaration") -> bool:
        """Tell whether this declaration is visible before the other in the unit."""
        if self.order >= 0 and other.order >= 0:
            return self.order < other.order
        return self.at < other.at

    def evidence(self) -> dict:
        return {
            "usr": self.usr,
            "name": self.name,
            "kind": self.kind,
            "definition": self.definition,
            "role": self.role,
            "location": dict(self.point),
            "type": self.type,
            "canonical_type": self.canonical_type,
            "result_type": self.result_type,
            "storage": self.storage,
            "linkage": EXTERNAL,
            "linkage_spec": self.linkage_spec,
            "parent": self.parent,
            "enclosing": self.enclosing,
            "specializes": self.specializes,
        }


class EntityFacts:
    """Declarations of one translation unit with a lookup by entity identity.

    The parsed unit stays referenced because the source locations kept by the
    declarations and the include chains are only valid while it is alive.
    """

    def __init__(
        self,
        declarations: list[Declaration],
        chains: dict,
        unit,
        friends: list[FriendGrant] = (),
    ):
        self.declarations = declarations
        self.chains = chains
        self.unit = unit
        self.friends = list(friends)
        self._index: dict[str, list[Declaration]] = {}
        for declaration in declarations:
            for key in {declaration.first, declaration.usr}:
                self._index.setdefault(key, []).append(declaration)

    def related_key(self, key: str) -> list[Declaration]:
        """Return the tracked declarations whose first or own USR is ``key``."""
        return list(self._index.get(key, ()))

    def related(self, declaration: Declaration) -> list[Declaration]:
        """Return every tracked declaration of the entity, including this one."""
        found = {}
        for key in (declaration.first, declaration.usr):
            for other in self._index.get(key, ()):
                found[id(other)] = other
        return list(found.values())

    def record(self, identity: str) -> Declaration | None:
        return next(
            (
                item
                for item in self._index.get(identity, ())
                if item.kind in RECORD_KINDS
            ),
            None,
        )

    def header_states(self, definition: Declaration, headers: list[str]) -> list[dict]:
        """Describe for each header whether the unit entered it before the definition."""
        states = []
        for path in headers:
            before = False
            for stack in self.chains.get(path, ()):
                # A forced include has no directive; it precedes every source token.
                if stack[-1].file is None or stack[-1] < definition.at:
                    before = True
            states.append(
                {
                    "file": path,
                    "included": path in self.chains,
                    "before_definition": before,
                }
            )
        return states


def _tokens(translation, start: cindex.SourceLocation, span: int, count: int):
    """Return at most ``count`` tokens written from ``start`` in its file."""
    if start.file is None:
        return None
    try:
        path = translation.path(start.file.name)
        end = min(start.offset + span, Path(path).stat().st_size)
        extent = translation.extent(start.file, start.offset, end)
        return list(islice(translation.unit.get_tokens(extent=extent), count))
    except (OSError, ValueError, RuntimeError):
        return None


def _leading_tokens(translation, cursor, count: int) -> list[str] | None:
    tokens = _tokens(translation, cursor.extent.start, 32, count)
    return None if tokens is None else [token.spelling for token in tokens]


def _specialization_suffix(translation, text: "_Text", cursor) -> str:
    """Return the template arguments a specialization writes, such as ``<long>``.

    libclang exposes template arguments only for class specializations, so the
    written text is read between the angle brackets that follow the name.  An
    empty result means the arguments could not be read.
    """
    tokens = _tokens(translation, cursor.location, 96, 24)
    if tokens is None or len(tokens) < 3:
        return ""
    if tokens[0].spelling != cursor.spelling or tokens[1].spelling != "<":
        return ""
    depth = 0
    for token in tokens[2:]:
        if token.spelling == "<":
            depth += 1
        elif token.spelling == ">":
            if not depth:
                return text(
                    cursor.location.file.name,
                    tokens[1].extent.start.offset,
                    token.extent.end.offset,
                )
            depth -= 1
    return ""


def _explicit_instantiation(translation, cursor) -> bool | None:
    """Tell whether a template specialization is an explicit instantiation.

    An explicit instantiation starts with ``template`` followed by the
    specialized entity, while a specialization repeats an empty or non-empty
    template parameter list.  ``None`` means the tokens were not available.
    """
    tokens = _leading_tokens(translation, cursor, 3)
    if not tokens:
        return None
    while tokens and tokens[0] in _INSTANTIATION_PREFIXES:
        tokens = tokens[1:]
    if not tokens or tokens[0] != "template":
        return False
    return len(tokens) < 2 or tokens[1] != "<"


def _linkage_language(translation, cursor) -> str | None:
    tokens = _leading_tokens(translation, cursor, 4) or []
    for token in tokens:
        if token.startswith('"'):
            return _LINKAGE_SPEC_LANGUAGES.get(token)
    return None


class _Text:
    """The bytes of the files whose tokens are inspected, read at most once."""

    def __init__(self, translation):
        self.translation = translation
        self.files: dict[str, bytes] = {}

    def __call__(self, name: str, start: int, end: int) -> str:
        path = self.translation.path(name)
        if path not in self.files:
            try:
                self.files[path] = Path(path).read_bytes()
            except OSError:
                return ""
        return self.files[path][start:end].decode("utf-8", "replace")


_MEMBER_FUNCTIONS = {
    K.CXX_METHOD,
    K.CONSTRUCTOR,
    K.DESTRUCTOR,
    K.CONVERSION_FUNCTION,
    K.FUNCTION_TEMPLATE,
}


def _access(cursor) -> str:
    try:
        return cursor.access_specifier.name.lower()
    except (AttributeError, ValueError):
        return ""


def _call(cursor, name: str) -> bool:
    try:
        return bool(getattr(cursor, name)())
    except (AttributeError, ValueError):
        return False


def _identity(cursor) -> str:
    return cursor.get_usr() if cursor is not None else ""


def _member(translation, cursor) -> dict:
    return {
        "name": cursor.spelling,
        "type": cursor.type.spelling,
        "access": _access(cursor),
        "location": translation.position(cursor.location),
    }


def _record_facts(translation, cursor) -> dict:
    """Snapshot the protocol-relevant shape of a record definition."""
    data_members = []
    methods = []
    bases = []
    start, end = cursor.extent.start, cursor.extent.end
    for child in cursor.get_children():
        kind = child.kind
        if kind in {K.FIELD_DECL, K.VAR_DECL}:
            member = _member(translation, child)
            if member["location"] is None:
                continue
            member["static"] = kind == K.VAR_DECL
            data_members.append(member)
        elif kind == K.CXX_BASE_SPECIFIER:
            point = translation.position(child.location)
            if point is None:
                continue
            referenced = child.referenced
            template = specialized_template(referenced)
            bases.append(
                {
                    "usr": _identity(referenced),
                    "template_usr": _identity(template),
                    "name": child.type.spelling
                    or (_qualified_name(referenced) if referenced else ""),
                    "virtual": _call(child, "is_virtual_base"),
                    "access": _access(child),
                    "location": point,
                }
            )
        elif kind in _MEMBER_FUNCTIONS:
            point = translation.position(child.location)
            if point is None:
                continue
            definition = child.is_definition()
            inside = (
                definition
                and cursor.location.file is not None
                and child.location.file is not None
                and child.location.file.name == cursor.location.file.name
                and start.offset <= child.location.offset < end.offset
            )
            defaulted = _call(child, "is_default_method")
            methods.append(
                {
                    "name": child.spelling,
                    "spelling": _qualified_name(child),
                    "kind": kind.name,
                    "type": child.type.spelling,
                    "virtual": _call(child, "is_virtual_method"),
                    "pure": _call(child, "is_pure_virtual_method"),
                    "static": _call(child, "is_static_method"),
                    "definition": definition,
                    "defaulted": defaulted,
                    "deleted": _call(child, "is_deleted_method"),
                    # A defaulted special member written in the class is an
                    # inline definition even when libclang reports no body.
                    "inline": inside or (defaulted and not child.is_definition()),
                    "access": _access(child),
                    "location": point,
                }
            )
    return {
        "abstract": _call(cursor, "is_abstract_record"),
        "data_members": data_members,
        "methods": methods,
        "bases": bases,
    }


def _friend_targets(cursor):
    """Yield the entities a ``friend`` declaration grants access to."""
    for child in cursor.get_children():
        if child.kind in {K.TYPE_REF, K.TEMPLATE_REF}:
            target = child.referenced
            if target is not None and target.kind in RECORDS:
                yield target
        elif child.kind in FUNCTIONS:
            yield child


def _friend_grant(translation, cursor, target, enclosing, spec) -> FriendGrant | None:
    usr = target.get_usr()
    if not usr or not enclosing:
        return None
    parent = cursor.semantic_parent
    return FriendGrant(
        location=translation.position(cursor.location),
        granter=enclosing[-1],
        granter_name=_qualified_name(parent) if parent is not None else "",
        target_usr=usr,
        target_first=target.canonical.get_usr() or usr,
        target_name=_qualified_name(target),
        target_kind=target.kind.name,
        target_type=target.type.spelling,
        target_canonical_type=target.type.get_canonical().spelling,
        linkage_spec=spec,
    )


def _is_definition(cursor, kind, enclosing) -> bool:
    if cursor.is_definition():
        return True
    if kind != K.FUNCTION_DECL or not enclosing:
        return False
    # libclang misses defaulted and deleted nonmember friends. Print the
    # declaration from the AST so macro-expanded specifiers count as well.
    policy = cindex.PrintingPolicy.create(cursor)
    return bool(_DEFINITION_SPECIFIER.search(cursor.pretty_printed(policy).rstrip()))


def _collect(
    translation, tracked: dict[str, str], records: bool = False
) -> tuple[list[Declaration], list[dict], list[FriendGrant]]:
    declarations = []
    gaps = []
    friends = []
    root = translation.unit.cursor
    # Each node costs two libclang calls, for its location and its file, before
    # a node of a file that is not tracked is dropped.
    kind_of, location_of = translation.kind_of, translation.analyzer.cursor_location
    pending = [(node, (), None) for node in reversed(children(root, translation.unit))]
    languages = {}
    text = _Text(translation)
    sequence = 0
    while pending:
        cursor, enclosing, spec = pending.pop()
        kind_id = kind_of(cursor)
        at = location_of(cursor)
        file = translation.file_at(at)
        if file is None:
            continue
        if file not in tracked and kind_id not in _CONTAINER_IDS:
            continue
        kind = kind_from(kind_id)
        point = translation.point_here(file)
        if kind == K.LINKAGE_SPEC:
            key = (file, point["offset"])
            if key not in languages:
                languages[key] = _linkage_language(translation, cursor)
            spec = languages[key]
        if kind == K.FRIEND_DECL and file in tracked:
            for target in _friend_targets(cursor):
                grant = _friend_grant(translation, cursor, target, enclosing, spec)
                if grant is not None:
                    friends.append(grant)
        if kind in _CONTAINERS:
            pending.extend(
                (child, enclosing, spec)
                for child in reversed(children(cursor, translation.unit))
            )
        if file not in tracked or kind in _IGNORED:
            continue
        if kind in RECORDS:
            pending.extend(
                (child, (*enclosing, cursor.get_usr()), spec)
                for child in reversed(children(cursor, translation.unit))
            )
        if cursor.linkage.name != EXTERNAL:
            continue
        usr = cursor.get_usr()
        if not usr:
            continue
        if kind not in _ENTITIES:
            if cursor.is_definition():
                gaps.append(
                    {
                        **point,
                        "message": f"{kind.name} is an unsupported external definition.",
                    }
                )
            continue
        first = cursor.canonical.get_usr() or usr
        specializes = ""
        if kind in _SPECIALIZABLE:
            template = specialized_template(cursor)
            if template is not None:
                specializes = template.get_usr()
        instantiation = False
        if specializes and kind in RECORDS:
            instantiation = _explicit_instantiation(translation, cursor)
        parent = ""
        if kind in _MEMBERS:
            semantic = cursor.semantic_parent
            if semantic is not None and semantic.kind in RECORDS:
                parent = semantic.get_usr()
        declarations.append(
            Declaration(
                usr=usr,
                first=first,
                name=_qualified_name(
                    cursor,
                    cursor.spelling + _specialization_suffix(translation, text, cursor),
                ),
                spelling=cursor.spelling,
                kind=kind.name,
                definition=_is_definition(cursor, kind, enclosing),
                role=tracked[file],
                point=point,
                at=at,
                type=cursor.type.spelling,
                result_type=cursor.result_type.spelling if kind in _WITH_RESULT else "",
                storage=cursor.storage_class.name if kind == K.VAR_DECL else "",
                linkage_spec=spec,
                canonical_type=cursor.type.get_canonical().spelling,
                parent=parent,
                enclosing=enclosing[-1] if enclosing else "",
                specializes=specializes,
                instantiation=instantiation,
                record=_record_facts(translation, cursor)
                if records and kind in RECORDS and cursor.is_definition()
                else None,
                order=sequence,
            )
        )
        sequence += 1
    return declarations, gaps, friends


def collect(
    translation, tracked: dict[str, str], chains: dict, records: bool = False
) -> tuple[EntityFacts, list[dict]]:
    """Return the declarations written in the tracked files of this translation unit.

    ``tracked`` maps a resolved file path to ``"header"`` or ``"source"``.  The
    second result lists definitions the collector could not classify.
    """
    declarations, gaps, friends = _collect(translation, tracked, records)
    return EntityFacts(declarations, chains, translation.unit, friends), gaps
