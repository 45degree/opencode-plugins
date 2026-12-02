from pathlib import Path
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


RULE = "local_redeclaration"


def sites(evidence):
    """Return (file, component, line) of the local and the provider declaration."""
    return tuple(
        (
            Path(part["location"]["file"]).name,
            part["component"],
            part["location"]["line"],
        )
        for part in (evidence["redeclaration"], evidence["provider"])
    )


class LocalRedeclarationTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def test_local_extern_and_prototype_are_reported_with_use_and_provider(self):
        project = self.project
        project.config(
            """
[checks.local_redeclaration]
components = ["client"]
[components.api]
headers = ["include/api.hpp"]
sources = ["api.cpp"]
[components.client]
sources = ["client.cpp"]
"""
        )
        project.write(
            "include/api.hpp",
            "#pragma once\nextern int counter;\nint compute(int);\n",
        )
        project.write("api.cpp", '#include "api.hpp"\n')
        project.write(
            "client.cpp",
            "extern int counter;\nint compute(int);\nint use = counter + compute(1);\n",
        )
        report = project.check(
            [project.command("api.cpp"), project.command("client.cpp")], 1
        )
        findings = {item["evidence"][0]["symbol"]: item for item in report["findings"]}
        self.assertEqual(set(findings), {"counter", "compute"})
        counter = findings["counter"]
        self.assertEqual(counter["rule"], RULE)
        self.assertEqual(counter["sections"], ["1.11.1"])
        self.assertEqual(counter["component"], "client")
        self.assertEqual(
            (Path(counter["location"]["file"]).name, counter["location"]["line"]),
            ("client.cpp", 1),
        )
        evidence = counter["evidence"][0]
        self.assertEqual(
            sites(evidence), (("client.cpp", "client", 1), ("api.hpp", "api", 2))
        )
        self.assertEqual(evidence["kind"], "VAR_DECL")
        self.assertEqual(evidence["language"], "C++")
        self.assertEqual(evidence["basis"], "use")
        self.assertEqual(evidence["provider"]["compile_entries"], [0])
        self.assertEqual(evidence["redeclaration"]["compile_entries"], [1])
        self.assertEqual(
            [
                (
                    Path(use["location"]["file"]).name,
                    use["location"]["line"],
                    use["compile_entries"],
                )
                for use in evidence["uses"]
            ],
            [("client.cpp", 3, [1])],
        )
        self.assertEqual(evidence["compile_entries"], [0, 1])
        self.assertEqual(
            sites(findings["compute"]["evidence"][0]),
            (("client.cpp", "client", 2), ("api.hpp", "api", 3)),
        )
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["1.11.1"],
                "components": ["client"],
                "expected_files": 2,
                "covered_files": 2,
                "complete": True,
            },
        )
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(report["status"], "violations")

    def test_visible_provider_header_and_unused_declarations_need_strict_mode(self):
        project = self.project
        sections = """
[checks.local_redeclaration]
components = ["client"]
[components.api]
headers = ["include/api.hpp"]
sources = ["api.cpp"]
[components.client]
sources = ["client.cpp"]
"""
        project.config(sections)
        project.write(
            "include/api.hpp",
            "#pragma once\nextern int counter;\nint compute(int);\n",
        )
        project.write("api.cpp", '#include "api.hpp"\n')
        project.write(
            "client.cpp",
            '#include "api.hpp"\nextern int counter;\nint compute(int);\n'
            "int use = counter + compute(1);\n",
        )
        commands = [project.command("api.cpp"), project.command("client.cpp")]
        # The provider declarations are visible at the use point, so ordinary
        # mode has nothing to report.
        report = project.check(commands, 0)
        self.assertEqual(report["findings"], [])
        self.assertTrue(report["checks"][RULE]["complete"])
        self.assertEqual(report["status"], "passed")
        # Strict mode reports the confirmed cross-component redeclarations even
        # though the provider header was already visible.
        project.config(
            sections.replace(
                "[checks.local_redeclaration]\n",
                "[checks.local_redeclaration]\nstrict = true\n",
            )
        )
        report = project.check(commands, 1)
        findings = {item["evidence"][0]["symbol"]: item for item in report["findings"]}
        self.assertEqual(set(findings), {"counter", "compute"})
        self.assertEqual(
            {item["evidence"][0]["basis"] for item in findings.values()}, {"strict"}
        )
        self.assertEqual(
            [
                use["location"]["line"]
                for use in findings["counter"]["evidence"][0]["uses"]
            ],
            [4],
        )
        # A declaration without any use is still a strict-mode violation.
        project.write(
            "client.cpp",
            '#include "api.hpp"\nextern int counter;\nint compute(int);\n',
        )
        report = project.check(commands, 1)
        findings = {item["evidence"][0]["symbol"]: item for item in report["findings"]}
        self.assertEqual(set(findings), {"counter", "compute"})
        self.assertEqual(findings["counter"]["evidence"][0]["uses"], [])
        # Ordinary mode stays silent for the same unused declarations.
        project.config(sections)
        report = project.check(commands, 0)
        self.assertEqual(report["findings"], [])

    def test_forward_declarations_and_different_entities_are_not_reported(self):
        project = self.project
        project.config(
            """
[checks.local_redeclaration]
strict = true
components = ["client"]
[components.api]
headers = ["include/api.hpp"]
sources = ["api.cpp"]
[components.client]
sources = ["client.cpp"]
"""
        )
        project.write(
            "include/api.hpp",
            "#pragma once\nclass Widget;\nstruct Settings;\n"
            "extern int counter;\nint compute(int);\nint native_value();\n",
        )
        project.write("api.cpp", '#include "api.hpp"\n')
        project.write(
            "client.cpp",
            "class Widget;\nstruct Settings;\n"
            "extern double counter;\n"
            "int compute(double);\n"
            'extern "C" int native_value();\n',
        )
        report = project.check(
            [project.command("api.cpp"), project.command("client.cpp")], 0
        )
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertTrue(report["checks"][RULE]["complete"])

    def test_same_component_local_redeclaration_is_reported_when_used(self):
        project = self.project
        project.config(
            """
[checks.local_redeclaration]
[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp", "core_api.cpp"]
"""
        )
        project.write(
            "include/core.hpp",
            "#pragma once\nextern int counter;\nint compute(int);\n",
        )
        project.write("core_api.cpp", '#include "core.hpp"\n')
        project.write(
            "core.cpp",
            "extern int counter;\nint compute(int);\nint use = counter + compute(1);\n",
        )
        report = project.check(
            [project.command("core_api.cpp"), project.command("core.cpp")], 1
        )
        findings = {item["evidence"][0]["symbol"]: item for item in report["findings"]}
        self.assertEqual(set(findings), {"counter", "compute"})
        for finding in findings.values():
            self.assertEqual(finding["component"], "core")
            self.assertEqual(finding["evidence"][0]["provider"]["component"], "core")
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["1.11.1"],
                "components": ["core"],
                "expected_files": 3,
                "covered_files": 3,
                "complete": True,
            },
        )

    def test_mutually_exclusive_configurations_are_a_coverage_gap(self):
        project = self.project
        project.config(
            """
[checks.local_redeclaration]
components = ["client"]
[components.api]
headers = ["include/api.hpp"]
sources = ["api.cpp"]
[components.client]
sources = ["client.cpp"]
"""
        )
        project.write(
            "include/api.hpp",
            "#pragma once\n#if SHAPE == 2\nextern int counter;\n#endif\n",
        )
        project.write("api.cpp", '#include "api.hpp"\n')
        project.write(
            "client.cpp", "extern int counter;\nint use = counter + counter;\n"
        )
        report = project.check(
            [
                project.command("api.cpp", "-DSHAPE=2"),
                project.command("client.cpp", "-DSHAPE=1"),
            ],
            2,
        )
        self.assertEqual(report["findings"], [])
        (gap,) = [item for item in report["diagnostics"] if item["rule"] == RULE]
        self.assertEqual(gap["code"], "exclusive_configuration")
        self.assertEqual(gap["subject"], "counter")
        self.assertEqual((Path(gap["file"]).name, gap["line"]), ("api.hpp", 3))
        self.assertEqual(gap["conflicts"], ["-DSHAPE=1 against -DSHAPE=2"])
        self.assertIn("exclude each other", gap["message"])
        self.assertFalse(report["checks"][RULE]["complete"])
        self.assertEqual(report["status"], "incomplete")

    def test_several_components_declaring_the_provider_are_a_coverage_gap(self):
        project = self.project
        project.config(
            """
[checks.local_redeclaration]
components = ["client"]
[components.api]
headers = ["include/api.hpp"]
sources = ["api.cpp"]
[components.bridge]
headers = ["include/bridge.hpp"]
sources = ["bridge.cpp"]
[components.client]
sources = ["client.cpp"]
"""
        )
        project.write("include/api.hpp", "#pragma once\nextern int counter;\n")
        project.write("include/bridge.hpp", "#pragma once\nextern int counter;\n")
        project.write("api.cpp", '#include "api.hpp"\n')
        project.write("bridge.cpp", '#include "bridge.hpp"\n')
        project.write(
            "client.cpp", "extern int counter;\nint use = counter + counter;\n"
        )
        report = project.check(
            [
                project.command("api.cpp"),
                project.command("bridge.cpp"),
                project.command("client.cpp"),
            ],
            2,
        )
        self.assertEqual(report["findings"], [])
        (gap,) = [item for item in report["diagnostics"] if item["rule"] == RULE]
        self.assertEqual(gap["code"], "ambiguous_provider")
        self.assertEqual(gap["subject"], "counter")
        self.assertEqual((Path(gap["file"]).name, gap["line"]), ("client.cpp", 1))
        self.assertIn("'api'", gap["message"])
        self.assertIn("'bridge'", gap["message"])
        self.assertEqual(
            [
                (Path(item["location"]["file"]).name, item["component"])
                for item in gap["providers"]
            ],
            [("api.hpp", "api"), ("bridge.hpp", "bridge")],
        )
        self.assertFalse(report["checks"][RULE]["complete"])
        self.assertEqual(report["status"], "incomplete")

    def test_strict_option_must_be_a_boolean(self):
        project = self.project
        project.config(
            """
[checks.local_redeclaration]
strict = "yes"
[components.client]
sources = ["client.cpp"]
"""
        )
        project.write("client.cpp", "int use = 1;\n")
        report = project.check([project.command("client.cpp")], 2)
        self.assertEqual(report["status"], "error")
        self.assertEqual(
            [item["code"] for item in report["diagnostics"]], ["run_error"]
        )


if __name__ == "__main__":
    unittest.main()
