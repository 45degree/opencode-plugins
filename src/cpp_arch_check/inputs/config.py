from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any

from .conventions import Convention, parse_conventions


RULE_SECTIONS = {
    "own_header_first": ["1.6.1"],
    "component_cycles": ["2.2.24", "2.6"],
    "transitive_include": ["2.6"],
    "external_definition_declared": ["1.6.2"],
    "cross_component_definition": ["1.6.3"],
    "cross_component_friends": ["2.6"],
    "local_redeclaration": ["1.11.1"],
    "header_isolation": ["2.6"],
    "dependency_graph": ["1.10", "2.2.24", "2.8", "2.9", "2.16"],
    "include_policy": ["2.8", "2.9", "2.16"],
    "include_layout": ["1.5", "2.5", "2.6", "2.15"],
    "source_layout": ["2.4", "2.5", "2.6"],
    "include_guards": ["1.5", "2.6", "2.15"],
    "naming": ["2.2.23", "2.4", "2.10", "2.12", "2.15"],
    "directory_layout": ["2.8"],
    "application": ["2.13"],
    "procedural_interface": ["3.11.7"],
    "component_boundaries": ["2.6", "2.7"],
    "dynamic_global_initialization": ["2.6"],
    "test_drivers": ["2.14"],
    "protocol_class": ["1.7.5", "3.11.7"],
}
_RULE_OPTIONS = {
    "include_guards": {"pragma_once", "pattern", "external_guards"},
    "local_redeclaration": {"strict"},
    "test_drivers": {"count", "suffix", "directory"},
}
# Hints are advisory: they never change the exit status or the coverage of a
# deterministic rule.  Each one is selected independently.
HINT_SECTIONS = {
    "unnecessary_includes": ["2.6"],
    "header_coupling": ["2.6"],
    "multiple_public_classes": ["0.7", "2.4.9", "3.3.1"],
    "interface_differences": ["3.9.2"],
    "test_resources": ["2.14.6"],
    "reachability": ["2.6"],
}
GUARD_PLACEHOLDERS = ("STEM", "stem", "FILE", "file")

# Headers parsed on their own unless a component overrides their kind.
STANDALONE_SUFFIXES = {".h", ".hh", ".hpp", ".hxx"}
HEADER_KINDS = ("standalone", "fragment")
UNIT_KINDS = ("library", "third_party", "legacy", "application")

INCLUDE_GROUPS = ("package", "group", "external", "standard")
# Header names and resolved-path fragments that identify the C/C++ standard
# library.  Clang's system-header flag supplies the first piece of evidence;
# these conventions separate standard headers from external libraries that are
# also installed as system headers.
STANDARD_HEADERS = (
    "algorithm",
    "any",
    "array",
    "assert.h",
    "atomic",
    "barrier",
    "bit",
    "bitset",
    "cassert",
    "ccomplex",
    "cctype",
    "cerrno",
    "cfenv",
    "cfloat",
    "charconv",
    "chrono",
    "cinttypes",
    "ciso646",
    "climits",
    "clocale",
    "cmath",
    "compare",
    "complex",
    "complex.h",
    "concepts",
    "condition_variable",
    "coroutine",
    "csetjmp",
    "csignal",
    "cstdalign",
    "cstdarg",
    "cstdbool",
    "cstddef",
    "cstdint",
    "cstdio",
    "cstdlib",
    "cstring",
    "ctgmath",
    "ctime",
    "ctype.h",
    "cuchar",
    "cwchar",
    "cwctype",
    "deque",
    "errno.h",
    "exception",
    "execution",
    "expected",
    "fenv.h",
    "filesystem",
    "flat_map",
    "flat_set",
    "float.h",
    "format",
    "forward_list",
    "fstream",
    "functional",
    "future",
    "generator",
    "initializer_list",
    "inttypes.h",
    "iomanip",
    "ios",
    "iosfwd",
    "iostream",
    "iso646.h",
    "istream",
    "iterator",
    "latch",
    "limits",
    "limits.h",
    "list",
    "locale",
    "locale.h",
    "map",
    "math.h",
    "mdspan",
    "memory",
    "memory_resource",
    "mutex",
    "new",
    "numbers",
    "numeric",
    "optional",
    "ostream",
    "print",
    "queue",
    "random",
    "ranges",
    "ratio",
    "regex",
    "scoped_allocator",
    "semaphore",
    "set",
    "setjmp.h",
    "shared_mutex",
    "signal.h",
    "source_location",
    "span",
    "spanstream",
    "sstream",
    "stack",
    "stacktrace",
    "stdalign.h",
    "stdarg.h",
    "stdatomic.h",
    "stdbit.h",
    "stdbool.h",
    "stdckdint.h",
    "stddef.h",
    "stdexcept",
    "stdfloat",
    "stdint.h",
    "stdio.h",
    "stdlib.h",
    "stop_token",
    "streambuf",
    "string",
    "string.h",
    "string_view",
    "syncstream",
    "system_error",
    "tgmath.h",
    "thread",
    "threads.h",
    "time.h",
    "tuple",
    "type_traits",
    "typeindex",
    "uchar.h",
    "unordered_map",
    "unordered_set",
    "utility",
    "valarray",
    "variant",
    "vector",
    "version",
    "wchar.h",
    "wctype.h",
)
STANDARD_DIRS = ("/include/c++/", "/lib/clang/")
LAYOUT_OPTIONS = {
    "include_layout": {
        "angle_brackets": True,
        "directories": False,
        "order": True,
        "alphabetical": True,
        "duplicate": True,
        "groups": list(INCLUDE_GROUPS),
        "standard_headers": list(STANDARD_HEADERS),
        "standard_dirs": list(STANDARD_DIRS),
    },
    "source_layout": {
        "using_outside_function": True,
        "class_inline_definitions": True,
        "qualified_free_definitions": True,
        "declaration_order": True,
    },
}


