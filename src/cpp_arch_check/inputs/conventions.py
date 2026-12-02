"""Naming and layout conventions of the units of release (sections 2.2.23, 2.4, 2.8, 2.10 to 2.13 and 2.15).

``[conventions]`` describes units that follow the book; the defaults are the
book's own rules. Legacy and third-party units are irregular (section 2.12):
they follow only what ``[conventions.<kind>]`` states for them explicitly.
"""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any


PAIRING = ("off", "same_root", "strict")
_PLACEHOLDERS = {"directory": ("package", "group"), "package_pattern": ("group",)}
_TOGGLES = (
    "package_prefix",
    "namespace",
    "entity_prefix",
    "macro_prefix",
    "unique_names",
    "unique_files",
    "infer_subordinates",
    "private_extra_underscore",
)
_PATTERNS = (
    "group_pattern",
    "package_pattern",
    "standalone_pattern",
    "application_pattern",
)
_TEMPLATES = {
    "component_file": ("package", "base"),
    "entity_pattern": ("base",),
    "macro_pattern": ("component_upper", "package_upper", "base_upper"),
    "test_driver": ("component", "package", "base"),
}

BOOK = {
    "pairing": "same_root",
    "package_prefix": True,
    "namespace": True,
    "entity_prefix": True,
    "macro_prefix": True,
    "unique_names": True,
    "unique_files": True,
    # Section 2.10.2: three lowercase alphanumeric characters.
    "group_pattern": "[a-z][a-z0-9]{2}",
    # Section 2.10.3: the group name and one to three more characters.
    "package_pattern": "{group}[a-z0-9]{1,3}",
    # Section 2.10.3: more than six or exactly three characters, or a single
    # character, an underscore and a letter (m_ and z_ are reserved prefixes).
    "standalone_pattern": "[a-z][a-z0-9]{2}|[a-z][a-z0-9]{6,}|[a-z]_[a-z][a-z0-9]*",
    # Section 2.13: application names are disjoint from library names.
    "application_pattern": "m_[a-z][a-z0-9]*",
    # Section 2.8.1: component files reside in a directory named after the package.
    "directory": "{package}",
    "entry_suffix": ".m.cpp",
    "enterprise_namespace": None,
    "macro_exempt": ("INCLUDED_",),
    # Naming templates.  The defaults reproduce the book's own conventions;
    # a project may replace one without changing the rule implementation.
    "component_file": "{package}_{base}",
    "entity_pattern": None,
    "macro_pattern": None,
    "subordinate_separator": "_",
    "infer_subordinates": False,
    "private_extra_underscore": False,
    "test_driver": None,
}
IRREGULAR = {
    "pairing": "off",
    **dict.fromkeys(_TOGGLES, False),
    **dict.fromkeys(_PATTERNS, None),
    **dict.fromkeys(_TEMPLATES, None),
    "subordinate_separator": "_",
    "directory": None,
    "entry_suffix": None,
    "enterprise_namespace": None,
    "macro_exempt": (),
}
REGULAR_KINDS = ("library", "application")


@dataclass(frozen=True)
class Convention:
    """The resolved conventions of one unit kind; None switches a check off."""

    pairing: str
    package_prefix: bool
    namespace: bool
    entity_prefix: bool
    macro_prefix: bool
    unique_names: bool
    unique_files: bool
    group_pattern: re.Pattern | None
    package_pattern: str | None
    standalone_pattern: re.Pattern | None
    application_pattern: re.Pattern | None
    directory: str | None
    entry_suffix: str | None
    enterprise_namespace: str | None
    macro_exempt: tuple[str, ...]
    component_file: str | None
    entity_pattern: str | None
    macro_pattern: str | None
    subordinate_separator: str
    infer_subordinates: bool
    private_extra_underscore: bool
    test_driver: str | None

    def package_matches(self, group: str) -> re.Pattern | None:
        """Return the package name pattern with ``{group}`` bound to a group."""
        if self.package_pattern is None:
            return None
        return re.compile(self.package_pattern.replace("{group}", re.escape(group)))

    def directory_parts(self, package: str, group: str | None) -> tuple[str, ...]:
        """Return the directory segments a package's files must end with."""
        assert self.directory is not None
        substituted = self.directory.replace("{package}", package).replace(
            "{group}", group or ""
        )
        return tuple(part for part in substituted.split("/") if part)


