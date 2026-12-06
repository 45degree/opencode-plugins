"""Marked C procedural interface layers (Large-Scale C++ Volume I, 3.11.7).

A ``procedural_interfaces.<layer>`` table maps each interface component to the
C++ component it translates.  The rule verifies that the two sides stay
physically separate, that the mapping is one-to-one, that the components of a
layer do not include each other, and that every interface header parses as C
in a compile context that a C client really uses.
"""

from collections import defaultdict
from itertools import islice
from pathlib import Path

from ..inputs.compilation import Command
from ..inputs.config import Config
from ..reporting.coverage import RuleCoverage
from ..reporting.results import Results, location
from .headers.header_isolation import (
    Context,
    DIAGNOSTIC_LIMIT,
    context_of,
)


RULE = "procedural_interface"
LAYER_MESSAGE = (
    "Components of the same procedural interface layer must not include each other."
)
SEPARATION_MESSAGE = (
    "An underlying component must not include a header of the procedural interface "
    "layer; the interface stays physically separate from the components it insulates."
)
C_PARSE_MESSAGE = "The interface header does not parse as C."
MAPPING_MESSAGES = {
    "shared_counterpart": "Two interface components of a layer declare the same "
    "underlying component; the mapping must be one-to-one.",
    "interface_counterpart": "The declared underlying component is itself an interface "
    "component; an interface translates a C++ component.",
}


def selected(config: Config) -> dict[str, tuple[str, str]]:
    """The interface components the rule applies to, with layer and counterpart."""
    return {
        component: mapping
        for component, mapping in config.interfaces.items()
        if config.in_scope(RULE, component)
    }


def _declaration(config: Config, component: str) -> dict:
    """Locate the layer entry that declares `component` as an interface."""
    layer, _ = config.interfaces[component]
    return {
        "component": component,
        "field": f"procedural_interfaces.{layer}.components.{component}",
    }


def check_mapping(config: Config, results: Results) -> None:
    """Validate the declared mapping of the interface layers (section 3.11.7.8).

    These findings rest on the declaration alone, so like declared dependency
    cycles they locate a TOML field instead of a source line.
    """
    config_file = str(config.config_file)
    declared = defaultdict(list)
    for name, (layer, counterpart) in config.interfaces.items():
        declared[layer, counterpart].append(name)
    for (layer, counterpart), names in sorted(declared.items()):
        # Distinct instantiations of a declared class template share the
        # template legitimately (section 3.11.7.16).
        templates = config.template_counterparts.get(layer, ())
        if len(names) < 2 or counterpart in templates:
            continue
        declarations = [_declaration(config, name) for name in sorted(names)]
        for declaration in declarations:
            name = declaration["component"]
            if not config.in_scope(RULE, name):
                continue
            results.finding(
                RULE,
                name,
                {"file": config_file, "field": declaration["field"]},
                MAPPING_MESSAGES["shared_counterpart"],
                {
                    "kind": "shared_counterpart",
                    "layer": layer,
                    "counterpart": counterpart,
                    "declarations": declarations,
                },
                [],
                f"shared_counterpart {layer}.{counterpart}",
            )
    for name, (layer, counterpart) in sorted(config.interfaces.items()):
        if counterpart not in config.interfaces or not config.in_scope(RULE, name):
            continue
        declaration = _declaration(config, name)
        results.finding(
            RULE,
            name,
            {"file": config_file, "field": declaration["field"]},
            MAPPING_MESSAGES["interface_counterpart"],
            {
                "kind": "interface_counterpart",
                "layer": layer,
                "counterpart": counterpart,
                "declarations": [declaration, _declaration(config, counterpart)],
            },
            [],
            f"interface_counterpart {layer}.{counterpart}",
        )


def expected_files(
    config: Config, interfaces: dict[str, tuple[str, str]]
) -> tuple[set[Path], set[Path]]:
    """Sources and headers whose includes the rule inspects.

    These are the files of the interface components and of the components they
    translate; the includes of both sides carry the evidence.
    """
    components = set(interfaces) | {underlying for _, underlying in interfaces.values()}
    sources = {path for path, owner in config.sources.items() if owner in components}
    headers = {path for path, owner in config.headers.items() if owner in components}
    return sources, headers


def c_headers(config: Config, interfaces: dict[str, tuple[str, str]]) -> set[Path]:
    """Standalone headers of the interface components; these must parse as C."""
    return {
        path
        for path, owner in config.headers.items()
        if owner in interfaces and config.standalone(path)
    }


def gap(code, header, message, entries=()):
    """A coverage diagnostic of the rule, shaped like the other rules' gaps."""
    diagnostic = {
        "rule": RULE,
        "code": code,
        "file": str(header),
        "message": message,
    }
    if entries:
        diagnostic["compile_entries"] = sorted(set(entries))
    return diagnostic