class OutputConflict(ValueError):
    pass


@dataclass(frozen=True)
class Dependency:
    """A declared direct dependency on a peer unit and the access it grants.

    Section 2.16 separates the edge from the access: a plain entry grants all
    code of the target unit, ``virtual`` grants none and keeps only the edge,
    and ``packages`` or ``components`` narrow the grant to parts of the target.
    """

    unit: str
    field: str
    virtual: bool = False
    packages: tuple[str, ...] = ()
    components: tuple[str, ...] = ()

    def access(self) -> dict:
        """Describe the granted access for the report."""
        if self.virtual:
            return {"kind": "virtual"}
        if not self.packages and not self.components:
            return {"kind": "full"}
        return {
            "kind": "partial",
            "packages": list(self.packages),
            "components": list(self.components),
        }

    def grants(self, component: str, package: str | None) -> bool:
        """Whether the dependent unit may use this component of the target."""
        if self.virtual:
            return False
        return (
            not (self.packages or self.components)
            or component in self.components
            or package in self.packages
        )


@dataclass(frozen=True)
class IncludeGuardOptions:
    pragma_once: bool = True
    pattern: str | None = None
    external_guards: bool = False


@dataclass(frozen=True)
class LocalRedeclarationOptions:
    """Section 1.11.1: ordinary mode needs a use, strict mode does not."""

    strict: bool = False


@dataclass(frozen=True)
class TestDriver:
    """A test driver declared apart from the component it exercises.

    Section 2.14 associates one standalone driver with each component, named
    with a consistent suffix and placed beside the component.  The declaration
    names the component under test explicitly so the driver can be judged as an
    extension of it rather than as production code of its own.
    """

    name: str
    component: str
    sources: tuple[Path, ...]


@dataclass(frozen=True)
class TestDriverOptions:
    """The organization conventions applied to declared test drivers."""

    count: int = 1
    suffix: tuple[str, ...] = (".t.cpp",)
    directory: tuple[str, ...] = ()