def _table(value: Any, field: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be a TOML table")
    return value


def _string(value: Any, field: str) -> str:
    if type(value) is not str or not value or "\0" in value:
        raise ValueError(f"{field} must be a nonempty string")
    return value


def _regex(value: str, field: str) -> re.Pattern:
    try:
        return re.compile(value)
    except re.error as error:
        raise ValueError(f"{field} is not a regular expression: {error}") from error


def _checked(table: dict, field: str) -> dict:
    """Validate the fields present in one conventions table."""
    unknown = table.keys() - set(BOOK)
    if unknown:
        raise ValueError(f"{field} has unknown fields: {', '.join(sorted(unknown))}")
    for name in _TOGGLES:
        if name in table and type(table[name]) is not bool:
            raise ValueError(f"{field}.{name} must be a boolean")
    if "pairing" in table and table["pairing"] not in PAIRING:
        raise ValueError(f"{field}.pairing must be one of {', '.join(PAIRING)}")
    for name in _PATTERNS:
        if name not in table:
            continue
        value = _string(table[name], f"{field}.{name}")
        for used in re.findall(r"\{([a-z]+)\}", value):
            if used not in _PLACEHOLDERS.get(name, ()):
                raise ValueError(f"{field}.{name} has unknown placeholder {{{used}}}")
        _regex(value.replace("{group}", "abc"), f"{field}.{name}")
    for name, allowed in _TEMPLATES.items():
        if name not in table or table[name] is None:
            continue
        value = _string(table[name], f"{field}.{name}")
        used = set(re.findall(r"\{([a-z_]+)\}", value))
        unknown = used - set(allowed)
        if unknown:
            raise ValueError(
                f"{field}.{name} has unknown placeholder "
                + ", ".join(f"{{{item}}}" for item in sorted(unknown))
            )
        if name in {"component_file", "test_driver"} and not used:
            raise ValueError(f"{field}.{name} must use a placeholder")
    if "subordinate_separator" in table:
        _string(table["subordinate_separator"], f"{field}.subordinate_separator")
    if "directory" in table:
        directory = _string(table["directory"], f"{field}.directory")
        segments = re.sub(r"\{(package|group)\}", "x", directory).split("/")
        if directory.startswith("/") or "" in segments or ".." in segments:
            raise ValueError(
                f"{field}.directory must be a relative path of {{package}} and "
                "{group} placeholders"
            )
    for name in ("entry_suffix", "enterprise_namespace"):
        if name in table:
            _string(table[name], f"{field}.{name}")
    exempt = table.get("macro_exempt", [])
    if not isinstance(exempt, list) or any(
        type(item) is not str or not item for item in exempt
    ):
        raise ValueError(f"{field}.macro_exempt must be an array of nonempty strings")
    return table


def parse_conventions(document: dict, kinds: tuple[str, ...]) -> dict[str, Convention]:
    """Resolve the conventions of every unit kind present in the configuration."""
    tables = _table(document.get("conventions", {}), "conventions")
    unknown = tables.keys() - set(BOOK) - set(kinds)
    if unknown:
        subject = (
            "unit kinds"
            if all(isinstance(tables[name], dict) for name in unknown)
            else "fields"
        )
        raise ValueError(
            f"conventions has unknown {subject}: {', '.join(sorted(unknown))}"
        )
    shared = _checked(
        {name: tables[name] for name in BOOK if name in tables}, "conventions"
    )
    resolved = {}
    for kind in kinds:
        values = {**BOOK, **shared} if kind in REGULAR_KINDS else dict(IRREGULAR)
        field = f"conventions.{kind}"
        if kind in tables:
            values.update(_checked(_table(tables[kind], field), field))
        compiled = {
            name: _regex(values[name], field) if values[name] is not None else None
            for name in ("group_pattern", "standalone_pattern", "application_pattern")
        }
        resolved[kind] = Convention(
            pairing=values["pairing"],
            **{name: values[name] for name in _TOGGLES},
            **compiled,
            package_pattern=values["package_pattern"],
            directory=values["directory"],
            entry_suffix=values["entry_suffix"],
            enterprise_namespace=values["enterprise_namespace"],
            macro_exempt=tuple(values["macro_exempt"]),
            component_file=values["component_file"],
            entity_pattern=values["entity_pattern"],
            macro_pattern=values["macro_pattern"],
            subordinate_separator=values["subordinate_separator"],
            test_driver=values["test_driver"],
        )
    return resolved


def component_base(config, component: str) -> str:
    """Return the component base name after its package prefix."""
    package = config.component_packages.get(component)
    if package and component.startswith(package + "_"):
        return component[len(package) + 1 :]
    return component


def extra_underscore_private(name: str, base: str) -> bool:
    """Apply the section 2.7.3 extra-underscore convention to a logical name."""
    lower = name.lower()
    if not lower.startswith(base.lower() + "_"):
        return False
    if lower.startswith(("d_", "s_", "e_", "k_")) or lower.endswith("_p"):
        return False
    return True


def join_names(names) -> str:
    """Name components in prose: `` `a` and `b` `` or `` `a`, `b` and `c` ``."""
    names = [f"`{name}`" for name in sorted(names)]
    if len(names) < 2:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def file_point(file: Path) -> dict:
    """Locate a file-level violation at the whole file."""
    return {"file": str(file), "line": 1, "column": 1, "offset": 0}


def _grouped(files: dict[Path, str]) -> dict[str, list[Path]]:
    grouped: dict[str, list[Path]] = defaultdict(list)
    for file, owner in files.items():
        grouped[owner].append(file)
    return grouped


class Conventions:
    """The conventions that apply to the components of one configuration."""

    def __init__(self, config):
        self.config = config
        self.kinds = config.conventions

    def unit(self, component: str) -> str | None:
        """Return the release unit of a component, or None without a package."""
        package = self.config.component_packages.get(component)
        if package is None:
            return None
        return self.config.packages[package] or package

    def kind(self, component: str) -> str:
        unit = self.unit(component)
        # A component without a package is held to the regular rules.
        return self.config.release_units[unit] if unit else "library"

    def of(self, component: str) -> Convention:
        return self.kinds[self.kind(component)]

    @property
    def headers_of(self) -> dict[str, list[Path]]:
        """Registered headers grouped by owning component."""
        return _grouped(self.config.headers)

    @property
    def sources_of(self) -> dict[str, list[Path]]:
        """Registered sources grouped by owning component."""
        return _grouped(self.config.sources)

    @property
    def naming_headers(self) -> frozenset[Path]:
        """Headers whose declarations the naming rule needs from the AST."""
        needed = ("namespace", "entity_prefix", "macro_prefix", "unique_names")
        selected = self.config.checks.get("naming", ())
        return frozenset(
            file
            for file, owner in self.config.headers.items()
            if owner in selected
            and any(getattr(self.of(owner), name) for name in needed)
        )

    @property
    def entry(self) -> bool:
        """Whether entry functions of compiled sources are needed."""
        return "application" in self.config.checks


class ConventionFacts:
    """Declarations, macros and entry functions observed across translation units."""

    def __init__(self):
        # (file, offset, kind, name) and (file, offset) identify observations.
        self.entities: dict[tuple, dict] = {}
        self.macros: dict[tuple, dict] = {}
        # Translation unit main file -> entry function definition and entries.
        self.mains: dict[str, dict] = {}

    def observe(self, facts: dict, entries: list[int]) -> None:
        naming = facts.get("naming")
        if not naming:
            return
        for record in naming["entities"]:
            key = (record["file"], record["offset"], record["kind"], record["name"])
            self._remember(self.entities, key, record, entries)
        for record in naming["macros"]:
            self._remember(
                self.macros, (record["file"], record["offset"]), record, entries
            )
        main = self.mains.setdefault(
            facts["main_file"], {"definition": None, "compile_entries": set()}
        )
        main["compile_entries"].update(entries)
        if naming["main"] is not None:
            main["definition"] = naming["main"]

    @staticmethod
    def _remember(store: dict, key: tuple, record: dict, entries: list[int]) -> None:
        item = store.setdefault(key, {**record, "compile_entries": set()})
        item["compile_entries"].update(entries)