def _verify_as_c(
    config: Config, header, context, entries, results, diagnostics, outcome
) -> bool:
    """Check `header` as the only include of a virtual C unit under `context`.

    ``outcome`` is the result of that parse: the facts of the unit with no
    error, or ``None`` and the message of the ``ValueError`` it raised.
    Records a finding when the header fails as C and a gap when the parse says
    nothing about the header; returns whether the parse was conclusive.
    """
    stripped, error = outcome
    if error is not None:
        diagnostics.append(
            gap(
                "c_parse_failed",
                header,
                f"The virtual C translation unit could not be analyzed: {error}.",
                entries,
            )
        )
        return False
    if str(header) not in stripped["observed"]:
        # Nothing was entered, so there is no evidence about the header.
        diagnostics.append(
            gap(
                "c_parse_failed",
                header,
                "The virtual C translation unit did not enter the header.",
                entries,
            )
        )
        return False
    errors = [item for item in stripped["errors"] if "location" in item]
    if not errors:
        if not stripped["errors"]:
            return True
        # Only the command itself failed, e.g. on an unsupported flag.
        diagnostics.append(
            gap(
                "c_parse_failed",
                header,
                "The virtual C translation unit failed outside the header: "
                + "; ".join(item["message"] for item in stripped["errors"]),
                entries,
            )
        )
        return False
    results.finding(
        RULE,
        config.headers[header],
        errors[0]["location"],
        C_PARSE_MESSAGE,
        {
            "kind": "c_parse",
            "header": str(header),
            "layer": config.interfaces[config.headers[header]][0],
            "diagnostics": errors[:DIAGNOSTIC_LIMIT],
            "error_count": len(errors),
            "include_chain": stripped["include_chain"],
            "withheld_preincludes": list(context.preincludes),
        },
        entries,
        str(header),
    )
    return True


def check(
    config: Config,
    parse,
    entered: list[tuple[Command, list[str]]],
    observed: set[Path],
    results: Results,
    coverage: RuleCoverage,
) -> list[dict]:
    """Check the mapping and verify interface headers in a virtual C unit.

    `entered` holds (command, observed files) for every compile command whose
    translation unit was read, successful or not: a C client that fails on the
    header is still the context that shows why the header is not C.
    ``parse`` takes ``(context, arguments, header)`` requests and returns an
    iterator over their results in request order: the facts of the virtual
    unit with no error, or ``None`` and the message of the ``ValueError`` it
    raised.  It is pulled while the headers are judged, so that the pool
    keeps parsing ahead.
    """
    check_mapping(config, results)
    interfaces = selected(config)
    coverage.sources, coverage.headers = expected_files(config, interfaces)
    headers = c_headers(config, interfaces)
    contexts: dict[tuple, Context] = {}
    entries: dict[tuple, list[int]] = defaultdict(list)
    observers: dict[Path, set[tuple]] = defaultdict(set)
    for command, files in entered:
        context = context_of(command)
        if context is None or context.language != "c":
            continue
        contexts.setdefault(context.key, context)
        entries[context.key].extend(command.entries)
        for header in headers.intersection(map(Path, files)):
            observers[header].add(context.key)
    parses = parse(
        (contexts[key], contexts[key].stripped, header)
        for header in sorted(headers)
        for key in sorted(observers[header])
    )
    verified, diagnostics = set(), []
    for header in sorted(headers):
        if not observers[header]:
            diagnostics.append(
                gap(
                    "no_c_compile_context",
                    header,
                    "No compile command that enters the header provides a usable "
                    "C compile context.",
                )
            )
            continue
        keys = sorted(observers[header])
        # The results of one header are judged before the next ones are pulled.
        outcomes = dict(zip(keys, islice(parses, len(keys))))
        conclusive = [
            _verify_as_c(
                config,
                header,
                contexts[key],
                entries[key],
                results,
                diagnostics,
                outcomes[key],
            )
            for key in keys
        ]
        if all(conclusive):
            verified.add(header)
    coverage.verified_headers = (observed - headers) | verified
    coverage.custom_headers = headers
    return diagnostics


def record_includes(
    config: Config,
    owners: dict[str, str],
    facts: dict,
    entries: list[int],
    results: Results,
) -> None:
    """Report includes that violate the physical structure of the interface layers."""
    interfaces = config.interfaces
    underlying = {counterpart for _, counterpart in interfaces.values()}
    for include in facts["includes"]:
        source = owners.get(include["file"])
        target = owners.get(include["target"])
        if not source or not target or source == target:
            continue
        if (
            target in interfaces
            and source in underlying
            and config.in_scope(RULE, target)
        ):
            results.finding(
                RULE,
                target,
                location(include),
                SEPARATION_MESSAGE,
                {
                    "kind": "physical_separation",
                    "layer": interfaces[target][0],
                    "includer": source,
                    "target": include["target"],
                },
                entries,
                f"physical_separation {include['target']}",
            )
        if (
            source in interfaces
            and target in interfaces
            and interfaces[source][0] == interfaces[target][0]
            and config.in_scope(RULE, source)
        ):
            results.finding(
                RULE,
                source,
                location(include),
                LAYER_MESSAGE,
                {
                    "kind": "layer_include",
                    "layer": interfaces[source][0],
                    "target_component": target,
                    "target": include["target"],
                },
                entries,
                f"layer_include {include['target']}",
            )
