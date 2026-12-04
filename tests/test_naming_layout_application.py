from pathlib import Path
import unittest

import test_cli


class NamingLayoutApplicationTest(unittest.TestCase):
    # Borrow the temporary-project harness without inheriting its tests.
    setUp = test_cli.CLITest.setUp
    write = test_cli.CLITest.write
    config = test_cli.CLITest.config
    command = test_cli.CLITest.command
    check = test_cli.CLITest.check

    def project(self, sections, *headers, files=None, status=1):
        """Register a configuration, compile every header once and report.

        ``files`` holds extra sources written verbatim; naming needs only the
        headers to be observed.
        """
        self.config(sections)
        for name in headers:
            self.write(f"include/{name}", "#pragma once\n")
        for name, contents in (files or {}).items():
            self.write(name, contents)
        self.write(
            "hub.cpp",
            "".join(f'#include "{name}"\n' for name in headers) + "int hub;\n",
        )
        return self.check(
            [
                {
                    "directory": "..",
                    "file": "hub.cpp",
                    "arguments": [
                        "c++",
                        "-std=c++20",
                        "-Iinclude",
                        "-c",
                        "hub.cpp",
                        "-o",
                        "build/file.o",
                    ],
                }
            ],
            status,
        )

    def findings(self, report, kind):
        return [
            item for item in report["findings"] if item["evidence"][0]["kind"] == kind
        ]

    def calendar(self, header=None, source=None):
        """Write a component that follows every naming rule of section 2.4."""
        self.write(
            "groups/bdl/bdlt/bdlt_packedcalendar.h",
            header
            or "#ifndef INCLUDED_BDLT_PACKEDCALENDAR\n"
            "#define INCLUDED_BDLT_PACKEDCALENDAR\n"
            "#define BDLT_PACKEDCALENDAR_MAX_DAYS 366\n"
            "namespace bde {\n"
            "namespace bdlt {\n"
            "class PackedCalendar {\n"
            "  public:\n"
            "    PackedCalendar();\n"
            "    int packedcalendarDays() const;\n"
            "};\n"
            "bool operator==(const PackedCalendar&, const PackedCalendar&);\n"
            "}\n"
            "}\n"
            "#endif\n",
        )
        self.write(
            "groups/bdl/bdlt/bdlt_packedcalendar.cpp",
            source
            or '#include "bdlt_packedcalendar.h"\nnamespace bde {\nnamespace bdlt {\n\n'
            "PackedCalendar::PackedCalendar() {}\n"
            "int PackedCalendar::packedcalendarDays() const { return BDLT_PACKEDCALENDAR_MAX_DAYS; }\n\n"
            "bool operator==(const PackedCalendar& lhs, const PackedCalendar& rhs) { return true; }\n"
            "}\n}\n",
        )

    def calendar_config(
        self,
        conventions='[conventions]\nenterprise_namespace = "bde"\n',
        checks="[checks.naming]\n",
    ):
        self.config(
            f"{conventions}{checks}"
            "[components.bdlt_packedcalendar]\n"
            'headers = ["groups/bdl/bdlt/bdlt_packedcalendar.h"]\n'
            'sources = ["groups/bdl/bdlt/bdlt_packedcalendar.cpp"]\n'
            'package = "bdlt"\n'
            "[packages.bdlt]\n"
            'group = "bdl"\n'
            "[package_groups.bdl]\n"
        )

    def calendar_command(self):
        return {
            "directory": "..",
            "file": "groups/bdl/bdlt/bdlt_packedcalendar.cpp",
            "arguments": [
                "c++",
                "-std=c++20",
                "-Igroups/bdl/bdlt",
                "-c",
                "groups/bdl/bdlt/bdlt_packedcalendar.cpp",
                "-o",
                "build/file.o",
            ],
        }

    def test_conformant_component_passes_the_opt_in_naming_rule(self):
        self.calendar()
        # Section 2.4.7: an enterprise namespace counts only when declared.
        self.calendar_config(conventions="")
        report = self.check([self.calendar_command()], 1)
        self.assertEqual(
            [item["message"] for item in report["findings"]],
            [
                "Entity `bde::bdlt::PackedCalendar` nests the package namespace `bdlt` in `bde`; "
                "declare the enterprise namespace in conventions.enterprise_namespace to permit it.",
                "Entity `bde::bdlt::operator==` nests the package namespace `bdlt` in `bde`; "
                "declare the enterprise namespace in conventions.enterprise_namespace to permit it.",
            ],
        )
        self.calendar_config()
        report = self.check([self.calendar_command()], 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            report["checks"]["naming"],
            {
                "sections": ["2.2.23", "2.4", "2.10", "2.12", "2.15"],
                "components": ["bdlt_packedcalendar"],
                "expected_files": 1,
                "covered_files": 1,
                "complete": True,
            },
        )
        # The rule is opt-in: the same project without it reports nothing new.
        self.calendar_config(checks="[checks.component_cycles]\n")
        report = self.check([self.calendar_command()], 0)
        self.assertEqual(list(report["checks"]), ["component_cycles"])

    def test_unit_names_follow_section_2_10_and_point_to_the_config(self):
        report = self.project(
            """
[checks.naming]
[components.bad]
headers = ["include/bpkg_part.h"]
package = "bpkg"
[packages.bpkg]
group = "b"
[package_groups.b]
[components.standalone]
headers = ["include/balpu_util.h"]
package = "balpu"
[packages.balpu]
[components.tool]
headers = ["include/m_tool_part.h"]
package = "m_tool"
[packages.m_tool]
[components.adapter]
headers = ["include/a_xml_adapter.h"]
package = "a_xml"
[packages.a_xml]
[components.parser]
headers = ["include/xercesc_parser.h"]
package = "xercesc"
[packages.xercesc]
""",
            "bpkg_part.h",
            "balpu_util.h",
            "m_tool_part.h",
            "a_xml_adapter.h",
            "xercesc_parser.h",
        )
        self.assertEqual(report["status"], "violations")
        self.assertEqual(report["checks"]["naming"]["complete"], True)
        config = str(self.root / "cpp-arch-check.toml")
        self.assertEqual(
            [
                (
                    item["component"],
                    item["location"]["file"],
                    item["message"],
                    item["evidence"][0]["kind"],
                    item["evidence"][0]["field"],
                )
                for item in report["findings"]
            ],
            [
                # Section 2.10.2: a package group name has exactly three characters.
                (
                    "bad",
                    config,
                    "Package group name `b` does not match the name pattern [a-z][a-z0-9]{2}.",
                    "unit_name",
                    "package_groups.b",
                ),
                # Section 2.10.3: four to six characters belong to grouped packages.
                (
                    "standalone",
                    config,
                    "Standalone package name `balpu` does not match the name pattern [a-z][a-z0-9]{2}|[a-z][a-z0-9]{6,}|[a-z]_[a-z][a-z0-9]*.",
                    "unit_name",
                    "packages.balpu",
                ),
                # Section 2.13: m_ names belong to application packages.
                (
                    "tool",
                    config,
                    "Package name `m_tool` is reserved for application packages.",
                    "reserved_name",
                    "packages.m_tool",
                ),
            ],
        )
        self.assertEqual(
            report["findings"][0]["evidence"][0]["pattern"], "[a-z][a-z0-9]{2}"
        )

    def test_grouped_package_names_and_application_names(self):
        report = self.project(
            """
[checks.naming]
[components.long]
headers = ["include/bal_longthing_part.h"]
package = "bal_longthing"
[packages.bal_longthing]
group = "bal"
[package_groups.bal]
[components.app]
headers = ["include/mailserver_part.h"]
sources = ["mailserver_part.cpp"]
package = "mailserver"
[packages.mailserver]
[release_units.mailserver]
kind = "application"
""",
            "bal_longthing_part.h",
            "mailserver_part.h",
        )
        self.assertEqual(report["status"], "violations")
        self.assertEqual(
            [
                (item["component"], item["message"], item["evidence"][0]["kind"])
                for item in report["findings"]
            ],
            [
                (
                    "app",
                    "Application package name `mailserver` does not match the name pattern m_[a-z][a-z0-9]*.",
                    "unit_name",
                ),
                (
                    "long",
                    "Package name `bal_longthing` in package group `bal` does not match the package name pattern {group}[a-z0-9]{1,3}.",
                    "package_name",
                ),
            ],
        )
        self.assertEqual(report["findings"][1]["evidence"][0]["group"], "bal")

    def test_application_kind_requires_a_standalone_package(self):
        self.config(
            """
[checks.naming]
[components.app]
headers = ["include/m_app.h"]
package = "m_app"
[packages.m_app]
group = "m_ap"
[package_groups.m_ap]
[release_units.m_ap]
kind = "application"
"""
        )
        report = self.check([], 2)
        self.assertEqual(report["status"], "error")
        self.assertEqual(
            [item["message"] for item in report["diagnostics"]],
            ["release_units.m_ap.kind application must name a standalone package"],
        )

    def test_projects_can_customize_unit_name_patterns(self):
        report = self.project(
            """
[conventions]
group_pattern = '[a-z]{2,5}'
package_pattern = '{group}_[a-z0-9_]+'
standalone_pattern = '[a-z][a-z0-9_]*'
package_prefix = false
"""
            + """
[checks.naming]
[components.core]
headers = ["include/tradingengine_core.h"]
package = "trading_engine"
[packages.trading_engine]
[components.util]
headers = ["include/bill_lib_util.h"]
package = "bill_lib"
[packages.bill_lib]
group = "bill"
[package_groups.bill]
[components.bad]
headers = ["include/billlib_part.h"]
package = "billlib"
[packages.billlib]
group = "bill"
""",
            "tradingengine_core.h",
            "bill_lib_util.h",
            "billlib_part.h",
        )
        self.assertEqual(report["status"], "violations")
        self.assertEqual(
            [(item["component"], item["message"]) for item in report["findings"]],
            [
                (
                    "bad",
                    "Package name `billlib` in package group `bill` does not match the package name pattern {group}_[a-z0-9_]+.",
                ),
            ],
        )

    def test_invalid_conventions_are_configuration_errors(self):
        base = '[checks.naming]\n[components.a]\nheaders = ["include/a.h"]\n'
        cases = {
            "conventions has unknown unit kinds: typo": "[conventions.typo]\n",
            "conventions has unknown fields: pairing_mode": "[conventions]\npairing_mode = true\n",
            "conventions.pairing must be one of off, same_root, strict": "[conventions]\npairing = 'loose'\n",
            "conventions.namespace must be a boolean": "[conventions]\nnamespace = 'yes'\n",
            "conventions.group_pattern is not a regular expression: unterminated character set at position 0": "[conventions]\ngroup_pattern = '[a-z('\n",
            "conventions.package_pattern has unknown placeholder {unit}": "[conventions]\npackage_pattern = '{unit}[a-z]+'\n",
            "conventions.directory must be a relative path of {package} and {group} placeholders": "[conventions]\ndirectory = '/srv/{package}'\n",
            "conventions.directory must be a nonempty string": "[conventions]\ndirectory = ''\n",
            "conventions.macro_exempt must be an array of nonempty strings": "[conventions]\nmacro_exempt = ['']\n",
            "conventions must be a TOML table": "conventions = 1\n",
        }
        for message, conventions in cases.items():
            with self.subTest(message=message):
                self.config(conventions + base)
                report = self.check([], 2)
                self.assertEqual(report["status"], "error")
                self.assertEqual(
                    [item["message"] for item in report["diagnostics"]], [message]
                )

    def test_component_files_carry_their_package_prefix_and_pair_with_headers(self):
        root = self.root
        report = self.project(
            """
[checks.naming]
[package_groups.bal]
[packages.balpu]
group = "bal"
[components.balpu_scanner]
headers = ["include/balpu/balpu_scanner.h", "include/balpu/balpu_scanner.inl"]
sources = ["src/balpu/balpu_scanner.cpp", "src/balpu/balpu_scanner.t.cpp"]
package = "balpu"
[components.balpu_parser]
headers = ["include/parser.h"]
sources = ["src/parser.cpp", "src/extra.cpp"]
package = "balpu"
[components.lonely]
sources = ["src/balpu_lonely.cpp"]
package = "balpu"
[components.nominal]
headers = ["include/nominal.h"]
sources = ["nominal.cpp"]
""",
            "balpu/balpu_scanner.h",
            "balpu/balpu_scanner.inl",
            "parser.h",
            "nominal.h",
            files={"src/parser.cpp": '#include "parser.h"\n'},
        )
        self.assertEqual(report["status"], "violations")
        # Partitioned (.t) sources and fragments pair with the component root.
        self.assertEqual(
            [
                (
                    item["component"],
                    Path(item["location"]["file"]).relative_to(root).as_posix(),
                    item["message"],
                    item["evidence"][0]["kind"],
                )
                for item in report["findings"]
            ],
            [
                (
                    "balpu_parser",
                    "include/parser.h",
                    "File root `parser` of component `balpu_parser` must begin with its package name `balpu`, followed by an underscore, in lowercase.",
                    "package_prefix",
                ),
                (
                    "balpu_parser",
                    "src/extra.cpp",
                    "File root `extra` of component `balpu_parser` must begin with its package name `balpu`, followed by an underscore, in lowercase.",
                    "package_prefix",
                ),
                (
                    "balpu_parser",
                    "src/extra.cpp",
                    "Source `extra.cpp` has no header with the same root name in component `balpu_parser`.",
                    "source_pairing",
                ),
                (
                    "lonely",
                    "src/balpu_lonely.cpp",
                    "Source `balpu_lonely.cpp` has no header with the same root name in component `lonely`.",
                    "source_pairing",
                ),
                (
                    "nominal",
                    "cpp-arch-check.toml",
                    "Component `nominal` declares no package; every component must reside within a package.",
                    "no_package",
                ),
            ],
        )
        prefix = report["findings"][0]["evidence"][0]
        self.assertEqual(
            [Path(name).relative_to(root).as_posix() for name in prefix["files"]],
            ["include/parser.h", "src/parser.cpp"],
        )
        self.assertEqual(prefix["root"], "parser")
        self.assertEqual(
            report["findings"][2]["evidence"][0],
            {
                "kind": "source_pairing",
                "root": "extra",
                "headers": ["parser"],
                "compile_entries": [],
            },
        )

    def test_strict_pairing_requires_one_header_and_a_same_root_source(self):
        root = self.root
        report = self.project(
            """
[conventions]
pairing = "strict"
[checks.naming]
[package_groups.bal]
[packages.balpu]
group = "bal"
[components.balpu_multi]
headers = ["include/balpu/balpu_multi.h", "include/balpu/balpu_extra.h"]
sources = ["src/balpu/balpu_multi.cpp"]
package = "balpu"
[components.balpu_header_only]
headers = ["include/balpu/balpu_header_only.h"]
package = "balpu"
[components.balpu_partitioned]
headers = ["include/balpu/balpu_partitioned.h"]
sources = ["src/balpu/balpu_partitioned.cpp", "src/balpu/balpu_partitioned.1.cpp", "src/balpu/balpu_partitioned_unrelated.cpp"]
package = "balpu"
[components.balpu_good]
headers = ["include/balpu/balpu_good.h"]
sources = ["src/balpu/balpu_good.cpp", "src/balpu/balpu_good.m.cpp"]
package = "balpu"
""",
            "balpu/balpu_multi.h",
            "balpu/balpu_extra.h",
            "balpu/balpu_header_only.h",
            "balpu/balpu_partitioned.h",
            "balpu/balpu_good.h",
        )
        self.assertEqual(report["status"], "violations")
        self.assertEqual(
            [
                (
                    item["component"],
                    Path(item["location"]["file"]).relative_to(root).as_posix(),
                    item["message"],
                    item["evidence"][0]["kind"],
                )
                for item in report["findings"]
            ],
            [
                (
                    "balpu_header_only",
                    "include/balpu/balpu_header_only.h",
                    "Component `balpu_header_only` has no source with the root name `balpu_header_only`.",
                    "source_pairing",
                ),
                (
                    "balpu_multi",
                    "include/balpu/balpu_extra.h",
                    "Component `balpu_multi` registers 2 headers; the strict convention allows exactly one.",
                    "header_count",
                ),
                (
                    "balpu_partitioned",
                    "src/balpu/balpu_partitioned_unrelated.cpp",
                    "Source `balpu_partitioned_unrelated.cpp` does not share the component root name `balpu_partitioned`.",
                    "source_root",
                ),
            ],
        )
        self.assertEqual(
            [
                Path(name).relative_to(root).as_posix()
                for name in report["findings"][1]["evidence"][0]["headers"]
            ],
            ["include/balpu/balpu_extra.h", "include/balpu/balpu_multi.h"],
        )

    def test_file_names_are_unique_irrespective_of_directory(self):
        root = self.root
        report = self.project(
            """
[conventions]
package_prefix = false
namespace = false
entity_prefix = false
macro_prefix = false
[checks.naming]
[components.alpha]
headers = ["include/a/util.h"]
sources = ["src/a/util.cpp"]
package = "libalpha"
[packages.libalpha]
[components.beta]
headers = ["include/b/util.h"]
sources = ["src/b/util.cpp"]
package = "libbeta"
[packages.libbeta]
[components.gamma]
headers = ["include/c/gamma.h"]
sources = ["src/c/gamma.cpp"]
[components.one]
sources = ["m_one/entry.m.cpp"]
package = "m_one"
[packages.m_one]
[release_units.m_one]
kind = "application"
[components.one_duplicate]
sources = ["m_one/other/entry.m.cpp"]
package = "m_one"
[components.two]
sources = ["m_two/entry.m.cpp"]
package = "m_two"
[packages.m_two]
[release_units.m_two]
kind = "application"
""",
            "a/util.h",
            "b/util.h",
            "c/gamma.h",
        )
        self.assertEqual(report["status"], "violations")
        self.assertEqual(
            [
                (
                    item["component"],
                    Path(item["location"]["file"]).relative_to(root).as_posix(),
                    item["message"],
                    item["evidence"][0]["name"],
                    [
                        (
                            entry["component"],
                            Path(entry["file"]).relative_to(root).as_posix(),
                        )
                        for entry in item["evidence"][0]["files"]
                    ],
                )
                for item in report["findings"]
            ],
            [
                (
                    "alpha",
                    "include/a/util.h",
                    "File name `util.h` is used by components `alpha` and `beta`.",
                    "util.h",
                    [("alpha", "include/a/util.h"), ("beta", "include/b/util.h")],
                ),
                (
                    "alpha",
                    "src/a/util.cpp",
                    "File name `util.cpp` is used by components `alpha` and `beta`.",
                    "util.cpp",
                    [("alpha", "src/a/util.cpp"), ("beta", "src/b/util.cpp")],
                ),
                # Section 2.13: application packages never share a program, so
                # their names only need to be distinct within one package.
                (
                    "one",
                    "m_one/entry.m.cpp",
                    "File name `entry.m.cpp` is used by components `one` and `one_duplicate`.",
                    "entry.m.cpp",
                    [
                        ("one", "m_one/entry.m.cpp"),
                        ("one_duplicate", "m_one/other/entry.m.cpp"),
                    ],
                ),
            ],
        )

    def test_entities_nest_in_the_namespaces_and_carry_the_component_prefix(self):
        root = self.root
        report = self.project(
            """
[conventions]
enterprise_namespace = "bde"
[checks.naming]
[package_groups.bdl]
[packages.bdlt]
group = "bdl"
[components.bdlt_packedcalendar]
headers = ["include/bdlt_packedcalendar.h"]
package = "bdlt"
""",
            "bdlt_packedcalendar.h",
            files={
                "include/bdlt_packedcalendar.h": (
                    "#ifndef INCLUDED_BDLT_PACKEDCALENDAR\n"
                    "#define INCLUDED_BDLT_PACKEDCALENDAR\n"
                    "#define BDLT_PACKEDCALENDAR_MAX_DAYS 366\n"
                    "#define MAGIC 1\n"
                    "namespace bde {\n"
                    "namespace bdlt {\n"
                    "class PackedCalendar {};\n"
                    "struct PackedCalendarBox {};\n"
                    "enum class PackedcalendarKind { A };\n"
                    "class Calendar {};\n"
                    "bool operator==(const PackedCalendar&, const PackedCalendar&);\n"
                    "void swap(PackedCalendar&, PackedCalendar&);\n"
                    "typedef int PackedCalendarHandle;\n"
                    "using PackedcalendarAlias = double;\n"
                    "int packedcalendarFree(int);\n"
                    "namespace detail { struct Deep {}; }\n"
                    "struct Link;\n"
                    "}\n"
                    "}\n"
                    "namespace bde { class Outside {}; }\n"
                    "namespace bdlt { class NoEnterprise {}; }\n"
                    "class Global {};\n"
                    "namespace { struct Anon {}; }\n"
                    "static int internalHelper() { return 0; }\n"
                    "const int internalConstant = 1;\n"
                    "#endif\n"
                )
            },
        )
        self.assertEqual(report["status"], "violations")
        header = str(root / "include/bdlt_packedcalendar.h")
        self.assertEqual(
            [
                (item["location"]["line"], item["message"], item["evidence"][0]["kind"])
                for item in report["findings"]
            ],
            [
                # Section 2.4.8: macros carry the whole uppercased component name;
                # include guards follow section 1.5.2 instead.
                (
                    4,
                    "Macro `MAGIC` must begin with the uppercased component root name `BDLT_PACKEDCALENDAR`.",
                    "macro_prefix",
                ),
                # Section 2.4.8: operators and aspect functions are exempt.
                (
                    10,
                    "Entity `bde::bdlt::Calendar` must begin with the base name `packedcalendar` of its component file `bdlt_packedcalendar.h`.",
                    "entity_prefix",
                ),
                # Sections 2.4.6 and 2.4.7: every entity nests in the package
                # namespace, which nests in the enterprise namespace.
                (
                    20,
                    "Entity `bde::Outside` must be nested in the package namespace `bde::bdlt`.",
                    "namespace",
                ),
                (
                    21,
                    "Entity `bdlt::NoEnterprise` must be nested in the package namespace `bde::bdlt`.",
                    "namespace",
                ),
                (
                    22,
                    "Entity `Global` must be nested in the package namespace `bde::bdlt`.",
                    "namespace",
                ),
            ],
        )
        namespace = report["findings"][2]["evidence"][0]
        self.assertEqual(
            (namespace["symbol"], namespace["namespaces"], namespace["expected"]),
            ("bde::Outside", ["bde"], "bde::bdlt"),
        )
        self.assertEqual(
            report["findings"][0]["evidence"][0],
            {
                "kind": "macro_prefix",
                "symbol": "MAGIC",
                "root": "BDLT_PACKEDCALENDAR",
                "file": header,
                "compile_entries": [0],
            },
        )
        self.assertEqual(
            report["findings"][1]["evidence"][0],
            {
                "kind": "entity_prefix",
                "symbol": "bde::bdlt::Calendar",
                "base": "packedcalendar",
                "file": header,
                "compile_entries": [0],
            },
        )

    def test_naming_rules_can_be_relaxed_per_project(self):
        report = self.project(
            """
[conventions]
package_prefix = false
namespace = false
entity_prefix = false
macro_prefix = false
unique_names = false
[checks.naming]
[components.util]
headers = ["include/util.hpp"]
package = "utilities"
[packages.utilities]
""",
            "util.hpp",
            files={
                "include/util.hpp": "#pragma once\n#define ANYTHING 1\nclass Util {};\n"
            },
            status=0,
        )
        self.assertEqual(report["status"], "passed")
        # Without AST-based aspects the rule needs no header evidence.
        self.assertEqual(
            report["checks"]["naming"],
            {
                "sections": ["2.2.23", "2.4", "2.10", "2.12", "2.15"],
                "components": ["util"],
                "expected_files": 0,
                "covered_files": 0,
                "complete": True,
            },
        )

    def test_unobserved_headers_leave_naming_incomplete(self):
        report = self.project(
            """
[checks.naming]
[package_groups.bal]
[packages.balpu]
group = "bal"
[components.balpu_seen]
headers = ["include/balpu_seen.h"]
package = "balpu"
[components.balpu_unseen]
headers = ["include/balpu_unseen.h"]
package = "balpu"
""",
            "balpu_seen.h",
            files={"include/balpu_unseen.h": "#pragma once\n"},
            status=2,
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            report["checks"]["naming"],
            {
                "sections": ["2.2.23", "2.4", "2.10", "2.12", "2.15"],
                "components": ["balpu_seen", "balpu_unseen"],
                "expected_files": 2,
                "covered_files": 1,
                "complete": False,
            },
        )
        self.assertEqual(
            [
                (item["rule"], item["code"], Path(item["file"]).name)
                for item in report["diagnostics"]
            ],
            [("naming", "header_not_observed", "balpu_unseen.h")],
        )

    def compile(self, sections, files, status=1, entries=None):
        """Compile each ``*.cpp`` of ``files`` as its own translation unit."""
        self.config(sections)
        for name, contents in files.items():
            self.write(name, contents)
        sources = [name for name in files if name.endswith(".cpp")]
        return self.check(
            entries
            if entries is not None
            else [self.command(source) for source in sorted(sources)],
            status,
        )

    def test_logical_names_and_macros_are_unique_across_components(self):
        root = self.root
        report = self.compile(
            """
[conventions]
entity_prefix = false
macro_prefix = false
[checks.naming]
[package_groups.bal]
[packages.balpu]
group = "bal"
[components.balpu_link]
headers = ["include/balpu/balpu_link.h"]
sources = ["src/balpu_link.cpp"]
package = "balpu"
[components.balpu_path]
headers = ["include/balpu/balpu_path.h"]
sources = ["src/balpu_path.cpp"]
package = "balpu"
[components.balpu_router]
headers = ["include/balpu/balpu_router.h"]
sources = ["src/balpu_router.cpp"]
package = "balpu"
""",
            {
                "include/balpu/balpu_link.h": (
                    "#pragma once\n#define BALPU_SHARED 1\nnamespace balpu {\n"
                    "struct Link {};\n"
                    "template <class T> struct Box { T value; };\n"
                    "int compute(int);\n"
                    "bool operator<(const Link&, const Link&);\n"
                    "}\n"
                ),
                "include/balpu/balpu_path.h": (
                    "#pragma once\n#define BALPU_SHARED 2\nnamespace balpu {\n"
                    "struct Link {};\n"
                    "struct Path {};\n"
                    "class Router;\n"
                    "bool operator<(const Path&, const Path&);\n"
                    "}\n"
                ),
                "include/balpu/balpu_router.h": (
                    "#pragma once\nnamespace balpu {\n"
                    "class Router { public: int size() const; };\n"
                    "template <class T> struct Box { T value; };\n"
                    "int compute(double);\n"
                    "}\n"
                ),
                "src/balpu_link.cpp": '#include "balpu/balpu_link.h"\n',
                "src/balpu_path.cpp": '#include "balpu/balpu_path.h"\n',
                "src/balpu_router.cpp": '#include "balpu/balpu_router.h"\n',
            },
        )
        self.assertEqual(report["status"], "violations")
        header = lambda name: str(root / "include" / "balpu" / name)
        # Overloads, forward declarations and operators on distinct types are
        # separate entities; the same qualified name defined twice is not.
        self.assertEqual(
            [
                (
                    item["evidence"][0]["kind"],
                    item["evidence"][0]["symbol"],
                    item["component"],
                    [
                        (d["component"], Path(d["file"]).name, d["line"])
                        for d in item["evidence"][0]["definitions"]
                    ],
                    item["evidence"][0]["compile_entries"],
                )
                for item in report["findings"]
            ],
            [
                (
                    "macro_name",
                    "BALPU_SHARED",
                    "balpu_link",
                    [
                        ("balpu_link", "balpu_link.h", 2),
                        ("balpu_path", "balpu_path.h", 2),
                    ],
                    [0, 1],
                ),
                (
                    "symbol_name",
                    "balpu::Link",
                    "balpu_link",
                    [
                        ("balpu_link", "balpu_link.h", 4),
                        ("balpu_path", "balpu_path.h", 4),
                    ],
                    [0, 1],
                ),
                (
                    "symbol_name",
                    "balpu::Box",
                    "balpu_link",
                    [
                        ("balpu_link", "balpu_link.h", 5),
                        ("balpu_router", "balpu_router.h", 4),
                    ],
                    [0, 2],
                ),
            ],
        )
        self.assertEqual(
            report["findings"][1]["message"],
            "Logical entity `balpu::Link` is defined in components `balpu_link` and `balpu_path`.",
        )
        self.assertEqual(report["findings"][1]["location"]["line"], 4)
        self.assertEqual(
            report["findings"][1]["sections"], ["2.2.23", "2.4", "2.10", "2.12", "2.15"]
        )
        self.assertEqual(report["checks"]["naming"]["complete"], True)

    def test_component_files_reside_in_the_package_directory(self):
        root = self.root
        self.config(
            """
[checks.directory_layout]
[package_groups.bal]
[packages.balpu]
group = "bal"
[components.balpu_scanner]
headers = ["include/balpu/balpu_scanner.h"]
sources = ["src/balpu/balpu_scanner.cpp"]
package = "balpu"
[components.balpu_flat]
headers = ["include/balpu_extra.h", "include/balpu_flat.h"]
sources = ["src/balpu_flat.cpp"]
package = "balpu"
"""
        )
        report = self.check([], 1)
        self.assertEqual(report["status"], "violations")
        self.assertEqual(report["checks"]["directory_layout"]["sections"], ["2.8"])
        # Directory placement is configuration evidence; nothing is compiled.
        self.assertEqual(
            (
                report["checks"]["directory_layout"]["expected_files"],
                report["checks"]["directory_layout"]["complete"],
            ),
            (0, True),
        )
        self.assertEqual(
            [
                (
                    item["component"],
                    Path(item["location"]["file"]).relative_to(root).as_posix(),
                    item["message"],
                    item["evidence"][0]["expected"],
                    [
                        Path(name).relative_to(root).as_posix()
                        for name in item["evidence"][0]["files"]
                    ],
                )
                for item in report["findings"]
            ],
            [
                (
                    "balpu_flat",
                    "include/balpu_extra.h",
                    "Component `balpu_flat` files reside in `include`; package `balpu` requires a directory ending with `balpu`.",
                    "balpu",
                    ["include/balpu_extra.h", "include/balpu_flat.h"],
                ),
                (
                    "balpu_flat",
                    "src/balpu_flat.cpp",
                    "Component `balpu_flat` files reside in `src`; package `balpu` requires a directory ending with `balpu`.",
                    "balpu",
                    ["src/balpu_flat.cpp"],
                ),
            ],
        )

    def test_directory_patterns_follow_the_project_and_each_unit_kind(self):
        root = self.root
        self.config(
            """
[conventions]
directory = "{group}/{package}"
[conventions.legacy]
directory = "legacy/{package}"
[checks.directory_layout]
[package_groups.bdl]
[packages.bdlt]
group = "bdl"
[components.bdlt_good]
headers = ["groups/bdl/bdlt/bdlt_good.h"]
package = "bdlt"
[components.bdlt_bad]
headers = ["src/bdlt/bdlt_bad.h"]
package = "bdlt"
[components.old]
headers = ["other/old.h"]
package = "legacyutil"
[packages.legacyutil]
[release_units.legacyutil]
kind = "legacy"
[components.app]
sources = ["m_app/entry.m.cpp"]
package = "m_app"
[components.elsewhere]
sources = ["apps/entry.m.cpp"]
package = "m_app"
[packages.m_app]
[release_units.m_app]
kind = "application"
"""
        )
        report = self.check([], 1)
        self.assertEqual(
            [
                (
                    item["component"],
                    item["evidence"][0]["expected"],
                    item["evidence"][0]["pattern"],
                )
                for item in report["findings"]
            ],
            [
                ("bdlt_bad", "bdl/bdlt", "{group}/{package}"),
                # A standalone package has no group segment.
                ("elsewhere", "m_app", "{group}/{package}"),
                # Irregular units follow only their own conventions.
                ("old", "legacy/legacyutil", "legacy/{package}"),
            ],
        )
        # Without a legacy table the irregular unit is not checked at all.
        self.config(
            """
[conventions]
directory = "{group}/{package}"
[checks.directory_layout]
[components.old]
headers = ["other/old.h"]
package = "legacyutil"
[packages.legacyutil]
[release_units.legacyutil]
kind = "legacy"
[components.bdlt_good]
headers = ["groups/bdl/bdlt/bdlt_good.h"]
package = "bdlt"
[packages.bdlt]
group = "bdl"
[package_groups.bdl]
"""
        )
        report = self.check([], 0)
        self.assertEqual(report["findings"], [])

    def test_application_packages_own_their_entry_files_and_are_not_depended_upon(self):
        root = self.root
        report = self.compile(
            """
[checks.application]
[package_groups.bal]
[packages.balpu]
group = "bal"
[components.balpu_client]
headers = ["include/balpu/balpu_client.h"]
sources = ["src/balpu_client.cpp"]
package = "balpu"
[components.m_mailserver_router]
headers = ["m_mailserver/m_mailserver_router.h"]
sources = ["m_mailserver/m_mailserver_router.cpp", "m_mailserver/m_mailserver_router.m.cpp"]
package = "m_mailserver"
[components.m_mailserver_admin]
headers = ["m_mailserver/m_mailserver_admin.h"]
sources = ["m_mailserver/m_mailserver_admin.m.cpp"]
package = "m_mailserver"
[packages.m_mailserver]
[release_units.m_mailserver]
kind = "application"
""",
            {
                "m_mailserver/m_mailserver_router.h": "#pragma once\nnamespace m_mailserver { class Router { public: int size() const; }; }\n",
                "m_mailserver/m_mailserver_admin.h": "#pragma once\n",
                "m_mailserver/m_mailserver_router.cpp": '#include "m_mailserver/m_mailserver_router.h"\n',
                "m_mailserver/m_mailserver_router.m.cpp": '#include "m_mailserver/m_mailserver_router.h"\nint main() { m_mailserver::Router router; return router.size(); }\n',
                # Section 2.13: an entry file contains the definition of main.
                "m_mailserver/m_mailserver_admin.m.cpp": '#include "m_mailserver/m_mailserver_admin.h"\n',
                "include/balpu/balpu_client.h": "#pragma once\n",
                # Section 2.13: nothing outside an application package may depend on it.
                "src/balpu_client.cpp": '#include "m_mailserver/m_mailserver_router.h"\n#include "include/balpu/balpu_client.h"\n',
            },
            entries=[
                self.command(name, "-I.")
                for name in (
                    "m_mailserver/m_mailserver_admin.m.cpp",
                    "m_mailserver/m_mailserver_router.cpp",
                    "m_mailserver/m_mailserver_router.m.cpp",
                    "src/balpu_client.cpp",
                )
            ],
        )
        self.assertEqual(report["status"], "violations")
        self.assertEqual(report["checks"]["application"]["sections"], ["2.13"])
        # The rule needs the complete observed graph, like dependency_graph.
        self.assertEqual(report["checks"]["application"]["expected_files"], 7)
        relative = lambda item: Path(item).relative_to(root).as_posix()
        self.assertEqual(
            [
                (
                    item["component"],
                    relative(item["location"]["file"]),
                    item["location"]["line"],
                    item["message"],
                    item["evidence"][0]["kind"],
                )
                for item in report["findings"]
            ],
            [
                (
                    "balpu_client",
                    "src/balpu_client.cpp",
                    1,
                    "Component `balpu_client` directly includes `m_mailserver_router.h` of the application package `m_mailserver`, which no other unit may depend on.",
                    "application_dependency",
                ),
                (
                    "m_mailserver_admin",
                    "m_mailserver/m_mailserver_admin.m.cpp",
                    1,
                    "Entry file `m_mailserver_admin.m.cpp` defines no `main` routine.",
                    "entry_function",
                ),
            ],
        )
        dependency = report["findings"][0]["evidence"][0]
        self.assertEqual(dependency["unit"], "m_mailserver")
        self.assertEqual(
            [
                (
                    relative(edge["location"]["file"]),
                    relative(edge["target"]),
                    edge["compile_entries"],
                )
                for edge in dependency["includes"]
            ],
            [("src/balpu_client.cpp", "m_mailserver/m_mailserver_router.h", [3])],
        )
        self.assertEqual(report["findings"][1]["evidence"][0]["compile_entries"], [0])

    def test_entry_files_belong_to_application_packages_only(self):
        root = self.root
        report = self.compile(
            """
[conventions.application]
entry_suffix = "_main.cpp"
[checks.application]
[components.balpu_tool]
sources = ["src/balpu_tool.cpp"]
package = "balpu"
[components.balpu_util]
sources = ["src/balpu_util.m.cpp"]
package = "balpu"
[components.m_app]
sources = ["m_app/app_main.cpp", "m_app/legacy.m.cpp"]
package = "m_app"
[packages.balpu]
[packages.m_app]
[release_units.m_app]
kind = "application"
""",
            {
                "src/balpu_tool.cpp": "int main() { return 0; }\n",
                "src/balpu_util.m.cpp": "int util() { return 1; }\n",
                "m_app/app_main.cpp": "int main() { return 0; }\n",
                "m_app/legacy.m.cpp": "int main() { return 0; }\n",
            },
            entries=[
                self.command(name)
                for name in (
                    "m_app/app_main.cpp",
                    "m_app/legacy.m.cpp",
                    "src/balpu_tool.cpp",
                    "src/balpu_util.m.cpp",
                )
            ],
        )
        self.assertEqual(report["status"], "violations")
        relative = lambda item: Path(item).relative_to(root).as_posix()
        self.assertEqual(
            [
                (
                    item["component"],
                    relative(item["location"]["file"]),
                    item["message"],
                    item["evidence"][0]["kind"],
                )
                for item in report["findings"]
            ],
            [
                (
                    "balpu_tool",
                    "src/balpu_tool.cpp",
                    "Function `main` is defined in `balpu_tool.cpp`, which is not an application entry file (`_main.cpp` in an application package).",
                    "entry_function",
                ),
                (
                    "balpu_util",
                    "src/balpu_util.m.cpp",
                    "Entry file `balpu_util.m.cpp` belongs to package `balpu` of kind library, not to an application package.",
                    "entry_location",
                ),
                (
                    "m_app",
                    "m_app/legacy.m.cpp",
                    "Function `main` is defined in `legacy.m.cpp`, which is not an application entry file (`_main.cpp` in an application package).",
                    "entry_function",
                ),
            ],
        )
        self.assertEqual(
            report["findings"][0]["evidence"][0],
            {
                "kind": "entry_function",
                "definition": {
                    "file": str(root / "src/balpu_tool.cpp"),
                    "line": 1,
                    "column": 5,
                    "offset": 4,
                },
                "translation_unit": str(root / "src/balpu_tool.cpp"),
                "entry_suffix": "_main.cpp",
                "unit": "balpu",
                "unit_kind": "library",
                "compile_entries": [2],
            },
        )

    def test_uncompiled_sources_leave_the_application_rule_incomplete(self):
        root = self.root
        report = self.compile(
            """
[checks.application]
[components.balpu_tool]
sources = ["src/balpu_tool.cpp", "src/missing.cpp"]
package = "balpu"
[packages.balpu]
""",
            {"src/balpu_tool.cpp": "int main() { return 0; }\n"},
            status=2,
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            [
                (item["rule"], item["code"], Path(item["file"]).name)
                for item in report["diagnostics"]
            ],
            [("application", "source_not_analyzed", "missing.cpp")],
        )
        self.assertEqual(report["checks"]["application"]["complete"], False)
        # Confirmed findings survive the incomplete status.
        self.assertEqual(
            [item["evidence"][0]["kind"] for item in report["findings"]],
            ["entry_function"],
        )

    def test_irregular_units_follow_only_their_own_conventions(self):
        root = self.root
        files = {
            "legacy/Old Stuff.hpp": "#pragma once\n",
            "legacy/old.cpp": '#include "m_app/m_app_main.h"\n#include "zlib/zlib.h"\n#include "Old Stuff.hpp"\n',
            "zlib/zlib.h": "#pragma once\n",
            "zlib/src/zlib.h": "#pragma once\n",
            "m_app/m_app_main.h": "#pragma once\n",
            "m_app/m_app_main.m.cpp": '#include "m_app_main.h"\nint main() { return 0; }\n',
        }
        report = self.compile(
            """
[checks.naming]
[checks.application]
[components.old]
headers = ["legacy/Old Stuff.hpp"]
sources = ["legacy/old.cpp"]
package = "legacyutil"
[packages.legacyutil]
[release_units.legacyutil]
kind = "legacy"
[components.zlib]
headers = ["zlib/zlib.h"]
package = "zlib"
[packages.zlib]
[release_units.zlib]
kind = "third_party"
[components.m_app]
headers = ["m_app/m_app_main.h"]
sources = ["m_app/m_app_main.m.cpp"]
package = "m_app"
[packages.m_app]
[release_units.m_app]
kind = "application"
""",
            files,
            entries=[
                self.command("legacy/old.cpp", "-Ilegacy", "-I."),
                self.command("m_app/m_app_main.m.cpp", "-Im_app"),
            ],
        )
        # Section 2.12: irregular units are not held to the book's naming or
        # layout rules, yet their dependencies stay traceable.
        self.assertEqual(report["status"], "violations")
        self.assertEqual(
            [
                (item["rule"], item["component"], item["evidence"][0]["kind"])
                for item in report["findings"]
            ],
            [("application", "old", "application_dependency")],
        )
        self.assertEqual(
            report["findings"][0]["message"],
            "Component `old` directly includes `m_app_main.h` of the application package `m_app`, "
            "which no other unit may depend on.",
        )
        self.assertEqual(
            report["findings"][0]["evidence"][0]["includes"][0]["compile_entries"], [0]
        )

        # A project may state its own conventions for an irregular kind.
        self.config(
            """
[conventions]
[checks.naming]
[checks.directory_layout]
[conventions.legacy]
package_prefix = true
[conventions.third_party]
unique_files = true
[components.old]
headers = ["legacy/Old Stuff.hpp"]
sources = ["legacy/old.cpp"]
package = "legacyutil"
[packages.legacyutil]
[release_units.legacyutil]
kind = "legacy"
[components.zlib]
headers = ["zlib/zlib.h"]
package = "zlib"
[packages.zlib]
[release_units.zlib]
kind = "third_party"
[components.zinflate]
headers = ["zlib/src/zlib.h"]
package = "zlib"
"""
        )
        report = self.check([], 1)
        relative = lambda item: Path(item).relative_to(root).as_posix()
        self.assertEqual(
            [
                (
                    item["rule"],
                    item["component"],
                    relative(item["location"]["file"]),
                    item["evidence"][0]["kind"],
                )
                for item in report["findings"]
            ],
            [
                ("naming", "old", "legacy/Old Stuff.hpp", "package_prefix"),
                ("naming", "old", "legacy/old.cpp", "package_prefix"),
                ("naming", "zinflate", "zlib/src/zlib.h", "file_name"),
            ],
        )
        # Legacy keeps no directory convention unless it is stated.
        self.assertEqual(report["checks"]["directory_layout"]["expected_files"], 0)

    def test_selected_components_anchor_the_application_rule(self):
        report = self.compile(
            """
[checks.application]
components = ["m_mailserver_router"]
[package_groups.bal]
[packages.balpu]
group = "bal"
[components.balpu_client]
sources = ["src/balpu_client.cpp"]
package = "balpu"
[components.m_mailserver_router]
headers = ["m_mailserver/m_mailserver_router.h"]
sources = ["m_mailserver/m_mailserver_router.m.cpp"]
package = "m_mailserver"
[components.m_mailserver_admin]
sources = ["m_mailserver/m_mailserver_admin.m.cpp"]
package = "m_mailserver"
[packages.m_mailserver]
[release_units.m_mailserver]
kind = "application"
""",
            {
                "m_mailserver/m_mailserver_router.h": "#pragma once\n",
                "m_mailserver/m_mailserver_router.m.cpp": '#include "m_mailserver_router.h"\nint main() { return 0; }\n',
                "m_mailserver/m_mailserver_admin.m.cpp": "int administrator() { return 0; }\n",
                "src/balpu_client.cpp": '#include "m_mailserver/m_mailserver_router.h"\n',
            },
            entries=[
                self.command("m_mailserver/m_mailserver_admin.m.cpp"),
                self.command("m_mailserver/m_mailserver_router.m.cpp"),
                self.command("src/balpu_client.cpp", "-I."),
            ],
        )
        # The unselected sibling's entry file is not checked, but any include
        # of the protected package from outside is still reported.
        self.assertEqual(report["status"], "violations")
        self.assertEqual(
            [
                (item["component"], item["evidence"][0]["kind"])
                for item in report["findings"]
            ],
            [("balpu_client", "application_dependency")],
        )
        self.assertEqual(
            report["checks"]["application"]["components"], ["m_mailserver_router"]
        )

    def test_application_packages_may_repeat_logical_names_across_packages(self):
        conventions = """
[conventions.application]
namespace = false
entity_prefix = false
macro_prefix = false
[checks.naming]
"""
        header = "#pragma once\n#define SHARED 1\nclass Shared {};\n"
        report = self.compile(
            conventions
            + """[components.m_one_part]
headers = ["m_one/m_one_part.h"]
package = "m_one"
[components.m_two_part]
headers = ["m_two/m_two_part.h"]
package = "m_two"
[packages.m_one]
[release_units.m_one]
kind = "application"
[packages.m_two]
[release_units.m_two]
kind = "application"
""",
            {
                "m_one/m_one_part.h": header,
                "m_two/m_two_part.h": header,
                "m_one/m_one_part.cpp": '#include "m_one_part.h"\n',
                "m_two/m_two_part.cpp": '#include "m_two_part.h"\n',
            },
            status=0,
        )
        # Section 2.13: no two application packages share a program.
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        report = self.compile(
            conventions
            + """[components.m_one_part]
headers = ["m_one/m_one_part.h"]
package = "m_one"
[components.m_one_other]
headers = ["m_one/m_one_other.h"]
package = "m_one"
[packages.m_one]
[release_units.m_one]
kind = "application"
""",
            {
                "m_one/m_one_part.h": header,
                "m_one/m_one_other.h": header,
                "m_one/m_one_part.cpp": '#include "m_one_part.h"\n',
                "m_one/m_one_other.cpp": '#include "m_one_other.h"\n',
            },
        )
        self.assertEqual(report["status"], "violations")
        self.assertEqual(
            [
                (
                    item["component"],
                    item["evidence"][0]["kind"],
                    item["evidence"][0]["symbol"],
                )
                for item in report["findings"]
            ],
            [
                ("m_one_other", "macro_name", "SHARED"),
                ("m_one_other", "symbol_name", "Shared"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
