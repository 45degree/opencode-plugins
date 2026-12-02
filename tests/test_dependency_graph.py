from pathlib import Path
import unittest

import test_cli


class DependencyGraphTest(unittest.TestCase):
    # Borrow the temporary-project harness without inheriting its tests.
    setUp = test_cli.CLITest.setUp
    write = test_cli.CLITest.write
    config = test_cli.CLITest.config
    command = test_cli.CLITest.command
    check = test_cli.CLITest.check

    def headers(self, *names):
        for name in names:
            self.write(f"include/{name}", "#pragma once\n")

    def header(self, name, *includes):
        self.write(
            f"include/{name}",
            "#pragma once\n" + "".join(f'#include "{target}"\n' for target in includes),
        )

    def source(self, name, *includes):
        self.write(
            name,
            "".join(f'#include "{target}"\n' for target in includes) + "int token;\n",
        )

    def observed(self, report, level):
        return report["dependencies"]["observed"][level]

    def test_registered_aggregates_are_reported_at_each_level(self):
        self.config(
            """
[checks.dependency_graph]
[components.scanner]
headers = ["include/balpu/balpu_scanner.h"]
package = "balpu"
[components.parser]
headers = ["include/balpu/balpu_parser.h"]
sources = ["balpu_parser.cpp"]
package = "balpu"
[packages.balpu]
group = "bal"
[package_groups.bal]
"""
        )
        self.headers("balpu/balpu_scanner.h")
        self.write(
            "include/balpu/balpu_parser.h", '#pragma once\n#include "balpu_scanner.h"\n'
        )
        self.write("balpu_parser.cpp", '#include "balpu/balpu_parser.h"\n')
        report = self.check([self.command("balpu_parser.cpp")], 0)
        self.assertEqual(
            report["checks"]["dependency_graph"]["sections"],
            ["1.10", "2.2.24", "2.8", "2.9", "2.16"],
        )
        observed = report["dependencies"]["observed"]
        self.assertEqual(sorted(observed), ["component", "package", "release_unit"])
        self.assertEqual(
            observed["component"]["levels"],
            {
                "basis": "complete",
                "values": {"parser": 2, "scanner": 1},
                "unlevelized": {"cycle": [], "depends_on_cycle": []},
            },
        )

    def test_levels_follow_section_1_10_at_each_aggregate_level(self):
        self.config(
            """
[checks.dependency_graph]
[components.scanner]
headers = ["include/balpu/balpu_scanner.h"]
package = "balpu"
[components.parser]
headers = ["include/balpu/balpu_parser.h"]
sources = ["balpu_parser.cpp"]
package = "balpu"
[components.codec]
headers = ["include/baled/baled_codec.h"]
sources = ["baled_codec.cpp"]
package = "baled"
[packages.balpu]
group = "bal"
[packages.baled]
group = "bal"
[package_groups.bal]
[components.zlib]
headers = ["include/zlib/zlib.h"]
package = "zlib"
[packages.zlib]
[release_units.zlib]
kind = "third_party"
[components.main]
sources = ["app/main.cpp"]
package = "app"
[packages.app]
"""
        )
        self.headers("balpu/balpu_scanner.h", "zlib/zlib.h")
        self.header("balpu/balpu_parser.h", "balpu_scanner.h")
        self.header("baled/baled_codec.h", "zlib/zlib.h")
        self.source("balpu_parser.cpp", "balpu/balpu_parser.h")
        self.source("baled_codec.cpp", "baled/baled_codec.h", "balpu/balpu_parser.h")
        self.source("app/main.cpp", "baled/baled_codec.h")
        report = self.check(
            [
                self.command("balpu_parser.cpp"),
                self.command("baled_codec.cpp"),
                self.command("app/main.cpp"),
            ],
            0,
        )
        self.assertEqual(
            self.observed(report, "component")["levels"]["values"],
            # A third-party unit is given (0); every other node is one above
            # its highest dependency.
            {"scanner": 1, "parser": 2, "zlib": 0, "codec": 3, "main": 4},
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"])
                for edge in self.observed(report, "component")["edges"]
            ],
            [
                ("codec", "parser"),
                ("codec", "zlib"),
                ("main", "codec"),
                ("parser", "scanner"),
            ],
        )
        # Packages are peers only inside their package group.
        self.assertEqual(
            self.observed(report, "package")["nodes"],
            {"baled": {"group": "bal"}, "balpu": {"group": "bal"}},
        )
        self.assertEqual(
            self.observed(report, "package")["levels"]["values"],
            {"balpu": 1, "baled": 2},
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"])
                for edge in self.observed(report, "package")["edges"]
            ],
            [("baled", "balpu")],
        )
        self.assertEqual(
            self.observed(report, "release_unit")["nodes"],
            {
                "app": {"kind": "library", "packages": ["app"]},
                "bal": {"kind": "library", "packages": ["baled", "balpu"]},
                "zlib": {"kind": "third_party", "packages": ["zlib"]},
            },
        )
        self.assertEqual(
            self.observed(report, "release_unit")["levels"]["values"],
            {"zlib": 0, "bal": 1, "app": 2},
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"])
                for edge in self.observed(report, "release_unit")["edges"]
            ],
            [("app", "bal"), ("bal", "zlib")],
        )

    def test_acyclic_components_can_form_package_and_release_unit_cycles(self):
        self.config(
            """
[checks.dependency_graph]
[components.c_w]
headers = ["include/c_w.h"]
package = "pkgc"
[components.c_z]
headers = ["include/c_z.h"]
package = "pkgc"
[components.b_x]
headers = ["include/b_x.h"]
package = "pkgb"
[components.a_y]
headers = ["include/a_y.h"]
package = "pkga"
[packages.pkgc]
group = "bal"
[packages.pkgb]
group = "bal"
[packages.pkga]
group = "bal"
[package_groups.bal]
[components.x_high]
headers = ["include/x_high.h"]
package = "libx"
[components.x_low]
headers = ["include/x_low.h"]
package = "libx"
[packages.libx]
[components.y_mid]
headers = ["include/y_mid.h"]
package = "liby"
[packages.liby]
"""
        )
        self.headers("c_z.h", "x_low.h")
        self.header("c_w.h", "b_x.h")
        self.header("b_x.h", "a_y.h")
        self.header("a_y.h", "c_z.h")
        self.header("x_high.h", "y_mid.h")
        self.header("y_mid.h", "x_low.h")
        self.write("main.cpp", '#include "c_w.h"\n#include "x_high.h"\n')
        report = self.check([self.command("main.cpp"), self.command("main.cpp")], 1)
        self.assertEqual(report["status"], "violations")
        self.assertEqual(self.observed(report, "component")["cycles"], [])
        findings = report["findings"]
        self.assertEqual(
            [
                (item["evidence"][0]["level"], item["evidence"][0]["cycle"])
                for item in findings
            ],
            [
                ("package", ["pkga", "pkgc", "pkgb", "pkga"]),
                ("release_unit", ["libx", "liby", "libx"]),
            ],
        )
        package = findings[0]
        self.assertEqual(
            package["message"],
            "Active includes form a cycle between packages of a package group.",
        )
        self.assertEqual(package["component"], "a_y")
        self.assertEqual(
            (package["location"]["file"], package["location"]["line"]),
            (str(self.root / "include/a_y.h"), 2),
        )
        self.assertEqual(
            [
                (
                    edge["source"],
                    edge["target"],
                    edge["includes"][0]["components"],
                    edge["includes"][0]["compile_entries"],
                )
                for edge in package["evidence"][0]["edges"]
            ],
            [
                ("pkga", "pkgc", ["a_y", "c_z"], [0, 1]),
                ("pkgc", "pkgb", ["c_w", "b_x"], [0, 1]),
                ("pkgb", "pkga", ["b_x", "a_y"], [0, 1]),
            ],
        )
        self.assertEqual(
            [
                sorted(item["members"])
                for item in self.observed(report, "package")["cycles"]
            ],
            [["pkga", "pkgb", "pkgc"]],
        )
        self.assertEqual(
            [
                sorted(item["members"])
                for item in self.observed(report, "release_unit")["cycles"]
            ],
            [["libx", "liby"]],
        )
        self.assertEqual(
            self.observed(report, "package")["levels"]["unlevelized"],
            {"cycle": ["pkga", "pkgb", "pkgc"], "depends_on_cycle": []},
        )

    def test_cycle_members_and_their_dependents_have_no_level(self):
        self.config(
            """
[checks.component_cycles]
[checks.dependency_graph]
[components.a]
headers = ["include/a.h"]
[components.b]
headers = ["include/b.h"]
[components.c]
headers = ["include/c.h"]
[components.d]
headers = ["include/d.h"]
[components.e]
headers = ["include/e.h"]
"""
        )
        self.header("a.h", "b.h")
        self.header("b.h", "a.h")
        # c sits above the a/b cycle and also depends on the leaf d.
        self.header("c.h", "a.h", "d.h")
        self.headers("d.h")
        self.header("e.h", "d.h")
        self.write("main.cpp", '#include "c.h"\n#include "e.h"\n')
        report = self.check([self.command("main.cpp")], 1)
        component = self.observed(report, "component")
        self.assertEqual(
            component["levels"],
            {
                "basis": "complete",
                "values": {"d": 1, "e": 2},
                "unlevelized": {"cycle": ["a", "b"], "depends_on_cycle": ["c"]},
            },
        )
        self.assertEqual(
            [(sorted(item["members"]), item["cycle"]) for item in component["cycles"]],
            [(["a", "b"], ["a", "b", "a"])],
        )
        # Component cycles keep their own rule; the aggregate rule adds no
        # duplicate finding.
        self.assertEqual(
            [item["rule"] for item in report["findings"]], ["component_cycles"]
        )
        self.assertEqual(report["checks"]["dependency_graph"]["complete"], True)
        self.assertEqual(self.observed(report, "package")["nodes"], {})
        self.assertEqual(self.observed(report, "release_unit")["nodes"], {})

    def test_coverage_separates_entry_states_and_marks_observed_levels(self):
        self.config(
            """
exclude_dirs = ["vendor"]
[checks.dependency_graph]
[components.util]
headers = ["include/util.h"]
sources = ["util.cpp", "missing.cpp"]
[components.broken]
sources = ["broken.cpp"]
"""
        )
        self.headers("util.h")
        self.source("util.cpp", "util.h")
        self.write("broken.cpp", "invalid cpp;\n")
        report = self.check(
            [
                self.command("util.cpp"),
                self.command("util.cpp"),
                self.command("broken.cpp"),
                self.command("vendor/excluded.cpp"),
                self.command("util.cpp", "-fmodules"),
            ],
            2,
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            report["compilation"]["entries"],
            {
                "total": 5,
                "analyzed": 2,
                "failed": 1,
                "invalid": 1,
                "excluded": 1,
                "reused": 1,
            },
        )
        # Existing fields keep their meaning: commands, not entries.
        self.assertEqual(report["translation_units"], {"analyzed": 1, "failed": 2})
        coverage = report["checks"]["dependency_graph"]
        self.assertEqual(
            (
                coverage["expected_files"],
                coverage["covered_files"],
                coverage["complete"],
            ),
            (4, 2, False),
        )
        self.assertEqual(
            [
                (item["rule"], item["code"], Path(item["file"]).name)
                for item in report["diagnostics"]
                if item["code"] in {"source_not_analyzed", "header_not_observed"}
            ],
            [
                ("dependency_graph", "source_not_analyzed", "broken.cpp"),
                ("dependency_graph", "source_not_analyzed", "missing.cpp"),
            ],
        )
        for level in ("component", "package", "release_unit"):
            basis = self.observed(report, level)["levels"]["basis"]
            self.assertEqual(basis, "observed_edges")

    def vendor(self):
        # A third-party header that itself includes a managed header.
        self.write("vendor/api.h", '#pragma once\n#include "util.h"\n')
        self.write("vendor/vendor.cpp", '#include "api.h"\n')
        self.write("app.cpp", '#include "api.h"\n#include "util.h"\n')

    def test_excluded_files_are_parse_only_inputs(self):
        self.config(
            """
exclude_dirs = ["vendor"]
[checks.dependency_graph]
[components.util]
headers = ["include/util.h"]
[components.app]
sources = ["app.cpp"]
"""
        )
        self.headers("util.h")
        self.vendor()
        report = self.check(
            [
                self.command("app.cpp", "-Ivendor"),
                self.command("vendor/vendor.cpp", "-Ivendor"),
            ],
            0,
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(
            report["compilation"]["entries"],
            {
                "total": 2,
                "analyzed": 1,
                "failed": 0,
                "invalid": 0,
                "excluded": 1,
                "reused": 0,
            },
        )
        component = self.observed(report, "component")
        self.assertEqual(
            component["nodes"],
            {"app": {"package": None}, "util": {"package": None}},
        )
        self.assertEqual(
            [(edge["source"], edge["target"]) for edge in component["edges"]],
            [("app", "util")],
        )
        self.assertEqual(component["levels"]["values"], {"app": 2, "util": 1})
        self.assertFalse(any("vendor" in str(item) for item in report["diagnostics"]))

    def test_registered_third_party_and_legacy_units_participate_in_the_graph(self):
        self.config(
            """
[checks.dependency_graph]
[components.util]
headers = ["include/util.h"]
package = "legacyutil"
[packages.legacyutil]
[release_units.legacyutil]
kind = "legacy"
[components.vendor_api]
headers = ["vendor/api.h"]
package = "vendor"
[packages.vendor]
[release_units.vendor]
kind = "third_party"
[components.app]
sources = ["app.cpp"]
package = "app"
[packages.app]
"""
        )
        self.headers("util.h")
        self.vendor()
        report = self.check(
            [
                self.command("app.cpp", "-Ivendor"),
                self.command("vendor/vendor.cpp", "-Ivendor"),
            ],
            0,
        )
        self.assertEqual(report["compilation"]["entries"]["excluded"], 0)
        component = self.observed(report, "component")
        self.assertEqual(
            component["levels"]["values"], {"vendor_api": 0, "util": 1, "app": 2}
        )
        self.assertEqual(
            [(edge["source"], edge["target"]) for edge in component["edges"]],
            [("app", "util"), ("app", "vendor_api"), ("vendor_api", "util")],
        )
        units = self.observed(report, "release_unit")
        self.assertEqual(
            units["nodes"],
            {
                "app": {"kind": "library", "packages": ["app"]},
                "legacyutil": {"kind": "legacy", "packages": ["legacyutil"]},
                "vendor": {"kind": "third_party", "packages": ["vendor"]},
            },
        )
        self.assertEqual(
            [(edge["source"], edge["target"]) for edge in units["edges"]],
            [("app", "legacyutil"), ("app", "vendor"), ("vendor", "legacyutil")],
        )
        # Legacy code is local and levelized; the third-party unit is given.
        self.assertEqual(
            units["levels"]["values"], {"vendor": 0, "legacyutil": 1, "app": 2}
        )

    def test_invalid_membership_references_are_configuration_errors(self):
        base = (
            "[checks.dependency_graph]\n"
            '[components.util]\nheaders = ["include/util.h"]\n'
        )
        cases = {
            "components.util.package must name a declared package": (
                'package = "nosuch"\n[packages.other]\n'
            ),
            "packages.balpu.group must name a declared package group": (
                '[packages.balpu]\ngroup = "nosuch"\n'
            ),
            "packages and package_groups must not share names": (
                "[packages.bal]\n[package_groups.bal]\n"
            ),
            "release_units.balpu must name a package group or a standalone package": (
                'package = "balpu"\n[packages.balpu]\ngroup = "bal"\n'
                "[package_groups.bal]\n[release_units.balpu]\n"
            ),
            "release_units.nosuch must name a package group or a standalone package": (
                '[release_units.nosuch]\nkind = "legacy"\n'
            ),
            "release_units.vendor.kind must be one of library, third_party, legacy, application": (
                '[packages.vendor]\n[release_units.vendor]\nkind = "external"\n'
            ),
            "packages.balpu has unknown fields: components": (
                '[packages.balpu]\ncomponents = ["util"]\n'
            ),
        }
        for message, sections in cases.items():
            with self.subTest(message=message):
                self.config(base + sections)
                report = self.check([], 2)
                self.assertEqual(report["status"], "error")
                self.assertEqual(
                    [(item["code"], item["message"]) for item in report["diagnostics"]],
                    [("run_error", message)],
                )
        with self.subTest(message="package_groups must be a TOML table"):
            self.config('package_groups = ["bal"]\n' + base)
            report = self.check([], 2)
            self.assertEqual(
                [item["message"] for item in report["diagnostics"]],
                ["package_groups must be a TOML table"],
            )

    def test_selected_components_anchor_aggregate_findings(self):
        self.config(
            """
[checks.dependency_graph]
components = ["x_high"]
[components.c_w]
headers = ["include/c_w.h"]
package = "pkgc"
[components.c_z]
headers = ["include/c_z.h"]
package = "pkgc"
[components.b_x]
headers = ["include/b_x.h"]
package = "pkgb"
[components.a_y]
headers = ["include/a_y.h"]
package = "pkga"
[packages.pkgc]
group = "bal"
[packages.pkgb]
group = "bal"
[packages.pkga]
group = "bal"
[package_groups.bal]
[components.x_high]
headers = ["include/x_high.h"]
package = "libx"
[components.x_low]
headers = ["include/x_low.h"]
package = "libx"
[packages.libx]
[components.y_mid]
headers = ["include/y_mid.h"]
package = "liby"
[packages.liby]
"""
        )
        self.headers("c_z.h", "x_low.h")
        self.header("c_w.h", "b_x.h")
        self.header("b_x.h", "a_y.h")
        self.header("a_y.h", "c_z.h")
        self.header("x_high.h", "y_mid.h")
        self.header("y_mid.h", "x_low.h")
        self.write("main.cpp", '#include "c_w.h"\n#include "x_high.h"\n')
        report = self.check([self.command("main.cpp")], 1)
        # The package cycle stays visible as data although no selected
        # component takes part in it.
        self.assertEqual(
            [item["evidence"][0]["level"] for item in report["findings"]],
            ["release_unit"],
        )
        self.assertEqual(
            [item["members"] for item in self.observed(report, "package")["cycles"]],
            [["pkga", "pkgb", "pkgc"]],
        )
        self.assertEqual(report["checks"]["dependency_graph"]["components"], ["x_high"])

    def test_older_configuration_reports_no_dependency_graph(self):
        self.config(
            """
[checks.component_cycles]
[components.a]
headers = ["include/a.h"]
"""
        )
        self.headers("a.h")
        self.write("main.cpp", '#include "a.h"\n')
        report = self.check([self.command("main.cpp")], 0)
        self.assertNotIn("dependencies", report)
        self.assertEqual(list(report["checks"]), ["component_cycles"])
        self.assertEqual(
            sorted(report),
            [
                "checks",
                "clang_version",
                "compilation",
                "diagnostics",
                "findings",
                "schema_version",
                "status",
                "translation_units",
            ],
        )

    def test_unusable_entries_mark_levels_as_observed_despite_full_file_coverage(self):
        self.config(
            """
[checks.dependency_graph]
[components.util]
headers = ["include/util.h"]
sources = ["util.cpp"]
"""
        )
        self.headers("util.h")
        self.source("util.cpp", "util.h")
        report = self.check(
            [self.command("util.cpp"), self.command("util.cpp", "-fmodules")], 2
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["checks"]["dependency_graph"]["complete"], False)
        self.assertEqual(
            report["compilation"]["entries"],
            {
                "total": 2,
                "analyzed": 1,
                "failed": 0,
                "invalid": 1,
                "excluded": 0,
                "reused": 0,
            },
        )
        self.assertEqual(
            self.observed(report, "component")["levels"]["basis"], "observed_edges"
        )


if __name__ == "__main__":
    unittest.main()
