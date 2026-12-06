"""Cross-translation-unit lookup of entity declarations, definitions and owners.

Rules about declarations and definitions (component properties 2, 3 and 4,
friends, private entities and protocol classes) need to find, for an entity
seen in one translation unit, where the other units declare or define it and
which component claims it.  The Clang AST of a translation unit is released
as soon as its facts are consumed, so this module keeps plain snapshots only:
:func:`snapshots` takes them, :class:`EntityIndex` keeps them.

An observation made in one translation unit is associated with one made in
another only when they name the same entity (Clang identity), have the same
canonical type, have the same linkage language where that language identifies
functions, and were compiled under configurations that can be linked into one
program.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from ..inputs.compilation import Command, input_language
from .entities import FUNCTION_KINDS, RECORD_KINDS, Declaration, EntityFacts


C, CXX = "C", "C++"
# Options that select the object format; units built for different ones do not link.
_TARGET_OPTIONS = {"-target": "-target", "--target": "-target", "-arch": "-arch"}
_BITS = {"-m32": "32", "-m64": "64", "-mx32": "32"}
# Tags only own an entity once they are defined; an opaque declaration names a type.
_TAG_KINDS = RECORD_KINDS | {"ENUM_DECL"}
_MACRO_OPTIONS = ("-D", "-U")


def _macro(macros: dict, option: str, text: str) -> None:
    name, separator, value = text.partition("=")
    macros[name] = None if option == "-U" else value if separator else "1"


def _language(command: Command) -> str:
    """Return the linkage language of declarations outside a linkage specification.

    This is the language the driver compiles the input with, as
    :func:`cpp_arch_check.inputs.compilation.input_language` infers it.  An input in
    neither C nor C++ is taken as C++.
    """
    for position, argument in enumerate(command.arguments[1:], 1):
        if (
            not argument.startswith("-")
            and (command.directory / argument).resolve() == command.source
        ):
            return C if input_language(command.arguments, position) == "c" else CXX
    return CXX


def context_order(context: "Context") -> tuple:
    """A deterministic ordering key for compile configurations.

    Macro values may be absent (``-UNAME``) or strings (``-DNAME=value``), so
    the fields are not comparable on their own.  A missing value sorts first
    and the presence flag keeps it apart from an empty value, without dropping
    any setting from the key.
    """
    return (
        tuple((name, value is not None, value or "") for name, value in context.macros),
        context.target,
        context.language,
    )


@dataclass(frozen=True)
class Context:
    """The parts of a compile command that decide whether two units can be linked.

    `macros` holds (name, value) pairs where a value of ``None`` undefines the
    macro and ``"1"`` is the value of a definition without one; `target` holds
    (option, value) pairs such as ``("-target", "x86_64-pc-linux-gnu")`` or
    ``("-m", "32")``.  Configurations order by :func:`context_order`.
    """

    macros: tuple[tuple[str, str | None], ...]
    target: tuple[tuple[str, str], ...]
    language: str

    def __lt__(self, other: "Context") -> bool:
        # Any sort of contexts goes through the comparable key.
        return context_order(self) < context_order(other)

    @staticmethod
    def _macro_flag(name: str, value: str | None) -> str:
        """The switch that defines `name` to `value` (``-D`` without a value is ``1``)."""
        return f"-U{name}" if value is None else f"-D{name}={value}"

    @staticmethod
    def _target_flag(option: str, value: str) -> str:
        return f"-m{value}" if option == "-m" else f"{option} {value}"

    def flags(self) -> list[str]:
        """The command-line form of the configuration, for reports.

        The target triple comes from the build toolchain, not from the project,
        so it stays out of the reported switches; conflicts still compare it.
        """
        flags = [self._macro_flag(name, value) for name, value in self.macros]
        flags.extend(
            self._target_flag(option, value)
            for option, value in self.target
            if option != "-target"
        )
        return sorted(flags)

    def conflicts(self, other: "Context") -> list[str]:
        """Return the settings that both configurations define with different values.

        A macro defined with different values, or defined in one configuration
        and undefined in the other, and a target option with different values
        each make the configurations mutually exclusive.
        """
        macros, target = dict(other.macros), dict(other.target)
        conflicts = [
            f"{self._macro_flag(name, value)} against {self._macro_flag(name, macros[name])}"
            for name, value in self.macros
            if name in macros and macros[name] != value
        ]
        conflicts.extend(
            f"{self._target_flag(option, value)} against {self._target_flag(option, target[option])}"
            for option, value in self.target
            if option in target and target[option] != value
        )
        return sorted(conflicts)


def context_of(command: Command) -> Context:
    """Summarize the compile configuration of a database command."""
    macros: dict[str, str | None] = {}
    target: dict[str, str] = {}
    rest = iter(command.arguments[1:])
    for argument in rest:
        if argument in (*_MACRO_OPTIONS, *_TARGET_OPTIONS):
            switch = _TARGET_OPTIONS.get(argument, argument)
            text = next(rest, "")
            if switch in _MACRO_OPTIONS:
                _macro(macros, switch, text)
            else:
                target[switch] = text
        elif argument.startswith(_MACRO_OPTIONS):
            _macro(macros, argument[:2], argument[2:])
        elif argument.startswith("--target="):
            target["-target"] = argument.partition("=")[2]
        elif argument in _BITS:
            target["-m"] = _BITS[argument]
    return Context(
        tuple(sorted(macros.items())), tuple(sorted(target.items())), _language(command)
    )


@dataclass(eq=False, slots=True)
class Site:
    """One declaration of an entity as written in a managed file.

    The same declaration is observed by every translation unit that enters its
    file; `entries` lists the compile entries of those units and `contexts`
    groups them by compile configuration.  Everything is plain data, so the
    AST it was read from can be released.
    """

    usr: str
    first: str
    name: str
    kind: str
    definition: bool
    role: str
    location: dict
    type: str
    canonical_type: str
    language: str
    storage: str
    linkage_spec: str | None
    parent: str
    enclosing: str
    specializes: str
    component: str
    entries: list[int] = field(default_factory=list)
    contexts: dict[Context, list[int]] = field(default_factory=dict)
    # Protocol-relevant shape of a record definition, copied from the AST.
    record: dict | None = None

    @property
    def file(self) -> str:
        return self.location["file"]

    @property
    def order(self) -> tuple:
        return self.file, self.location["offset"]

    @property
    def in_tag(self) -> bool:
        return self.kind in _TAG_KINDS

    @property
    def friend(self) -> bool:
        """Whether the declaration is written inside a record without being a member."""
        return bool(self.enclosing) and not self.parent

    def keys(self) -> set[str]:
        """The identities that relate other declarations of the entity to this one."""
        return {self.usr, self.first}

    def claims(self) -> bool:
        """Whether this header declaration makes its component the entity's owner.

        A forward declaration of a class or enum only names a type, and a
        friend declaration only grants access; neither establishes ownership.
        Other header declarations claim the entity unless they are definitions,
        which makes the component the definer instead of the claimant.
        """
        if self.role != "header" or self.friend:
            return False
        return self.definition if self.in_tag else not self.definition

    def same_entity(self, other: "Site") -> bool:
        """Whether `other` declares the same entity as this site in another unit.

        Identity alone is not enough: the canonical type must match, and
        functions must have the same linkage language, since C and C++
        functions with the same name are different entities.
        """
        if self.canonical_type != other.canonical_type:
            return False
        if self.kind in FUNCTION_KINDS and other.kind in FUNCTION_KINDS:
            return self.language == other.language
        return True

    def add(self, context: Context, entries: list[int]) -> None:
        self.entries.extend(entries)
        self.contexts.setdefault(context, []).extend(entries)

    def evidence(self) -> dict:
        """A serializable description for reports."""
        return {
            "location": dict(self.location),
            "role": self.role,
            "component": self.component,
            "kind": self.kind,
            "definition": self.definition,
            "type": self.type,
            "canonical_type": self.canonical_type,
            "language": self.language,
            "storage": self.storage,
            "compile_entries": sorted(set(self.entries)),
        }


@dataclass(eq=False, slots=True)
class Friend:
    """A ``friend`` declaration as written in a managed file.

    It names the entity granted access and the record granting it.  The target
    is looked up like any other entity; being a friend declaration itself, it
    never claims ownership of the target.  Everything is plain data, so the AST
    it was read from can be released.
    """

    location: dict
    granter: str
    granter_name: str
    component: str
    target_usr: str
    target_first: str
    target_name: str
    target_kind: str
    target_type: str
    target_canonical_type: str
    language: str
    entries: list[int] = field(default_factory=list)
    contexts: dict[Context, list[int]] = field(default_factory=dict)

    def keys(self) -> set[str]:
        return {self.target_usr, self.target_first}

    def same_entity(self, other: Site) -> bool:
        """Whether `other` declares the entity this declaration befriends."""
        if self.target_canonical_type != other.canonical_type:
            return False
        if self.target_kind in FUNCTION_KINDS and other.kind in FUNCTION_KINDS:
            return self.language == other.language
        return True

    def add(self, context: Context, entries: list[int]) -> None:
        self.entries.extend(entries)
        self.contexts.setdefault(context, []).extend(entries)


@dataclass(frozen=True, slots=True)
class Observation:
    """One declaration as a translation unit showed it.

    `site` is the snapshot of the written declaration.  ``usr`` and ``first``
    are the identities this unit gave it: the first unit that saw the written
    declaration may name the entity's first declaration differently.
    """

    site: Site
    usr: str
    first: str

    @property
    def key(self) -> tuple:
        """The written declaration, as the index tells sites apart."""
        return self.site.file, self.site.location["offset"], self.site.kind


def _normalize(type_: str) -> str:
    # C spells an empty parameter list as (void) and C++ as ().
    return type_.replace("(void)", "()")


def snapshot(declaration: Declaration, language: str, component: str) -> Site:
    """Turn a declaration read from a live translation unit into plain data.

    `language` is the language of the translation unit; a linkage
    specification on the declaration overrides it.
    """
    return Site(
        usr=declaration.usr,
        first=declaration.first,
        name=declaration.name,
        kind=declaration.kind,
        definition=declaration.definition,
        role=declaration.role,
        location={
            key: declaration.point[key] for key in ("file", "line", "column", "offset")
        },
        type=declaration.type,
        canonical_type=_normalize(declaration.canonical_type),
        language=declaration.linkage_spec or language,
        storage=declaration.storage,
        linkage_spec=declaration.linkage_spec,
        parent=declaration.parent,
        enclosing=declaration.enclosing,
        specializes=declaration.specializes,
        component=component,
        record=declaration.record,
    )


def snapshots(
    command: Command, facts: EntityFacts, owners: dict[str, str]
) -> tuple[list[Observation], list[Friend]]:
    """Copy what a translation unit shows in managed files into plain data.

    Called while the unit is alive; the observations and friends then outlive
    it.  ``owners`` maps every managed file to its component.
    """
    language = context_of(command).language
    observations = [
        Observation(
            snapshot(declaration, language, owners[declaration.point["file"]]),
            declaration.usr,
            declaration.first,
        )
        for declaration in facts.declarations
    ]
    friends = []
    for grant in facts.friends:
        point = grant.location
        if point["file"] not in owners:
            continue
        friends.append(
            Friend(
                location=dict(point),
                granter=grant.granter,
                granter_name=grant.granter_name,
                component=owners[point["file"]],
                target_usr=grant.target_usr,
                target_first=grant.target_first,
                target_name=grant.target_name,
                target_kind=grant.target_kind,
                target_type=grant.target_type,
                target_canonical_type=_normalize(grant.target_canonical_type),
                language=grant.linkage_spec or language,
            )
        )
    return observations, friends


class EntityIndex:
    """Declarations of every analyzed translation unit, keyed by entity identity.

    The index owns no AST: :func:`snapshots` copies the facts of a unit into
    observations while it is alive, and :meth:`observe` adds them to the
    sites.  Lookups return sites that are related by identity and verified to
    be the same entity.
    """

    def __init__(self, config):
        self.owners = {
            str(path): component
            for path, component in (config.headers | config.sources).items()
        }
        self.sites: dict[tuple, Site] = {}
        self._keys: dict[str, set[Site]] = defaultdict(set)
        self.friends: dict[tuple, Friend] = {}

    def observe(
        self,
        context: Context,
        entries: list[int],
        observations: list[Observation],
        friends: list[Friend],
    ) -> None:
        """Record what translation units compiled under `context` showed.

        ``observations`` and ``friends`` are the :func:`snapshots` of one unit
        that the compile entries ``entries`` analyzed.
        """
        entries = list(entries)
        for observation in observations:
            site = self.sites.get(observation.key)
            if site is None:
                self.sites[observation.key] = site = observation.site
            # The first declaration of the entity may differ between units.
            for identity in (observation.usr, observation.first):
                self._keys[identity].add(site)
            site.add(context, entries)
        for friend in friends:
            point = friend.location
            key = (
                point["file"],
                point["offset"],
                friend.target_kind,
                friend.target_usr,
            )
            known = self.friends.get(key)
            if known is None:
                self.friends[key] = known = friend
            known.add(context, entries)

    def related(self, site: Site) -> list[Site]:
        """Return the sites whose own or first identity equals one of `site`'s."""
        found: set[Site] = set()
        for key in site.keys():
            found.update(self._keys.get(key, ()))
        return sorted(found, key=lambda item: (item.order, item.kind))

    def matches(self, site: Site) -> list[Site]:
        """Return the sites that declare the same entity as `site`."""
        return [other for other in self.related(site) if site.same_entity(other)]

    def related_to(self, target) -> list[Site]:
        """Return the sites that declare the entity named by a friend target."""
        found: set[Site] = set()
        for key in target.keys():
            found.update(self._keys.get(key, ()))
        return sorted(
            (site for site in found if target.same_entity(site)),
            key=lambda item: (item.order, item.kind),
        )

    def definitions_of(self, target) -> list[Site]:
        """Return the sites that define the entity named by a friend target."""
        return [site for site in self.related_to(target) if site.definition]

    def owner_components(self, target) -> dict[str, list[Site]]:
        """Return the components whose headers claim the friend target."""
        owners: dict[str, list[Site]] = defaultdict(list)
        for site in self.related_to(target):
            if site.claims():
                owners[site.component].append(site)
        return dict(owners)

    def claimants(self, site: Site) -> dict[str, list[Site]]:
        """Return the components whose headers claim the entity and the claiming sites."""
        owners: dict[str, list[Site]] = defaultdict(list)
        for other in self.matches(site):
            if other.claims():
                owners[other.component].append(other)
        return owners

    def definitions(self, site: Site) -> list[Site]:
        """Return the sites that define the entity declared at `site`."""
        return [other for other in self.matches(site) if other.definition]

    def site(self, location: dict, kind: str) -> Site | None:
        """Return the site copied from one written declaration, if any."""
        return self.sites.get((location.get("file"), location.get("offset"), kind))

    def identity_sites(self, identity: str) -> list[Site]:
        """Return the sites written for one Clang identity."""
        return sorted(self._keys.get(identity, ()), key=lambda site: site.order)
