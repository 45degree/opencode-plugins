from collections import defaultdict
from pathlib import Path

from ...reporting.results import location
from ..headers.include_guards import scan_file


def _owner(config, path):
    return config.headers.get(path) or config.sources.get(path)


def _selected_files(config, rule):
    return {
        path
        for path, owner in (config.headers | config.sources).items()
        if config.in_scope(rule, owner)
    }


def _directive_spelling(directive):
    tokens = directive.tokens
    if not tokens or tokens[0] not in {"<", '"'}:
        return None, None
    closer = ">" if tokens[0] == "<" else '"'
    parts = []
    for token in tokens[1:]:
        if token == closer:
            break
        parts.append(token)
    return "".join(parts), tokens[0] == "<"


def scan_includes(path):
    includes = []
    guards = scan_file(path)
    for entry in guards.lines:
        directive = entry.directive
        if directive is None or directive.kind not in {"include", "include_next"}:
            continue
        spelling, angled = _directive_spelling(directive)
        includes.append(
            {
                **guards.position(directive.offset),
                "spelling": spelling,
                "angled": angled,
            }
        )
    return includes


class LayoutTracker:
    def __init__(self, config):
        self.config = config
        self.include_files = _selected_files(config, "include_layout")
        self.source_files = _selected_files(config, "source_layout")
        self.layout_files = self.include_files | self.source_files
        self.observed_includes = defaultdict(set)
        self.observed_files = set()
        self.processed_sources = set()
        self.declaration_checked = set()
        self.diagnostics = []
        self._diagnostics = {}
        self.incomplete = set()

    def gap(self, rule, code, path, message, entries, line=None, **extra):
        key = (rule, code, str(path), line)
        if key in self._diagnostics:
            diagnostic = self._diagnostics[key]
            diagnostic["compile_entries"].extend(entries)
            return
        diagnostic = {
            "rule": rule,
            "code": code,
            "file": str(path),
            "message": message,
            "compile_entries": list(entries),
            **extra,
        }
        if line is not None:
            diagnostic["line"] = line
        self._diagnostics[key] = diagnostic
        self.diagnostics.append(diagnostic)
        self.incomplete.add(rule)

    def note(self, facts):
        main = Path(facts["main_file"])
        if main in self.config.sources:
            self.processed_sources.add(main)
        for include in facts["includes"]:
            path = Path(include["file"])
            if path in self.include_files:
                self.observed_includes[str(path)].add(include["line"])
        self.observed_files.update(Path(file) for file in facts["observed"])

    def run(self, facts, entries, results):
        self.note(facts)
        check_include_layout(self.config, facts, entries, results, self)
        check_source_layout(self.config, facts, entries, results, self)

    def finish(self):
        for path in sorted(self.include_files & self.observed_files):
            seen = self.observed_includes.get(str(path), set())
            try:
                includes = scan_includes(path)
            except (OSError, ValueError):
                self.gap(
                    "include_layout",
                    "unreadable_source",
                    path,
                    "The file could not be read to inspect its include directives.",
                    [],
                )
                continue
            for include in includes:
                if include["line"] not in seen:
                    self.gap(
                        "include_layout",
                        "unobserved_include",
                        path,
                        "The include directive is in a branch that no analyzed "
                        "compile context activates.",
                        [],
                        line=include["line"],
                        spelling=include["spelling"],
                    )
        options = self.config.layout.get("source_layout", {})
        if options.get("declaration_order"):
            for source in sorted(self.source_files & set(self.config.sources)):
                if (
                    source not in self.processed_sources
                    or source in self.declaration_checked
                ):
                    continue
                if self.config.header_pairs.get(source) is None:
                    self.gap(
                        "source_layout",
                        "unpaired_source",
                        source,
                        "No own header is paired with this source, so the "
                        "declaration order cannot be checked.",
                        [],
                    )
                else:
                    self.gap(
                        "source_layout",
                        "unverified_declaration_order",
                        source,
                        "The paired header was not part of this source's "
                        "translation unit.",
                        [],
                    )
        for diagnostic in self.diagnostics:
            diagnostic["compile_entries"] = sorted(set(diagnostic["compile_entries"]))
        return self.diagnostics


def _group_rank(options, group):
    return options["groups"].index(group)


def _standard_header(options, target):
    name = Path(target).name
    if name in options["standard_headers"]:
        return True
    path = str(target).replace("\\", "/")
    return any(fragment in path for fragment in options["standard_dirs"])


