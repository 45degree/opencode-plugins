import json
import unittest

import test_cli


class CheckSelectionTest(unittest.TestCase):
    # Borrow the temporary-project harness without inheriting its tests.
    setUp = test_cli.CLITest.setUp
    write = test_cli.CLITest.write
    config = test_cli.CLITest.config
    command = test_cli.CLITest.command
    check = test_cli.CLITest.check

    def files(self):
        self.write("include/a.h", "#pragma once\n")
        self.write("include/b.h", "#pragma once\n")
        self.write("include/legacy.h", "#pragma once\n")
        self.write("a.cpp", '#include "a.h"\n')
        self.write("b.cpp", '#include "b.h"\n')
        self.write("legacy.cpp", '#include "legacy.h"\n')
        return [self.command(name) for name in ("a.cpp", "b.cpp", "legacy.cpp")]

    def components(self, extra=""):
        return (
            """
[components.a]
headers = ["include/a.h"]
sources = ["a.cpp"]
[components.b]
headers = ["include/b.h"]
sources = ["b.cpp"]
[components.legacy]
headers = ["include/legacy.h"]
sources = ["legacy.cpp"]
"""
            + extra
        )

    def failure(self, sections):
        self.config(sections)
        self.write("build/compile_commands.json", "[]")
        import subprocess
        import sys

        return subprocess.run(
            [
                sys.executable,
                "-m",
                "cpp_arch_check.cli",
                "--config",
                str(self.root / "cpp-arch-check.toml"),
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
        )

    def test_except_components_selects_the_complement(self):
        self.config(
            '[checks.dependency_graph]\nexcept_components = ["legacy"]\n'
            + self.components()
        )
        report = self.check(self.files(), 0)
        self.assertEqual(report["checks"]["dependency_graph"]["components"], ["a", "b"])

    def test_except_components_must_name_known_components(self):
        run = self.failure(
            '[checks.dependency_graph]\nexcept_components = ["ghost"]\n'
            + self.components()
        )
        self.assertEqual(run.returncode, 2)
        self.assertIn(
            "checks.dependency_graph.except_components must select known components",
            run.stderr,
        )

    def test_except_components_must_not_overlap_the_selection(self):
        run = self.failure(
            '[checks.dependency_graph]\ncomponents = ["a"]\n'
            'except_components = ["a"]\n' + self.components()
        )
        self.assertEqual(run.returncode, 2)
        self.assertIn(
            "checks.dependency_graph.except_components must not overlap"
            " checks.dependency_graph.components",
            run.stderr,
        )

    def test_excepting_every_component_is_refused(self):
        run = self.failure(
            "[checks.dependency_graph]\n"
            'except_components = ["a", "b", "legacy"]\n' + self.components()
        )
        self.assertEqual(run.returncode, 2)
        self.assertIn("checks.dependency_graph selects no component", run.stderr)

    def test_hints_accept_except_components(self):
        self.config(
            "[checks.dependency_graph]\n"
            '[hints.header_coupling]\nexcept_components = ["legacy"]\n'
            + self.components()
        )
        report = self.check(self.files(), 0)
        self.assertEqual(
            report["hints"]["checks"]["header_coupling"]["components"], ["a", "b"]
        )


if __name__ == "__main__":
    unittest.main()