@dataclass
class Config:
    database: Path
    output: Path
    config_file: Path
    excluded_dirs: tuple[Path, ...]
    checks: dict[str, frozenset[str]]
    headers: dict[Path, str]
    sources: dict[Path, str]
    own_headers: dict[Path, Path]
    private_patterns: dict[str, tuple[str, ...]]
    packages: dict[str, str | None]
    component_packages: dict[str, str]
    release_units: dict[str, str]
    conventions: dict[str, Convention]
    components: frozenset[str]
    # (level, unit) -> the ``allow`` entries of a unit; a missing key is an
    # undeclared policy and an empty list an explicit ban (section 2.16).
    allowed: dict[tuple[str, str], list[Dependency]]
    root: Path
    layout: dict[str, dict]
    header_pairs: dict[Path, Path]
    fragment_suffixes: tuple[str, ...] = (".inl",)
    header_kinds: dict[Path, str] = field(default_factory=dict)
    include_guards: IncludeGuardOptions = IncludeGuardOptions()
    local_redeclaration: LocalRedeclarationOptions = LocalRedeclarationOptions()
    # Marked C procedural interface components: component -> (layer, underlying).
    interfaces: dict[str, tuple[str, str]] = field(default_factory=dict)
    # Layer -> the underlying class templates whose instantiations each get an
    # interface component (section 3.11.7.16); their mapping may be one-to-many.
    template_counterparts: dict[str, frozenset[str]] = field(default_factory=dict)
    # Subordinate component -> the component it is subordinate to (section 2.7.5).
    subordinates: dict[str, str] = field(default_factory=dict)
    # Component -> the qualified names of the types it marks as protocols
    # (section 1.7.5).  The rule only judges these explicitly marked types.
    protocols: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # Test drivers are owned separately from production sources so their
    # includes can be judged without entering the production graph (2.14).
    test_drivers: dict[str, TestDriver] = field(default_factory=dict)
    test_driver_sources: dict[Path, str] = field(default_factory=dict)
    test_driver_options: TestDriverOptions = TestDriverOptions()
    # Advisory hints are selected apart from deterministic checks.  A hint
    # never contributes to ``report["checks"]``, coverage gaps or the exit code.
    hints: dict[str, frozenset[str]] = field(default_factory=dict)

    def excluded(self, path: Path) -> bool:
        return any(path.is_relative_to(directory) for directory in self.excluded_dirs)

    def in_scope(self, rule: str, component: str) -> bool:
        return component in self.checks.get(rule, ())

    def policy(self, level: str, unit: str) -> list[Dependency] | None:
        """Return what a unit declares at a level, or None when undeclared."""
        return self.allowed.get((level, unit))

    def standalone(self, header: Path) -> bool:
        """Whether the header must parse as the only include of a client."""
        kind = self.header_kinds.get(header)
        if kind is None:
            return header.suffix in STANDALONE_SUFFIXES
        return kind == "standalone"


