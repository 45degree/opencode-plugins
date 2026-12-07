import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from cpp_arch_check import cli
from project import JOBS


class DefaultJobsTest(unittest.TestCase):
    def test_the_default_follows_the_cpus_and_the_memory_the_system_can_spare(self):
        cases = [
            (8, None, 4),
            (8, 20 << 30, 4),
            (8, 11 << 30, 3),
            (8, 8 << 30, 2),
            (8, 6 << 30, 1),
            (2, 64 << 30, 2),
        ]
        for cpus, free, expected in cases:
            with self.subTest(cpus=cpus, free=free):
                with mock.patch.object(cli.os, "cpu_count", return_value=cpus):
                    with mock.patch.object(cli, "_free_memory", return_value=free):
                        self.assertEqual(cli._default_jobs(), expected)


class CLITest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cpp architecture ")
        self.addCleanup(self.temporary.cleanup)
        # Clang reports real paths; drop any symlinked spelling of the root.
        self.root = Path(self.temporary.name).resolve()

    def write(self, name, contents):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # Bytes, not text mode: fixtures keep LF on Windows, where Clang
        # offsets are compared against them.
        path.write_bytes(contents.encode("utf-8"))

    def config(self, sections):
        self.write(
            "cpp-arch-check.toml",
            'version = 1\ncompile_commands = "build/compile_commands.json"\n'
            'output = "build/report.json"\n' + sections,
        )

    def command(self, file, *flags):
        return {
            "directory": "..",
            "file": file,
            "arguments": [
                "c++",
                "-std=c++20",
                "-Iinclude",
                *flags,
                "-c",
                file,
                "-o",
                "build/file.o",
            ],
        }

    def check(self, commands, expected_status):
        self.write("build/compile_commands.json", json.dumps(commands))
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "cpp_arch_check.cli",
                "--config",
                str(self.root / "cpp-arch-check.toml"),
                "--jobs",
                JOBS,
            ],
            cwd=self.temporary.name,
            capture_output=True,
            text=True,
        )
        path = self.root / "build/report.json"
        contents = path.read_text() if path.exists() else ""
        self.assertEqual(run.returncode, expected_status, f"{run.stderr}\n{contents}")
        self.assertFalse((self.root / "build/file.o").exists())
        return json.loads(contents)

    def test_own_header_uses_real_path_and_skips_comments(self):
        self.config(
            """
exclude_dirs = ["include/wrong"]
[checks.own_header_first]
[components.core]
headers = ["include/a/name.hpp", "include/detail.hpp", "include/wrong/name.hpp"]
sources = ["core.cpp", "has code.cpp", "detail.cpp"]
own_headers = { "core.cpp" = "include/a/name.hpp", "has code.cpp" = "include/a/name.hpp", "detail.cpp" = "include/detail.hpp" }
"""
        )
        for name in ("a/name.hpp", "wrong/name.hpp", "detail.hpp"):
            self.write(f"include/{name}", "#pragma once\n")
        self.write(
            "core.cpp",
            '\ufeff/* banner */\n// comment\n# include "a/name.hpp"\n#include <stddef.h>\n',
        )
        self.write("detail.cpp", '#include "wrong/name.hpp"\n#include "detail.hpp"\n')
        self.write("has code.cpp", 'int x;\n#include "a/name.hpp"\n')
        commands = [
            self.command("core.cpp"),
            self.command("detail.cpp"),
            {
                "directory": "..",
                "file": "has code.cpp",
                "command": "g++ -Iinclude -c 'has code.cpp' -o 'build/file.o'",
            },
        ]
        report = self.check(commands, 1)
        findings = {
            Path(item["location"]["file"]).name: item for item in report["findings"]
        }
        self.assertEqual(set(findings), {"detail.cpp", "has code.cpp"})
        self.assertEqual(findings["has code.cpp"]["evidence"][0]["first_token"], "int")
        actual = findings["detail.cpp"]["evidence"][0]["actual_include"]
        self.assertEqual(Path(actual).name, "name.hpp")
        self.assertIn("/wrong/", actual.replace("\\", "/"))

    def test_cycle_unites_active_edges_and_retains_compile_evidence(self):
        self.config(
            """
[checks.component_cycles]
components = ["b"]
[components.a]
headers = ["include/a.hpp"]
[components.b]
headers = ["include/b.hpp"]
"""
        )
        self.write(
            "include/a.hpp", '#pragma once\n#ifdef FORWARD\n#include "b.hpp"\n#endif\n'
        )
        self.write(
            "include/b.hpp", '#pragma once\n#ifndef FORWARD\n#include "a.hpp"\n#endif\n'
        )
        self.write("main.cpp", '#include "a.hpp"\n#include "b.hpp"\n')
        forward = self.command("main.cpp", "-DFORWARD", "-MMD", "-MF", "build/file.d")
        self.assertEqual(self.check([forward], 0)["status"], "passed")
        self.assertFalse((self.root / "build/file.d").exists())
        commands = [forward, self.command("main.cpp"), forward]
        report = self.check(commands, 1)
        self.assertEqual(report, self.check(commands, 1))
        self.assertEqual(report["translation_units"]["analyzed"], 2)
        cycle = report["findings"][0]["evidence"][0]
        self.assertEqual(cycle["cycle"], ["b", "a", "b"])
        self.assertEqual(
            [edge["includes"][0]["compile_entries"] for edge in cycle["edges"]],
            [[1], [0, 2]],
        )

    def test_transitive_checks_complete_types_and_public_inheritance(self):
        self.config(
            """
[checks.transitive_include]
components = ["client"]
[components.provider]
headers = ["include/provider.hpp"]
[components.bridge]
headers = ["include/public.hpp", "include/private.hpp"]
[components.client]
headers = ["include/fwd.hpp"]
sources = ["public.cpp", "private.cpp"]
"""
        )
        self.write(
            "include/provider.hpp",
            "#pragma once\nstruct Base { int member; };\nstruct Value {};\n"
            "int ordinary();\n#define ARCH_NUMBER 17\n",
        )
        self.write(
            "include/public.hpp",
            '#include "provider.hpp"\nstruct Public : public Base {};\n',
        )
        self.write(
            "include/private.hpp",
            '#include "provider.hpp"\nstruct Private : private Base {};\n',
        )
        self.write("include/fwd.hpp", "struct Value;\n")
        self.write(
            "public.cpp",
            '#include "fwd.hpp"\n#include "public.hpp"\n'
            "Value *opaque;\nValue complete;\nBase permitted;\n"
            "int a = Public{}.member;\nint b = ordinary();\nint c = ARCH_NUMBER;\n"
            "static_assert(sizeof(Value *) > 0);\nstatic_assert(sizeof(Value) > 0);\n",
        )
        self.write("private.cpp", '#include "private.hpp"\nBase required;\n')
        report = self.check(
            [self.command("public.cpp"), self.command("private.cpp")], 1
        )
        evidence = {
            (Path(item["location"]["file"]).name, item["location"]["line"]): item[
                "evidence"
            ][0]
            for item in report["findings"]
        }
        self.assertEqual(
            {key: item["symbol"] for key, item in evidence.items()},
            {
                ("public.cpp", 4): "Value",
                ("public.cpp", 7): "ordinary",
                ("public.cpp", 8): "ARCH_NUMBER",
                ("public.cpp", 10): "Value",
                ("private.cpp", 2): "Base",
            },
        )
        complete = evidence["public.cpp", 4]
        self.assertTrue(complete["requires_definition"])
        self.assertEqual(
            [Path(edge["target"]).name for edge in complete["include_chain"]],
            ["public.hpp", "provider.hpp"],
        )

    def test_header_use_requires_direct_include_before_the_use(self):
        self.config(
            """
[checks.transitive_include]
components = ["client"]
[components.client]
headers = ["include/client.hpp"]
sources = ["client.cpp"]
[components.provider]
headers = ["include/provider.hpp"]
"""
        )
        self.write("include/provider.hpp", "#pragma once\nint provided();\n")
        self.write("include/bridge.hpp", '#include "provider.hpp"\n')
        self.write("include/client.hpp", "inline int client() { return provided(); }\n")
        self.write(
            "client.cpp",
            '#include "bridge.hpp"\n#include "client.hpp"\n#include "provider.hpp"\nint ok = provided();\n',
        )
        report = self.check([self.command("client.cpp")], 1)
        (item,) = report["findings"]
        self.assertEqual(Path(item["location"]["file"]).name, "client.hpp")
        self.write(
            "include/client.hpp",
            '#include "provider.hpp"\ninline int client() { return provided(); }\n',
        )
        self.assertEqual(self.check([self.command("client.cpp")], 0)["findings"], [])

    def test_incomplete_report_preserves_findings_and_ignores_excluded_sources(self):
        self.config(
            """
exclude_dirs = ["vendor"]
[checks.own_header_first]
[checks.component_cycles]
[components.core]
headers = ["include/core.hpp", "include/unseen.hpp"]
sources = ["core.cpp", "broken.cpp", "missing.cpp", "vendor/excluded.cpp"]
own_headers = { "core.cpp" = "include/core.hpp", "broken.cpp" = "include/core.hpp", "missing.cpp" = "include/core.hpp" }
"""
        )
        self.write("include/core.hpp", "#pragma once\n")
        self.write("include/unseen.hpp", "#pragma once\n")
        self.write("core.cpp", 'int x;\n#include "core.hpp"\n')
        self.write("broken.cpp", '#include "core.hpp"\ninvalid cpp;\n')
        report = self.check(
            [
                self.command("core.cpp"),
                self.command("broken.cpp"),
                self.command("vendor/excluded.cpp"),
            ],
            2,
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            [item["rule"] for item in report["findings"]], ["own_header_first"]
        )
        self.assertEqual(report["translation_units"], {"analyzed": 1, "failed": 1})
        self.assertTrue(
            any(item["code"] == "header_not_observed" for item in report["diagnostics"])
        )
        self.assertTrue(
            any(item["code"] == "clang_diagnostic" for item in report["diagnostics"])
        )
        self.assertFalse(
            any("excluded.cpp" in str(item) for item in report["diagnostics"])
        )

    def test_using_overloads_resolve_to_the_provider_header(self):
        self.config(
            """
[checks.transitive_include]
components = ["client"]
[components.client]
sources = ["client.cpp"]
[components.provider]
headers = ["include/provider.hpp"]
"""
        )
        self.write(
            "include/provider.hpp",
            "namespace api { int call(int); int call(double); }\n",
        )
        self.write("include/bridge.hpp", '#include "provider.hpp"\n')
        self.write("client.cpp", '#include "bridge.hpp"\nusing api::call;\n')
        report = self.check([self.command("client.cpp")], 1)
        (item,) = report["findings"]
        self.assertEqual(item["location"]["line"], 2)
        self.assertEqual(item["evidence"][0]["symbol"], "api::call")
        self.assertEqual(report["diagnostics"], [])

    def test_forced_include_is_not_a_direct_source_dependency(self):
        self.config(
            """
[checks.transitive_include]
components = ["client"]
[components.client]
sources = ["client.cpp"]
[components.provider]
headers = ["include/provider.hpp"]
"""
        )
        self.write("include/provider.hpp", "struct Provider {};\n")
        self.write("client.cpp", "Provider value;\n")
        report = self.check([self.command("client.cpp", "-include", "provider.hpp")], 1)
        (item,) = report["findings"]
        self.assertEqual(
            item["evidence"][0]["include_chain"],
            [
                {
                    "kind": "forced_include",
                    "target": str(self.root / "include/provider.hpp"),
                },
            ],
        )


if __name__ == "__main__":
    unittest.main()