def _target_group(config, source_owner, include, options):
    target = include.get("target")
    if target is None:
        return None, None, "The include target could not be resolved."
    target = Path(target)
    owner = config.headers.get(target)
    if owner is not None:
        if owner == source_owner:
            return "package", "package", None
        source_package = config.component_packages.get(source_owner)
        target_package = config.component_packages.get(owner)
        if source_package is None or target_package is None:
            return (
                None,
                None,
                "The included component has no package, so its include group "
                "is unknown.",
            )
        if source_package == target_package:
            return "package", "package", None
        source_group = config.packages.get(source_package)
        target_group = config.packages.get(target_package)
        if source_group is not None and source_group == target_group:
            return "group", "group", None
        return "external", "external", None
    if any(target.is_relative_to(directory) for directory in config.excluded_dirs):
        return "external", "external", None
    system = include.get("system")
    if system is None:
        return (
            None,
            None,
            "Clang did not report whether this unregistered header is a system "
            "header, so its include group is unknown.",
        )
    if system:
        if _standard_header(options, target):
            return "standard", "standard", None
        return "external", "external", None
    if _standard_header(options, target):
        return "standard", "standard", None
    return (
        None,
        None,
        "The unregistered header is neither a system header nor in the standard "
        "library, so its include group is unknown.",
    )


def _report_include(results, owner, include, message, evidence, entries, subject):
    results.finding(
        "include_layout",
        owner,
        location(include),
        message,
        evidence,
        entries,
        subject,
    )


def check_include_layout(config, facts, entries, results, tracker):
    options = config.layout.get("include_layout")
    if not options:
        return
    by_file = defaultdict(list)
    for include in facts["includes"]:
        path = Path(include["file"])
        if path in tracker.include_files:
            by_file[path].append(include)
    for path, includes in by_file.items():
        owner = _owner(config, path)
        includes.sort(key=lambda item: (item["offset"], item["line"], item["column"]))
        for include in includes:
            spelling = include.get("spelling")
            if spelling is None:
                tracker.gap(
                    "include_layout",
                    "unknown_include_spelling",
                    path,
                    "The include spelling is not a literal header name.",
                    entries,
                    line=include["line"],
                    target=include.get("target"),
                )
                continue
            if options["angle_brackets"] and not include.get("angled"):
                _report_include(
                    results,
                    owner,
                    include,
                    "Include directives must use angle brackets.",
                    {
                        "target": include["target"],
                        "spelling": spelling,
                        "convention": "angle_brackets",
                    },
                    entries,
                    f"angle:{include['target']}",
                )
            if not options["directories"] and ("/" in spelling or "\\" in spelling):
                _report_include(
                    results,
                    owner,
                    include,
                    "Include directives must not contain directory names.",
                    {"target": include["target"], "spelling": spelling},
                    entries,
                    f"directory:{include['target']}",
                )
        if options["duplicate"]:
            seen = {}
            reported = set()
            for include in includes:
                target = include.get("target")
                if target is None:
                    continue
                if target in seen:
                    if target not in reported:
                        reported.add(target)
                        _report_include(
                            results,
                            owner,
                            include,
                            "The header is directly included more than once in this file.",
                            {"target": target, "first": location(seen[target])},
                            entries,
                            f"duplicate:{target}",
                        )
                else:
                    seen[target] = include
        if not options["order"]:
            continue
        ordered = []
        unknown = False
        own_header = config.header_pairs.get(path)
        for include in includes:
            if own_header is not None and include.get("target") == str(own_header):
                continue
            group, _, reason = _target_group(config, owner, include, options)
            if group is None:
                tracker.gap(
                    "include_layout",
                    "unattributed_include",
                    path,
                    reason,
                    entries,
                    line=include["line"],
                    target=include.get("target"),
                )
                unknown = True
                continue
            ordered.append((include, group))
        if unknown:
            continue
        previous = None
        for include, group in ordered:
            spelling = Path(
                (include.get("spelling") or include["target"]).replace("\\", "/")
            ).name
            if previous is not None:
                previous_include, previous_group, previous_spelling = previous
                if _group_rank(options, group) < _group_rank(options, previous_group):
                    _report_include(
                        results,
                        owner,
                        include,
                        "Include directives must be grouped by package, package "
                        "group, external and standard headers in the configured "
                        "order.",
                        {
                            "previous_group": previous_group,
                            "actual_group": group,
                            "previous": location(previous_include),
                            "groups": options["groups"],
                        },
                        entries,
                        "group",
                    )
                elif (
                    group == previous_group
                    and options["alphabetical"]
                    and spelling < previous_spelling
                ):
                    _report_include(
                        results,
                        owner,
                        include,
                        "Include directives within a group must be alphabetical.",
                        {
                            "previous": location(previous_include),
                            "previous_spelling": previous_spelling,
                            "actual_spelling": spelling,
                        },
                        entries,
                        "alphabetical",
                    )
            previous = (include, group, spelling)