def _table(value: Any, field: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be a TOML table")
    return value


def _fields(table: dict, allowed: set[str], field: str) -> None:
    unknown = table.keys() - allowed
    if unknown:
        raise ValueError(f"{field} has unknown fields: {', '.join(sorted(unknown))}")


def _strings(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or any(
        type(item) is not str or not item for item in value
    ):
        raise ValueError(f"{field} must be an array of nonempty strings")
    return value


def _named_tables(value: Any, field: str, allowed: set[str]) -> dict:
    tables = _table(value, field)
    for name, definition in tables.items():
        if not name:
            raise ValueError(f"{field} names must be nonempty strings")
        _fields(_table(definition, f"{field}.{name}"), allowed, f"{field}.{name}")
    return tables


def _aggregates(document: dict) -> tuple[dict, dict]:
    """Return package -> group and release unit -> kind.

    Every package group and every standalone package is a release unit; a
    ``release_units`` table only adds attributes to such a unit.
    """
    groups = _named_tables(
        document.get("package_groups", {}), "package_groups", {"allow"}
    )
    packages = _named_tables(
        document.get("packages", {}), "packages", {"group", "allow"}
    )
    units = _named_tables(document.get("release_units", {}), "release_units", {"kind"})
    if packages.keys() & groups.keys():
        raise ValueError("packages and package_groups must not share names")
    membership = {}
    for name, definition in packages.items():
        group = definition.get("group")
        if group is not None and (type(group) is not str or group not in groups):
            raise ValueError(
                f"packages.{name}.group must name a declared package group"
            )
        membership[name] = group
    kinds = {}
    for name, definition in units.items():
        standalone = name in membership and membership[name] is None
        if name not in groups and not standalone:
            raise ValueError(
                f"release_units.{name} must name a package group or a standalone package"
            )
        kind = definition.get("kind", "library")
        if kind not in UNIT_KINDS:
            raise ValueError(
                f"release_units.{name}.kind must be one of {', '.join(UNIT_KINDS)}"
            )
        if kind == "application" and not standalone:
            # Section 2.13: an application has the structure of a standalone package.
            raise ValueError(
                f"release_units.{name}.kind application must name a standalone package"
            )
        kinds[name] = kind
    for name in [*groups, *(p for p, g in membership.items() if g is None)]:
        kinds.setdefault(name, "library")
    return membership, kinds


def resolve_path(root: Path, value: Any, field: str) -> Path:
    if type(value) is not str or not value or "\0" in value:
        raise ValueError(f"{field} must be a nonempty path")
    return (root / value).resolve()


def _selection(
    options: dict, components: set[str], field: str, allow_empty: bool
) -> tuple[frozenset[str], bool]:
    """Return the components an option table selects and whether it defaulted.

    ``except_components`` subtracts from the same selection ``components``
    builds; both must name known components and must not overlap.
    """
    listed = "components" in options
    base = frozenset(
        _strings(options.get("components", sorted(components)), f"{field}.components")
    )
    exceptions = frozenset(
        _strings(options.get("except_components", []), f"{field}.except_components")
    )
    if not exceptions <= components:
        raise ValueError(f"{field}.except_components must select known components")
    if listed and exceptions & base:
        raise ValueError(
            f"{field}.except_components must not overlap {field}.components"
        )
    # With no component declared, a check may only default to all of them.
    defaulted = allow_empty and not listed and not exceptions
    selected = base - exceptions
    if not selected and not defaulted:
        raise ValueError(f"{field} selects no component")
    return selected, defaulted


def _checks(
    document: dict,
    components: set[str],
    allow_empty: bool = False,
    optional: bool = False,
) -> dict[str, frozenset[str]]:
    # Only ownership drafting accepts a configuration without a check table;
    # an advisory-hints-only configuration may omit it as well.
    checks = _table(
        document.get("checks", {} if allow_empty or optional else None), "checks"
    )
    _fields(checks, set(RULE_SECTIONS), "checks")
    enabled = {}
    for rule, options in checks.items():
        field = f"checks.{rule}"
        options = _table(options, field)
        _fields(
            options,
            {"enabled", "components", "except_components"}
            | _RULE_OPTIONS.get(rule, set())
            | set(LAYOUT_OPTIONS.get(rule, ())),
            field,
        )
        switch = options.get("enabled", True)
        if type(switch) is not bool:
            raise ValueError(f"{field}.enabled must be a boolean")
        selected, defaulted = _selection(options, components, field, allow_empty)
        if (not selected and not defaulted) or not selected <= components:
            raise ValueError(f"{field}.components must select known components")
        if switch:
            enabled[rule] = selected
    if not enabled and not allow_empty and not optional:
        raise ValueError("enable at least one check")
    return enabled


def _hints(
    document: dict, components: set[str], allow_empty: bool = False
) -> dict[str, frozenset[str]]:
    """Read the advisory hints, each with its own component selection."""
    tables = _named_tables(
        document.get("hints", {}),
        "hints",
        {"enabled", "components", "except_components"},
    )
    unknown = tables.keys() - HINT_SECTIONS.keys()
    if unknown:
        raise ValueError(f"hints has unknown fields: {', '.join(sorted(unknown))}")
    enabled = {}
    for hint, options in tables.items():
        field = f"hints.{hint}"
        switch = options.get("enabled", True)
        if type(switch) is not bool:
            raise ValueError(f"{field}.enabled must be a boolean")
        selected, defaulted = _selection(options, components, field, allow_empty)
        if (not selected and not defaulted) or not selected <= components:
            raise ValueError(f"{field}.components must select known components")
        if switch:
            enabled[hint] = selected
    return enabled


_PEER = {
    "component": "a component of the same package",
    "package": "a package of the same package group",
    "release_unit": "a release unit",
}
_PART = {"packages": "package", "components": "component"}


def _dependency(value: Any, field: str) -> Dependency:
    """Return the dependency described by one entry of an ``allow`` array."""
    if type(value) is str:
        if not value:
            raise ValueError(f"{field} must be a nonempty unit name")
        return Dependency(value, field)
    entry = _table(value, field)
    _fields(entry, {"unit", "virtual", "packages", "components"}, field)
    unit = entry.get("unit")
    if type(unit) is not str or not unit:
        raise ValueError(f"{field}.unit must be a nonempty string")
    switch = entry.get("virtual", False)
    if type(switch) is not bool:
        raise ValueError(f"{field}.virtual must be a boolean")
    narrowed = {
        key: tuple(sorted(_strings(entry.get(key, []), f"{field}.{key}")))
        for key in _PART
    }
    if switch and (narrowed["packages"] or narrowed["components"]):
        raise ValueError(f"{field} cannot be virtual and narrow access")
    return Dependency(unit, field, switch, narrowed["packages"], narrowed["components"])


def _dependencies(
    config: Config, value: Any, field: str, level: str, name: str
) -> list[Dependency]:
    """Validate the ``allow`` array of a unit against its peers.

    Each entry names a peer at the same aggregation level; narrowing names
    the packages or components of that peer.
    """
    if not isinstance(value, list):
        raise ValueError(f"{field} must be an array")
    package, group = config.component_packages, config.packages
    if level == "component":
        peers = {
            peer for peer in config.components if package.get(peer) == package.get(name)
        }
    elif level == "package":
        peers = {peer for peer, home in group.items() if home == group[name]}
    else:
        peers = config.release_units.keys()
    dependencies = []
    for index, item in enumerate(value):
        entry = f"{field}[{index}]"
        dependency = _dependency(item, entry)
        unit = dependency.unit
        if unit == name:
            raise ValueError(f"{entry} must not name {name} itself")
        if unit not in peers:
            raise ValueError(f"{entry} must name {_PEER[level]}")
        if any(other.unit == unit for other in dependencies):
            raise ValueError(f"{entry} must not name {unit} again")
        if level != "release_unit" and dependency.packages:
            raise ValueError(f"{entry} cannot narrow access to packages")
        if level == "component" and dependency.components:
            raise ValueError(f"{entry} cannot narrow access to a component")
        for key, names, valid in (
            (
                "packages",
                dependency.packages,
                {peer for peer, home in group.items() if home == unit},
            ),
            (
                "components",
                dependency.components,
                {
                    component
                    for component, home in package.items()
                    if home == unit or group[home] == unit
                },
            ),
        ):
            if set(names) - valid:
                raise ValueError(f"{entry}.{key} must name a {_PART[key]} of {unit}")
        dependencies.append(dependency)
    return dependencies


def _layout_options(document: dict) -> dict[str, dict]:
    checks = _table(document.get("checks", {}), "checks")
    parsed = {}
    for rule, defaults in LAYOUT_OPTIONS.items():
        if rule not in checks:
            continue
        options = checks[rule]
        field = f"checks.{rule}"
        resolved = {}
        for name, default in defaults.items():
            value = options.get(name, default)
            if name == "groups":
                value = _strings(value, f"{field}.groups")
                if len(value) != len(INCLUDE_GROUPS) or set(value) != set(
                    INCLUDE_GROUPS
                ):
                    raise ValueError(
                        f"{field}.groups must list each of {', '.join(INCLUDE_GROUPS)} once"
                    )
                value = list(value)
            elif name in {"standard_headers", "standard_dirs"}:
                value = list(_strings(value, f"{field}.{name}"))
            elif type(value) is not bool:
                raise ValueError(f"{field}.{name} must be a boolean")
            resolved[name] = value
        parsed[rule] = resolved
    return parsed


def _include_guard_options(table: Any) -> IncludeGuardOptions:
    field = "checks.include_guards"
    table = _table(table, field)
    switch = table.get("pragma_once", True)
    if type(switch) is not bool:
        raise ValueError(f"{field}.pragma_once must be a boolean")
    external = table.get("external_guards", False)
    if type(external) is not bool:
        raise ValueError(f"{field}.external_guards must be a boolean")
    pattern = table.get("pattern")
    if pattern is not None:
        if type(pattern) is not str or not pattern or "\0" in pattern:
            raise ValueError(f"{field}.pattern must be a nonempty string")
        unknown = set(re.findall(r"\{([^{}]*)\}", pattern)) - set(GUARD_PLACEHOLDERS)
        residue = re.sub(r"\{[^{}]*\}", "", pattern)
        if unknown or "{" in residue or "}" in residue:
            raise ValueError(
                f"{field}.pattern may only use the placeholders "
                + ", ".join(GUARD_PLACEHOLDERS)
            )
    return IncludeGuardOptions(switch, pattern, external)


def _local_redeclaration_options(table: Any) -> LocalRedeclarationOptions:
    field = "checks.local_redeclaration"
    table = _table(table, field)
    strict = table.get("strict", False)
    if type(strict) is not bool:
        raise ValueError(f"{field}.strict must be a boolean")
    return LocalRedeclarationOptions(strict)


def _strings_or_string(
    value: Any, field: str, allow_empty: bool = False
) -> tuple[str, ...]:
    """Read a string or an array of strings."""
    items = [value] if type(value) is str else value
    if type(items) is not list and type(items) is not tuple:
        raise ValueError(f"{field} must be a string or an array of strings")
    if (not items and not allow_empty) or any(
        type(item) is not str or not item or "\0" in item for item in items
    ):
        raise ValueError(f"{field} must contain nonempty strings")
    return tuple(items)


def _test_driver_options(document: dict) -> TestDriverOptions:
    """Return the accepted test-driver organization conventions."""
    field = "checks.test_drivers"
    options = _table(document.get("checks", {}).get("test_drivers", {}), field)
    count = options.get("count", 1)
    if type(count) is not int or count < 1:
        raise ValueError(f"{field}.count must be an integer >= 1")
    suffix = _strings_or_string(options.get("suffix", ".t.cpp"), f"{field}.suffix")
    directory = options.get("directory")
    directories = (
        () if directory is None else _strings_or_string(directory, f"{field}.directory")
    )
    return TestDriverOptions(count, suffix, directories)


def _test_drivers(document: dict, config: Config, registered: set[Path]) -> None:
    """Register test-driver ownership apart from production inputs.

    Drivers are declared in a table of their own; no driver source may also be
    a production input, and no source belongs to two drivers.
    """
    drivers = _named_tables(
        document.get("test_drivers", {}),
        "test_drivers",
        {"component", "sources"},
    )
    for name, definition in drivers.items():
        field = f"test_drivers.{name}"
        component = definition.get("component")
        if type(component) is not str or not component:
            raise ValueError(f"{field}.component must name a declared component")
        if component not in config.components:
            raise ValueError(f"{field}.component must name a declared component")
        sources = tuple(
            resolve_path(config.root, value, f"{field}.sources")
            for value in _strings(definition.get("sources"), f"{field}.sources")
        )
        if not sources:
            raise ValueError(f"{field}.sources must name at least one file")
        for source in sources:
            if source == config.output:
                raise OutputConflict("output conflicts with a test driver input")
            if source in registered:
                raise ValueError(f"duplicate input: {source}")
            registered.add(source)
        config.test_drivers[name] = TestDriver(name, component, sources)
        for source in sources:
            config.test_driver_sources[source] = name


def _interfaces(
    document: dict, components: set[str]
) -> tuple[dict[str, tuple[str, str]], dict[str, frozenset[str]]]:
    """Return interface component -> (layer, underlying) and layer -> templates.

    Each ``procedural_interfaces.<layer>`` table maps the components of one C
    procedural interface layer to the C++ components they translate; a
    component belongs to at most one layer.  ``template_counterparts`` names
    the underlying class templates of the layer whose instantiations each get
    their own interface component (section 3.11.7.16), which is the only way
    a counterpart may be shared.
    """
    layers = _named_tables(
        document.get("procedural_interfaces", {}),
        "procedural_interfaces",
        {"components", "template_counterparts"},
    )
    interfaces, templates = {}, {}
    for layer, definition in layers.items():
        field = f"procedural_interfaces.{layer}.components"
        underlying = set()
        for name, counterpart in _table(
            definition.get("components", {}), field
        ).items():
            item = f"{field}.{name}"
            if name not in components:
                raise ValueError(f"{item} must name a declared component")
            if type(counterpart) is not str or not counterpart:
                raise ValueError(f"{item} must name the underlying component")
            if counterpart not in components:
                raise ValueError(f"{item} must name a declared component")
            if name in interfaces:
                raise ValueError(
                    f"{item} already belongs to layer {interfaces[name][0]}"
                )
            interfaces[name] = (layer, counterpart)
            underlying.add(counterpart)
        field = f"procedural_interfaces.{layer}.template_counterparts"
        declared = _strings(definition.get("template_counterparts", []), field)
        for index, counterpart in enumerate(declared):
            item = f"{field}[{index}]"
            if counterpart not in components:
                raise ValueError(f"{item} must name a declared component")
            if counterpart in declared[:index]:
                raise ValueError(f"{item} must not name {counterpart} again")
            if counterpart not in underlying:
                raise ValueError(
                    f"{item} must name the underlying component of an interface "
                    f"component in layer {layer}"
                )
        if declared:
            templates[layer] = frozenset(declared)
    return interfaces, templates


def _subordinates(config: Config, declared: dict) -> dict[str, str]:
    """Validate the explicit subordinate relations of section 2.7.5.

    Membership is never inferred from a name.  What is checked is that the
    declared parent exists, lies in the same package and is a name prefix of
    the subordinate up to an underscore, which is the convention the book
    relies on to make the hierarchy a tree and to let a grandparent include a
    grandchild directly.
    """
    relations = {}
    for name, parent in declared.items():
        field = f"components.{name}.subordinate_to"
        if type(parent) is not str or not parent:
            raise ValueError(f"{field} must be a nonempty string")
        if parent not in config.components:
            raise ValueError(f"{field} must name a declared component")
        if config.component_packages.get(parent) != config.component_packages.get(name):
            raise ValueError(f"{field} must name a component in the same package")
        if parent == name or not name.startswith(parent + "_"):
            raise ValueError(
                f"{field} must name a component whose name is a prefix of {name}"
            )
        relations[name] = parent

    # A project may opt in to the book's purely nominal subordinate hierarchy
    # (section 2.7.5).  Explicit relations above always win.
    for name in sorted(config.components, key=len):
        if name in relations:
            continue
        package = config.component_packages.get(name)
        if package is None:
            kind = "library"
        else:
            unit = config.packages[package] or package
            kind = config.release_units[unit]
        convention = config.conventions[kind]
        if not convention.infer_subordinates:
            continue
        candidates = [
            parent
            for parent in config.components
            if parent != name
            and config.component_packages.get(parent) == package
            and name.startswith(parent + convention.subordinate_separator)
        ]
        if candidates:
            relations[name] = max(candidates, key=len)
    return relations


def _protocols(document: dict, components: set[str]) -> dict[str, tuple[str, ...]]:
    """Return component -> the qualified names it marks as protocol classes.

    The table is deliberately explicit: a type is only judged when its
    component lists its fully qualified name here.  The same name may not be
    claimed by two components.
    """
    table = _table(document.get("protocols", {}), "protocols")
    declared: dict[str, str] = {}
    protocols = {}
    for component, value in table.items():
        field = f"protocols.{component}"
        if component not in components:
            raise ValueError(f"{field} must name a declared component")
        names = _strings(value, field)
        if len(set(names)) != len(names):
            raise ValueError(f"{field} must not name the same class twice")
        for name in names:
            if name in declared:
                raise ValueError(
                    f"{field} names {name}, already marked by component "
                    f"'{declared[name]}'"
                )
            declared[name] = component
        protocols[component] = tuple(names)
    return protocols


def parse_config(
    document: dict, config_file: Path, output: Path, allow_empty: bool = False
) -> Config:
    """Validate the configuration.

    The checks require named components and an enabled check. Only ownership
    drafting passes ``allow_empty`` to read a configuration that declares
    neither yet; every other rule applies to it unchanged.
    """
    root = config_file.parent
    database = resolve_path(root, document.get("compile_commands"), "compile_commands")
    if output in {database, config_file}:
        raise OutputConflict("output conflicts with the config or compilation database")

    _fields(
        document,
        {
            "version",
            "compile_commands",
            "output",
            "exclude_dirs",
            "fragment_suffixes",
            "checks",
            "conventions",
            "components",
            "packages",
            "package_groups",
            "release_units",
            "procedural_interfaces",
            "protocols",
            "test_drivers",
            "hints",
        },
        "config",
    )
    if type(document.get("version")) is not int or document["version"] != 1:
        raise ValueError("config version must be 1")

    excluded = tuple(
        resolve_path(root, item, "exclude_dirs")
        for item in _strings(document.get("exclude_dirs", []), "exclude_dirs")
    )
    components = _table(
        document.get("components", {} if allow_empty else None), "components"
    )
    if (not components and not allow_empty) or "" in components:
        raise ValueError("declare at least one named component")
    packages, release_units = _aggregates(document)
    hints = _hints(document, frozenset(components), allow_empty)
    config = Config(
        database=database,
        output=output,
        config_file=config_file,
        excluded_dirs=excluded,
        checks=_checks(
            document, frozenset(components), allow_empty, optional=bool(hints)
        ),
        hints=hints,
        headers={},
        sources={},
        own_headers={},
        private_patterns={},
        packages=packages,
        component_packages={},
        release_units=release_units,
        conventions=parse_conventions(document, UNIT_KINDS),
        components=frozenset(components),
        allowed={},
        root=root,
        layout=_layout_options(document),
        header_pairs={},
        fragment_suffixes=tuple(
            dict.fromkeys(
                (
                    ".inl",
                    *_strings_or_string(
                        document.get("fragment_suffixes", []),
                        "fragment_suffixes",
                        allow_empty=True,
                    ),
                )
            )
        ),
    )
    if "include_guards" in document.get("checks", {}):
        config.include_guards = _include_guard_options(
            document["checks"]["include_guards"]
        )
    if "local_redeclaration" in document.get("checks", {}):
        config.local_redeclaration = _local_redeclaration_options(
            document["checks"]["local_redeclaration"]
        )
    if "test_drivers" in document.get("checks", {}):
        config.test_driver_options = _test_driver_options(document)
    config.interfaces, config.template_counterparts = _interfaces(
        document, set(components)
    )
    config.protocols = _protocols(document, set(components))
    registered = {database, config_file}
    subordinate_to = {}

    for name, definition in components.items():
        field = f"components.{name}"
        definition = _table(definition, field)
        _fields(
            definition,
            {
                "headers",
                "sources",
                "own_headers",
                "private_patterns",
                "package",
                "header_kinds",
                "allow",
                "subordinate_to",
            },
            field,
        )
        patterns = tuple(
            _strings(
                definition.get("private_patterns", []), f"{field}.private_patterns"
            )
        )
        if patterns:
            config.private_patterns[name] = patterns
        if "subordinate_to" in definition:
            subordinate_to[name] = definition["subordinate_to"]
        package = definition.get("package")
        if package is not None:
            if type(package) is not str or package not in packages:
                raise ValueError(f"{field}.package must name a declared package")
            config.component_packages[name] = package
        headers, sources = (
            [
                resolve_path(root, value, f"{field}.{kind}")
                for value in _strings(definition.get(kind, []), f"{field}.{kind}")
            ]
            for kind in ("headers", "sources")
        )
        if not headers and not sources:
            raise ValueError(f"{field} must register at least one header or source")
        if output in headers or output in sources:
            raise OutputConflict("output conflicts with a component input")
        for group, owners in ((headers, config.headers), (sources, config.sources)):
            for path in group:
                if config.excluded(path):
                    continue
                if path in registered:
                    raise ValueError(f"duplicate input: {path}")
                registered.add(path)
                owners[path] = name

        own_headers = {}
        for source, header in _table(
            definition.get("own_headers", {}), f"{field}.own_headers"
        ).items():
            source_path = resolve_path(root, source, f"{field}.own_headers source")
            header_path = resolve_path(root, header, f"{field}.own_headers header")
            if (
                source_path not in sources
                or header_path not in headers
                or source_path in own_headers
            ):
                raise ValueError(
                    f"{field}.own_headers must uniquely map this component's sources to its headers"
                )
            own_headers[source_path] = header_path

        for header, kind in _table(
            definition.get("header_kinds", {}), f"{field}.header_kinds"
        ).items():
            header_path = resolve_path(root, header, f"{field}.header_kinds header")
            if header_path not in headers or header_path not in config.headers:
                raise ValueError(
                    f"{field}.header_kinds must name this component's registered headers"
                )
            if kind not in HEADER_KINDS:
                raise ValueError(
                    f'{field}.header_kinds must map headers to "standalone" or "fragment"'
                )
            config.header_kinds[header_path] = kind

        active_headers = [header for header in headers if header in config.headers]
        for source in sources:
            if source not in config.sources:
                continue
            expected = own_headers.get(source)
            if expected is None and len(active_headers) == 1:
                expected = active_headers[0]
            if expected in active_headers:
                # A paired header also anchors definition-order checks, so keep
                # the pairing even when own_header_first itself is disabled.
                config.header_pairs[source] = expected
            elif config.in_scope("own_header_first", name):
                raise ValueError(
                    f"{field}.own_headers needs an unexcluded header for {source}"
                )
            if config.in_scope("own_header_first", name):
                config.own_headers[source] = expected

    config.subordinates = _subordinates(config, subordinate_to)
    _test_drivers(document, config, registered)

    # Dependencies name peers and their parts, so they are validated once
    # every component has its package.
    def declare(table: str, level: str, name: str, definition: dict) -> None:
        if "allow" in definition:
            field = f"{table}.{name}.allow"
            config.allowed[level, name] = _dependencies(
                config, definition["allow"], field, level, name
            )

    for name, definition in components.items():
        declare("components", "component", name, definition)
    for name, definition in document.get("packages", {}).items():
        # A grouped package depends on the other packages of its group; a
        # standalone package is itself a release unit.
        level = "package" if config.packages[name] else "release_unit"
        declare("packages", level, name, definition)
    for name, definition in document.get("package_groups", {}).items():
        declare("package_groups", "release_unit", name, definition)
    return config
