import unittest

from project import Project


class AdvisoryHintsTest(unittest.TestCase):
    def test_hints_are_opt_in_and_do_not_change_exit_status(self):
        project = Project(self)
        project.config(
            """
[checks.own_header_first]

[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp"]
"""
        )
        project.write("include/core.hpp", "#pragma once\nint core_value();\n")
        # The first substantive token is not the own include: a confirmed violation.
        project.write("core.cpp", "int core_value() { return 1; }\n")
        commands = [project.command("core.cpp")]
        report = project.check(commands, 1)
        self.assertNotIn("hints", report)
        self.assertEqual(
            [item["rule"] for item in report["findings"]], ["own_header_first"]
        )

        path = project.root / "cpp-arch-check.toml"
        project.write(
            "cpp-arch-check.toml",
            path.read_text(encoding="utf-8") + "\n[hints.header_coupling]\n",
        )
        report = project.check(commands, 1)
        self.assertEqual(
            [item["rule"] for item in report["findings"]], ["own_header_first"]
        )
        self.assertEqual(report["hints"]["items"], [])
        self.assertIn("header_coupling", report["hints"]["checks"])

    def test_unnecessary_include_uses_observed_uses_and_keeps_limits(self):
        project = Project(self)
        project.config(
            """
[checks.component_cycles]

[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp"]

[components.util]
headers = ["include/util.hpp"]

[components.other]
headers = ["include/other.hpp"]

[hints.unnecessary_includes]
components = ["core"]
"""
        )
        project.write("include/core.hpp", "#pragma once\nint core_value();\n")
        project.write("include/util.hpp", "#pragma once\nint util_value();\n")
        project.write("include/other.hpp", "#pragma once\nint other_value();\n")
        project.write(
            "core.cpp",
            '#include "core.hpp"\n'
            '#include "util.hpp"\n'
            '#include "other.hpp"\n'
            "int core_value() { return util_value(); }\n",
        )

        report = project.check([project.command("core.cpp")], 0)
        (item,) = report["hints"]["items"]
        self.assertEqual(item["hint"], "unnecessary_includes")
        self.assertEqual(item["location"]["line"], 3)
        self.assertEqual(
            item["evidence"]["target"]["file"], project.path("include/other.hpp")
        )
        self.assertTrue(item["limits"])
        self.assertEqual(
            (item["component"], item["evidence"]["observed_uses"]), ("core", 0)
        )
        self.assertNotIn("unnecessary_includes", report["checks"])
        self.assertTrue(report["hints"]["checks"]["unnecessary_includes"]["complete"])

    def test_header_coupling_points_at_the_cross_component_include(self):
        project = Project(self)
        project.config(
            """
[checks.component_cycles]

[components.app]
headers = ["include/app.hpp"]
sources = ["app.cpp"]

[components.dep]
headers = ["include/dep.hpp"]

[hints.header_coupling]
components = ["app"]
"""
        )
        project.write("include/dep.hpp", "#pragma once\nclass Dep {};\n")
        project.write(
            "include/app.hpp",
            '#pragma once\n#include "dep.hpp"\nclass App { Dep dep; };\n',
        )
        project.write("app.cpp", '#include "app.hpp"\n')

        report = project.check([project.command("app.cpp")], 0)
        (item,) = report["hints"]["items"]
        self.assertEqual(item["hint"], "header_coupling")
        self.assertEqual(item["evidence"]["source"]["component"], "app")
        self.assertEqual(item["evidence"]["target"]["component"], "dep")
        self.assertEqual(item["location"]["file"], project.path("include/app.hpp"))
        self.assertEqual(item["location"]["line"], 2)

    def test_multiple_public_classes_ignores_nested_and_private_names(self):
        project = Project(self)
        project.config(
            """
[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp"]
private_patterns = ["*_"]

[hints.multiple_public_classes]
"""
        )
        project.write(
            "include/core.hpp",
            """#pragma once
class One { class Nested {}; };
class Two {};
class Three_ {};
""",
        )
        project.write("core.cpp", '#include "core.hpp"\n')

        report = project.check([project.command("core.cpp")], 0)
        (item,) = report["hints"]["items"]
        names = [entry["name"] for entry in item["evidence"]["classes"]]
        self.assertEqual(item["hint"], "multiple_public_classes")
        # One and Two are top-level; Nested is not, and Three_ is private.
        self.assertEqual(names, ["One", "Two"])

    def test_interface_differences_requires_conflicting_contexts(self):
        project = Project(self)
        project.config(
            """
[components.core]
headers = ["include/api.hpp"]
sources = ["first.cpp", "second.cpp"]

[hints.interface_differences]
"""
        )
        project.write(
            "include/api.hpp",
            """#pragma once
#if FEATURE == 1
int value(int input);
#else
double value(int input);
#endif
""",
        )
        for source in ("first.cpp", "second.cpp"):
            project.write(source, '#include "api.hpp"\n')

        report = project.check(
            [
                project.command("first.cpp", "-DFEATURE=1"),
                project.command("second.cpp", "-DFEATURE=2"),
            ],
            0,
        )
        (item,) = report["hints"]["items"]
        self.assertEqual(item["hint"], "interface_differences")
        self.assertEqual(item["evidence"]["name"], "value")
        self.assertEqual(
            [variant["canonical_type"] for variant in item["evidence"]["variants"]],
            ["int (int)", "double (int)"],
        )
        self.assertEqual(
            item["evidence"]["conflicts"], ["-DFEATURE=1 against -DFEATURE=2"]
        )
        self.assertTrue(report["hints"]["checks"]["interface_differences"]["complete"])

    def test_test_resources_flags_paths_and_environment_literals(self):
        project = Project(self)
        project.config(
            """
[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp"]

[test_drivers.core]
component = "core"
sources = ["core.t.cpp"]

[hints.test_resources]
"""
        )
        project.write("include/core.hpp", "#pragma once\nint core_value();\n")
        project.write(
            "core.cpp", '#include "core.hpp"\nint core_value() { return 1; }\n'
        )
        project.write(
            "core.t.cpp",
            '#include "core.hpp"\n'
            "#include <cstdlib>\n"
            "int test() {\n"
            '  const char* path = "data/input.txt";\n'
            '  const char* label = "ordinary message";\n'
            '  return std::getenv("HOME") != nullptr;\n'
            "}\n",
        )

        report = project.check([project.command("core.t.cpp")], 0)
        items = report["hints"]["items"]
        self.assertEqual(
            [(item["evidence"]["value"], item["evidence"]["kind"]) for item in items],
            [("data/input.txt", "path"), ("HOME", "runtime_call")],
        )
        self.assertTrue(all(item["hint"] == "test_resources" for item in items))
        self.assertTrue(all(item["limits"] for item in items))

    def test_reachability_is_an_include_graph_metric_not_ccd(self):
        project = Project(self)
        project.config(
            """
[components.alpha]
headers = ["include/alpha.hpp"]
sources = ["alpha.cpp"]

[components.beta]
headers = ["include/beta.hpp"]
sources = ["beta.cpp"]

[components.gamma]
headers = ["include/gamma.hpp"]
sources = ["gamma.cpp"]

[hints.reachability]
"""
        )
        for name in ("alpha", "beta", "gamma"):
            project.write(f"include/{name}.hpp", f"#pragma once\nint {name}_value();\n")
            project.write(f"{name}.cpp", f'#include "{name}.hpp"\n')
        project.write("alpha.cpp", '#include "alpha.hpp"\n#include "beta.hpp"\n')
        project.write("beta.cpp", '#include "beta.hpp"\n#include "gamma.hpp"\n')

        report = project.check(
            [
                project.command("alpha.cpp"),
                project.command("beta.cpp"),
                project.command("gamma.cpp"),
            ],
            0,
        )
        metric = report["hints"]["metrics"]["include_reachability"]
        self.assertEqual(
            metric["metric"], "reachable_components_in_observed_include_graph"
        )
        self.assertFalse(metric["ccd"])
        self.assertEqual(metric["components"]["alpha"]["transitive"], ["beta", "gamma"])
        self.assertEqual(metric["components"]["alpha"]["transitive_count"], 2)
        self.assertEqual(metric["components"]["gamma"]["transitive_count"], 0)
        self.assertTrue(any("CCD" in limit for limit in metric["limits"]))

    def test_missing_hint_evidence_is_not_a_coverage_gap(self):
        project = Project(self)
        project.config(
            """
[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp"]

[hints.multiple_public_classes]
"""
        )
        project.write(
            "include/core.hpp", "#pragma once\nclass One {};\nclass Two {};\n"
        )
        # The header is never entered, so no class is observed.
        project.write("core.cpp", "int main() { return 0; }\n")

        report = project.check([project.command("core.cpp")], 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertFalse(
            report["hints"]["checks"]["multiple_public_classes"]["complete"]
        )
        self.assertEqual(report["hints"]["items"], [])

    def test_unknown_hint_is_a_configuration_error(self):
        project = Project(self)
        project.config(
            """
[components.core]
sources = ["core.cpp"]

[hints.not_a_hint]
"""
        )
        project.write("core.cpp", "int main() { return 0; }\n")
        report = project.check([project.command("core.cpp")], 2)
        self.assertEqual(report["status"], "error")
        self.assertIn("hints has unknown fields", report["diagnostics"][0]["message"])


if __name__ == "__main__":
    unittest.main()
