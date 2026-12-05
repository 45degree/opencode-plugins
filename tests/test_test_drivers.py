import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


class TestDriversTest(unittest.TestCase):
    """Test drivers declared apart from production code (section 2.14)."""

    def setUp(self):
        self.project = Project(self)

    def header(self, name, *includes):
        self.project.write(
            f"include/{name}",
            "#pragma once\n" + "".join(f'#include "{target}"\n' for target in includes),
        )

    def source(self, name, *includes):
        self.project.write(
            name,
            "".join(f'#include "{target}"\n' for target in includes) + "int token;\n",
        )

    def driver(self, name, *includes):
        self.project.write(
            name,
            "".join(f'#include "{target}"\n' for target in includes)
            + "int main() { return 0; }\n",
        )

    def path(self, name):
        return str(self.project.root / name)

    def report(self, commands, status):
        return self.project.check(commands, status)

    def test_rule_is_opt_in_and_reports_nothing_when_disabled(self):
        self.project.config(
            """
[checks.dependency_graph]
[checks.test_drivers]
enabled = false
[components.foo]
headers = ["include/foo.h"]
sources = ["foo.cpp"]
[test_drivers.foo_test]
component = "foo"
sources = ["tests/foo.t.cpp"]
"""
        )
        self.header("foo.h")
        self.source("foo.cpp", "foo.h")
        self.driver("tests/foo.t.cpp", "foo.h")
        report = self.report([self.project.command("foo.cpp")], 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertNotIn("test_drivers", report)

    def test_declared_driver_keeps_its_own_report_and_provenance(self):
        self.project.config(
            """
[checks.test_drivers]
suffix = ".t.cpp"
directory = "tests"
[components.foo]
headers = ["include/foo.h"]
sources = ["foo.cpp"]
package = "pfoo"
[packages.pfoo]
allow = []
[test_drivers.foo_test]
component = "foo"
sources = ["tests/foo.t.cpp"]
"""
        )
        self.header("foo.h")
        self.source("foo.cpp", "foo.h")
        self.driver("tests/foo.t.cpp", "foo.h")
        report = self.report(
            [self.project.command("foo.cpp"), self.project.command("tests/foo.t.cpp")],
            0,
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(
            report["test_drivers"]["options"],
            {"count": 1, "suffix": ".t.cpp", "directory": "tests"},
        )
        (driver,) = report["test_drivers"]["drivers"]
        self.assertEqual(driver["name"], "foo_test")
        self.assertEqual(driver["component"], "foo")
        self.assertEqual(driver["package"], "pfoo")
        self.assertEqual(driver["release_unit"], "pfoo")
        self.assertEqual(driver["sources"], [self.path("tests/foo.t.cpp")])
        self.assertEqual(driver["coverage"], {"complete": True})
        (include,) = driver["includes"]
        self.assertEqual(include["verdict"], "allowed")
        self.assertEqual(include["basis"], "component_under_test")
        self.assertEqual(include["target"]["component"], "foo")
        self.assertEqual(include["target"]["file"], self.path("include/foo.h"))
        self.assertEqual(
            report["checks"]["test_drivers"],
            {
                "sections": ["2.14"],
                "components": ["foo"],
                "expected_files": 3,
                "covered_files": 3,
                "complete": True,
            },
        )

    def test_missing_or_extra_drivers_are_structure_findings(self):
        base = """
[checks.test_drivers]
[components.foo]
headers = ["include/foo.h"]
sources = ["foo.cpp"]
%s
"""
        self.header("foo.h")
        self.source("foo.cpp", "foo.h")
        self.driver("tests/foo.t.cpp", "foo.h")
        self.driver("tests/foo_extra.t.cpp", "foo.h")
        commands = [
            self.project.command("foo.cpp"),
            self.project.command("tests/foo.t.cpp"),
            self.project.command("tests/foo_extra.t.cpp"),
        ]

        self.project.config(base % "")
        report = self.report([commands[0]], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], "test_drivers")
        self.assertEqual(finding["component"], "foo")
        self.assertEqual(
            finding["message"],
            "Component foo must have exactly 1 test driver; found 0.",
        )
        self.assertEqual(
            finding["evidence"],
            [{"component": "foo", "expected": 1, "actual": 0, "compile_entries": []}],
        )

        self.project.config(
            base
            % """
[test_drivers.first]
component = "foo"
sources = ["tests/foo.t.cpp"]
[test_drivers.second]
component = "foo"
sources = ["tests/foo_extra.t.cpp"]
"""
        )
        report = self.report(commands, 1)
        (finding,) = report["findings"]
        self.assertEqual(
            finding["message"],
            "Component foo must have exactly 1 test driver; found 2.",
        )
        self.assertEqual(
            finding["evidence"][0]["actual"],
            2,
        )

    def test_driver_name_and_location_follow_the_configured_convention(self):
        base = """
[checks.test_drivers]
suffix = ".t.cpp"
directory = "tests"
[components.foo]
headers = ["include/foo.h"]
sources = ["foo.cpp"]
[test_drivers.foo_test]
component = "foo"
sources = ["%s"]
"""
        self.header("foo.h")
        self.source("foo.cpp", "foo.h")
        self.driver("lib/foo_test.cpp", "foo.h")
        self.project.config(base % "lib/foo_test.cpp")
        report = self.report(
            [
                self.project.command("foo.cpp"),
                self.project.command("lib/foo_test.cpp"),
            ],
            1,
        )
        findings = {finding["message"]: finding for finding in report["findings"]}
        self.assertIn(
            "Test driver foo_test must end with .t.cpp: "
            + self.path("lib/foo_test.cpp")
            + ".",
            findings,
        )
        self.assertIn(
            "Test driver foo_test must reside in "
            + self.path("tests")
            + ": "
            + self.path("lib/foo_test.cpp")
            + ".",
            findings,
        )

    def test_list_options_accept_several_suffixes_and_directories(self):
        self.project.config(
            """
[checks.test_drivers]
count = 2
suffix = [".t.cpp", "_test.cpp"]
directory = ["tests", "checks"]
[components.foo]
headers = ["include/foo.h"]
sources = ["foo.cpp"]
[test_drivers.foo_test]
component = "foo"
sources = ["tests/foo.t.cpp"]
[test_drivers.bar_test]
component = "foo"
sources = ["checks/bar_test.cpp"]
"""
        )
        self.header("foo.h")
        self.source("foo.cpp", "foo.h")
        self.driver("tests/foo.t.cpp", "foo.h")
        self.driver("checks/bar_test.cpp", "foo.h")
        report = self.report(
            [
                self.project.command("foo.cpp"),
                self.project.command("tests/foo.t.cpp"),
                self.project.command("checks/bar_test.cpp"),
            ],
            0,
        )
        self.assertEqual(
            (report["status"], report["findings"], report["diagnostics"]),
            ("passed", [], []),
        )
        self.assertEqual(
            report["test_drivers"]["options"],
            {
                "count": 2,
                "suffix": [".t.cpp", "_test.cpp"],
                "directory": ["tests", "checks"],
            },
        )

    def test_same_package_direct_dependencies_of_the_component_are_allowed(self):
        self.project.config(
            """
[checks.test_drivers]
components = ["foo"]
[components.base]
headers = ["include/base.h"]
package = "p"
[components.foo]
headers = ["include/foo.h"]
sources = ["foo.cpp"]
package = "p"
[packages.p]
allow = []
[test_drivers.foo_test]
component = "foo"
sources = ["tests/foo.t.cpp"]
"""
        )
        self.header("base.h")
        self.header("foo.h")
        self.source("foo.cpp", "foo.h", "base.h")
        self.driver("tests/foo.t.cpp", "foo.h", "base.h")
        report = self.report(
            [self.project.command("foo.cpp"), self.project.command("tests/foo.t.cpp")],
            0,
        )
        self.assertEqual(
            (report["status"], report["findings"], report["diagnostics"]),
            ("passed", [], []),
        )
        includes = {
            item["target"]["component"]: item
            for item in report["test_drivers"]["drivers"][0]["includes"]
        }
        self.assertEqual(includes["base"]["verdict"], "allowed")
        self.assertEqual(includes["base"]["basis"], "same_package_direct_dependency")

    def test_same_package_components_the_component_does_not_directly_depend_on_are_rejected(
        self,
    ):
        self.project.config(
            """
[checks.test_drivers]
components = ["w"]
[components.u]
headers = ["include/u.h"]
package = "p"
[components.v]
headers = ["include/v.h"]
package = "p"
[components.w]
headers = ["include/w.h"]
sources = ["w.cpp"]
package = "p"
[components.x]
headers = ["include/x.h"]
package = "p"
[packages.p]
allow = []
[test_drivers.w_test]
component = "w"
sources = ["tests/w.t.cpp"]
"""
        )
        self.header("u.h")
        self.header("v.h", "u.h")
        self.header("w.h")
        self.header("x.h")
        self.source("w.cpp", "w.h", "v.h")
        self.driver("tests/w.t.cpp", "w.h", "u.h", "x.h")
        report = self.report(
            [self.project.command("w.cpp"), self.project.command("tests/w.t.cpp")],
            1,
        )
        findings = {
            finding["evidence"][0]["target"]["component"]: finding
            for finding in report["findings"]
        }
        self.assertEqual(set(findings), {"u", "x"})
        self.assertEqual(
            findings["u"]["message"],
            "w_test includes u from the same package, but w depends on it only "
            "indirectly; a test driver may add only direct same-package "
            "dependencies of the component under test (2.14.4).",
        )
        self.assertEqual(
            findings["x"]["message"],
            "w_test includes x from the same package, but w does not directly "
            "depend on it; a test driver may add only direct same-package "
            "dependencies of the component under test (2.14.4).",
        )
        for finding in findings.values():
            self.assertEqual(finding["rule"], "test_drivers")
            self.assertEqual(finding["component"], "w")
            self.assertEqual(
                finding["evidence"][0]["basis"],
                "same_package_direct_dependency",
            )
        self.assertEqual(
            (findings["u"]["location"]["line"], findings["x"]["location"]["line"]),
            (2, 3),
        )
        self.assertEqual(findings["u"]["evidence"][0]["reason"], "indirect")
        self.assertEqual(findings["x"]["evidence"][0]["reason"], "not_direct")
        self.assertEqual(report["diagnostics"], [])

    def test_unproven_absence_is_a_gap_not_a_violation(self):
        self.project.config(
            """
[checks.test_drivers]
components = ["foo"]
[components.foo]
headers = ["include/foo.h"]
sources = ["foo.cpp"]
package = "p"
[components.other]
headers = ["include/other.h"]
package = "p"
[packages.p]
allow = []
[test_drivers.foo_test]
component = "foo"
sources = ["tests/foo.t.cpp"]
"""
        )
        self.header("foo.h")
        self.header("other.h")
        self.source("foo.cpp", "foo.h")
        self.driver("tests/foo.t.cpp", "foo.h", "other.h")
        # foo.cpp is declared but never compiled: the missing edge foo -> other
        # is not evidence that the dependency does not exist.
        report = self.report([self.project.command("tests/foo.t.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            [(item["rule"], item["code"]) for item in report["diagnostics"]],
            [
                ("test_drivers", "dependency_unproven"),
                ("test_drivers", "source_not_analyzed"),
            ],
        )
        self.assertEqual(report["checks"]["test_drivers"]["complete"], False)

    def test_confirmed_direct_dependency_survives_other_coverage_failures(self):
        self.project.config(
            """
[checks.test_drivers]
components = ["foo"]
[components.foo]
headers = ["include/foo.h"]
sources = ["foo.cpp", "missing.cpp"]
package = "p"
[components.base]
headers = ["include/base.h"]
package = "p"
[packages.p]
allow = []
[test_drivers.foo_test]
component = "foo"
sources = ["tests/foo.t.cpp"]
"""
        )
        self.header("foo.h")
        self.header("base.h")
        self.source("foo.cpp", "foo.h", "base.h")
        self.driver("tests/foo.t.cpp", "foo.h", "base.h")
        report = self.report(
            [self.project.command("foo.cpp"), self.project.command("tests/foo.t.cpp")],
            2,
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            [item["code"] for item in report["diagnostics"]],
            ["source_not_analyzed"],
        )
        self.assertEqual(report["checks"]["test_drivers"]["complete"], False)

    def test_cross_package_access_uses_the_production_policy(self):
        self.project.config(
            """
[checks.test_drivers]
components = ["app"]
[components.app]
headers = ["include/app.h"]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = ["phelper"]
[components.helper]
headers = ["include/helper.h"]
package = "phelper"
[packages.phelper]
allow = []
[test_drivers.app_test]
component = "app"
sources = ["tests/app.t.cpp"]
"""
        )
        self.header("app.h")
        self.header("helper.h")
        self.source("app.cpp", "app.h")
        self.driver("tests/app.t.cpp", "app.h", "helper.h")
        report = self.report(
            [self.project.command("app.cpp"), self.project.command("tests/app.t.cpp")],
            0,
        )
        self.assertEqual((report["findings"], report["diagnostics"]), ([], []))
        includes = {
            item["target"]["component"]: item
            for item in report["test_drivers"]["drivers"][0]["includes"]
        }
        # The helper is authorized although the component under test never
        # includes it: a cross-package grant does not need a production edge.
        self.assertEqual(includes["helper"]["verdict"], "allowed")
        self.assertEqual(includes["helper"]["basis"], "access_policy")
        self.assertEqual(
            includes["helper"]["policy"],
            {
                "field": "packages.papp.allow",
                "declaration": {
                    "field": "packages.papp.allow[0]",
                    "access": {"kind": "full"},
                },
            },
        )

    def test_narrowed_cross_package_grant_admits_only_the_listed_components(self):
        self.project.config(
            """
[checks.test_drivers]
components = ["app"]
[components.app]
headers = ["include/app.h"]
sources = ["app.cpp"]
package = "papp"
[package_groups.group]
[packages.papp]
group = "group"
allow = [{ unit = "phelper", components = ["other"] }]
[components.helper]
headers = ["include/helper.h"]
package = "phelper"
[packages.phelper]
group = "group"
allow = []
[components.other]
headers = ["include/other.h"]
package = "phelper"
[test_drivers.app_test]
component = "app"
sources = ["tests/app.t.cpp"]
"""
        )
        self.header("app.h")
        self.header("helper.h")
        self.header("other.h")
        self.source("app.cpp", "app.h")
        self.driver("tests/app.t.cpp", "app.h", "helper.h", "other.h")
        report = self.report(
            [self.project.command("app.cpp"), self.project.command("tests/app.t.cpp")],
            1,
        )
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], "test_drivers")
        self.assertEqual(finding["component"], "app")
        self.assertEqual(
            finding["message"],
            "app_test includes helper across the package boundary without an "
            "allowed direct dependency: packages.papp.allow[0] grants access to "
            "only part of phelper; component helper is outside that scope.",
        )
        self.assertEqual(finding["evidence"][0]["level"], "package")
        self.assertEqual(
            finding["evidence"][0]["policy"],
            {
                "field": "packages.papp.allow",
                "declaration": {
                    "field": "packages.papp.allow[0]",
                    "access": {
                        "kind": "partial",
                        "packages": [],
                        "components": ["other"],
                    },
                },
            },
        )
        includes = {
            item["target"]["component"]: item
            for item in report["test_drivers"]["drivers"][0]["includes"]
        }
        self.assertEqual(includes["helper"]["verdict"], "denied")
        self.assertEqual(includes["other"]["verdict"], "allowed")

    def test_undeclared_cross_package_policy_is_a_gap_not_a_violation(self):
        self.project.config(
            """
[checks.test_drivers]
components = ["app"]
[components.app]
headers = ["include/app.h"]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
[components.helper]
headers = ["include/helper.h"]
package = "phelper"
[packages.phelper]
allow = []
[test_drivers.app_test]
component = "app"
sources = ["tests/app.t.cpp"]
"""
        )
        self.header("app.h")
        self.header("helper.h")
        self.source("app.cpp", "app.h")
        self.driver("tests/app.t.cpp", "app.h", "helper.h")
        report = self.report(
            [self.project.command("app.cpp"), self.project.command("tests/app.t.cpp")],
            2,
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        (gap,) = report["diagnostics"]
        self.assertEqual(gap["rule"], "test_drivers")
        self.assertEqual(gap["code"], "policy_undeclared")
        self.assertEqual(gap["field"], "packages.papp.allow")
        self.assertEqual(gap["targets"], ["phelper"])
        self.assertEqual(report["checks"]["test_drivers"]["complete"], False)

    def test_driver_edges_do_not_enter_production_graphs_or_policy_checks(self):
        self.project.config(
            """
[checks.dependency_graph]
[checks.include_policy]
[checks.test_drivers]
components = ["app"]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
allow = []
[components.app]
headers = ["include/app.h"]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = []
[test_drivers.app_test]
component = "app"
sources = ["tests/app.t.cpp"]
"""
        )
        self.header("util.h")
        self.header("app.h")
        self.source("app.cpp", "app.h")
        self.driver("tests/app.t.cpp", "app.h", "util.h")
        report = self.report(
            [self.project.command("app.cpp"), self.project.command("tests/app.t.cpp")],
            1,
        )
        self.assertEqual(
            [finding["rule"] for finding in report["findings"]], ["test_drivers"]
        )
        self.assertEqual(
            report["findings"][0]["message"],
            "app_test includes util across the release unit boundary without an "
            "allowed direct dependency: packages.papp.allow explicitly allows "
            "none.",
        )
        # The test-driver include is retained in its own report and never
        # becomes a production edge for the cycles, levels or access policy.
        self.assertEqual(report["dependencies"]["observed"]["component"]["edges"], [])
        self.assertEqual(
            report["dependencies"]["observed"]["release_unit"]["edges"], []
        )
        self.assertTrue(report["checks"]["include_policy"]["complete"])
        self.assertEqual(
            {
                item["target"]["component"]
                for item in report["test_drivers"]["drivers"][0]["includes"]
            },
            {"app", "util"},
        )
        # Production coverage counts only the production files; the driver is
        # counted by its own rule instead.
        self.assertEqual(report["checks"]["dependency_graph"]["expected_files"], 3)
        self.assertEqual(report["checks"]["test_drivers"]["expected_files"], 3)

    def test_driver_ownership_is_validated(self):
        base = """
[checks.test_drivers]
[components.foo]
headers = ["include/foo.h"]
sources = ["foo.cpp"]
%s
"""
        self.header("foo.h")
        self.source("foo.cpp", "foo.h")
        cases = {
            "unknown component": (
                '[test_drivers.foo_test]\ncomponent = "bar"\nsources = ["tests/foo.t.cpp"]',
                "test_drivers.foo_test.component must name a declared component",
            ),
            "duplicate production source": (
                '[test_drivers.foo_test]\ncomponent = "foo"\nsources = ["foo.cpp"]',
                "duplicate input",
            ),
            "duplicate driver source": (
                '[test_drivers.first]\ncomponent = "foo"\nsources = ["tests/foo.t.cpp"]\n'
                '[test_drivers.second]\ncomponent = "foo"\nsources = ["tests/foo.t.cpp"]',
                "duplicate input",
            ),
            "invalid count": (
                '[test_drivers.foo_test]\ncomponent = "foo"\nsources = ["tests/foo.t.cpp"]',
                "checks.test_drivers.count must be an integer >= 1",
            ),
        }
        for name, (tables, message) in cases.items():
            with self.subTest(name=name):
                config = base % tables
                if name == "invalid count":
                    config = config.replace(
                        "[checks.test_drivers]",
                        "[checks.test_drivers]\ncount = 0",
                    )
                self.project.config(config)
                report = self.report([self.project.command("foo.cpp")], 2)
                self.assertEqual(report["status"], "error")
                self.assertIn(message, report["diagnostics"][0]["message"])


if __name__ == "__main__":
    unittest.main()