def _functions_by_file(facts):
    grouped = defaultdict(list)
    for item in facts["layout_functions"]:
        if item["usr"]:
            grouped[Path(item["file"])].append(item)
    for items in grouped.values():
        items.sort(key=lambda item: (item["offset"], item["line"], item["column"]))
    return grouped


def _declaration_index(items):
    index = {}
    for position, item in enumerate(items):
        if not item["definition"]:
            index.setdefault(item["usr"], (position, item))
    return index


def _compare_order(
    declarations, definitions, results, owner, entries, subject, message
):
    index = _declaration_index(declarations)
    previous = None
    seen = set()
    for item in definitions:
        if (
            not item["has_body"]
            or item["class_inline"]
            or item["usr"] not in index
            or item["usr"] in seen
        ):
            continue
        seen.add(item["usr"])
        position, declaration = index[item["usr"]]
        if previous is not None and position < previous[0]:
            results.finding(
                "source_layout",
                owner,
                location(item),
                message,
                {
                    "declaration": location(declaration),
                    "previous_definition": location(previous[1]),
                    "declaration_file": declaration["file"],
                },
                entries,
                f"{subject}:{item['usr']}",
            )
        previous = (position, item)


def check_declaration_order(config, facts, entries, results, tracker):
    grouped = _functions_by_file(facts)
    for path, items in grouped.items():
        if path not in tracker.source_files or path not in config.headers:
            continue
        _compare_order(
            items,
            items,
            results,
            _owner(config, path),
            entries,
            "header-order",
            "Inline definitions must follow the order of declarations in this header.",
        )
    main = Path(facts["main_file"])
    if main not in tracker.source_files or main not in config.sources:
        return
    definitions = [
        item
        for item in grouped.get(main, [])
        if item["has_body"] and not item["class_inline"]
    ]
    if not definitions:
        tracker.declaration_checked.add(main)
        return
    pair = config.header_pairs.get(main)
    if pair is None:
        return
    if str(pair) not in facts["observed"]:
        return
    _compare_order(
        grouped.get(pair, []),
        grouped.get(main, []),
        results,
        _owner(config, main),
        entries,
        "source-order",
        "Definitions must follow the order of declarations in the component header.",
    )
    tracker.declaration_checked.add(main)


def check_source_layout(config, facts, entries, results, tracker):
    options = config.layout.get("source_layout")
    if not options:
        return
    for item in facts["layout_usings"]:
        path = Path(item["file"])
        if path not in tracker.source_files:
            continue
        if item["kind"] == "alias" or item["in_function"]:
            continue
        if not options["using_outside_function"]:
            continue
        results.finding(
            "source_layout",
            _owner(config, path),
            location(item),
            "Using directives and declarations are not permitted outside "
            "function scope.",
            {"kind": item["kind"], "spelling": item["spelling"]},
            entries,
            f"using:{item['kind']}:{item['spelling']}",
        )
    for item in facts["layout_functions"]:
        path = Path(item["file"])
        if path not in tracker.source_files or item["local"]:
            continue
        if options["class_inline_definitions"] and item["class_inline"]:
            results.finding(
                "source_layout",
                _owner(config, path),
                location(item),
                "Function definitions must appear outside the class body.",
                {"function": item["spelling"]},
                entries,
                f"class:{item['usr']}",
            )
        if (
            options["qualified_free_definitions"]
            and item["free"]
            and item["unqualified_free"]
            and not item["internal"]
        ):
            results.finding(
                "source_layout",
                _owner(config, path),
                location(item),
                "Free function definitions must use a qualified name outside "
                "their namespace.",
                {"function": item["spelling"]},
                entries,
                f"free:{item['usr']}",
            )
    if options["declaration_order"]:
        check_declaration_order(config, facts, entries, results, tracker)
