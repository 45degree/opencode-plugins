"""The toolchain search paths come from the compiler the database names."""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import test_cli


FAKE = """#!/bin/sh
if [ "$1" = "-dumpmachine" ]; then
  echo x86_64-w64-mingw32
  exit 0
fi
if [ "$1" = "-E" ]; then
  echo query >> "$PWD/queries.log"
  {
    printf '#include "..." search starts here:\\n'
    printf '#include <...> search starts here:\\n'
    printf '%s\\n' "$PWD/vendor"
    printf '%s (framework directory)\\n' "$PWD/frameworks"
    if [ -n "$CPATH" ]; then printf '%s\\n' "$CPATH"; fi
    printf 'End of search list.\\n'
  } >&2
  exit 0
fi
exit 1
"""


@unittest.skipIf(os.name == "nt", "the fake compiler is a shell script")
class ToolchainPathsTest(unittest.TestCase):
    # Borrow the temporary-project harness without inheriting its tests.
    setUp = test_cli.CLITest.setUp
    write = test_cli.CLITest.write
    config = test_cli.CLITest.config

    def command(self, *arguments):
        return {
            "directory": "..",
            "file": "main.cpp",
            "arguments": [
                str(self.root / "bin/my-clang++"),
                "-std=c++20",
                *arguments,
                "-c",
                "main.cpp",
                "-o",
                "build/file.o",
            ],
        }

    def draft(self, commands, sections="", *arguments, env=None):
        self.config(sections)
        self.write("build/compile_commands.json", json.dumps(commands))
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "cpp_arch_check.cli",
                "--config",
                str(self.root / "cpp-arch-check.toml"),
                "suggest-ownership",
                *arguments,
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        return run.stdout

    def compiler(self):
        self.write("bin/my-clang++", FAKE)
        (self.root / "bin/my-clang++").chmod(0o755)
        self.write("vendor/third.h", "#pragma once\n")
        self.write("main.cpp", "#include <third.h>\n")

    def test_the_compiler_search_paths_mark_vendor_headers_system(self):
        self.compiler()
        draft = self.draft([self.command()])
        # third.h is found only through the compiler's own search list and is
        # therefore a system header, not a component candidate.
        self.assertNotIn("[components.third]", draft)
        self.assertIn(
            "# Ownership scope: 0 generated files, 0 test files,"
            " 1 system headers excluded.\n",
            draft,
        )
        self.assertIn("main.cpp: unpaired_source", draft)

    def test_failing_queries_fall_back_to_the_entry_arguments(self):
        self.compiler()
        self.write("bin/broken-clang++", "#!/bin/sh\nexit 1\n")
        (self.root / "bin/broken-clang++").chmod(0o755)
        command = self.command("-Ivendor")
        command["arguments"][0] = str(self.root / "bin/broken-clang++")
        # The compiler answers no search list, so the entry's own -I decides.
        draft = self.draft([command])
        self.assertIn("[components.third]", draft)
        self.assertIn(
            "# Ownership scope: 0 generated files, 0 test files,"
            " 0 system headers excluded.\n",
            draft,
        )

    def test_a_missing_compiler_keeps_the_draft_working(self):
        self.compiler()
        command = self.command("-Ivendor")
        command["arguments"][0] = str(self.root / "bin/nothing-clang++")
        draft = self.draft([command])
        self.assertIn("[components.third]", draft)

    def test_directories_the_entry_names_are_not_repeated(self):
        from cpp_arch_check.inputs.compilation import analysis_arguments

        self.write("bin/my-clang++", FAKE)
        (self.root / "bin/my-clang++").chmod(0o755)
        executable = str(self.root / "bin/my-clang++")
        argv = analysis_arguments(
            [executable, "-std=c++20", "-Ivendor", "-c", "main.cpp"], None, self.root
        )
        # vendor is already named, relative to the entry directory, so the
        # absolute spelling from the compiler is not added again.
        self.assertIn("-Ivendor", argv)
        self.assertNotIn(str(self.root / "vendor"), argv)
        self.assertNotIn("-isystem", argv)
        self.assertIn("-iframework", argv)
        self.assertIn(str(self.root / "frameworks"), argv)
        self.assertEqual(
            argv[argv.index("-target") + 1], "x86_64-w64-mingw32"
        )

    def test_nostdinc_suppresses_the_search_paths(self):
        from cpp_arch_check.inputs.compilation import analysis_arguments

        self.write("bin/my-clang++", FAKE)
        (self.root / "bin/my-clang++").chmod(0o755)
        executable = str(self.root / "bin/my-clang++")
        argv = analysis_arguments(
            [executable, "-nostdinc", "-c", "main.cpp"], None, self.root
        )
        self.assertNotIn("-isystem", argv)
        self.assertNotIn("-iframework", argv)

    def test_a_failing_compiler_with_a_search_list_is_ignored(self):
        from cpp_arch_check.inputs.compilation import analysis_arguments

        self.write(
            "bin/fail-clang++",
            "#!/bin/sh\n"
            "printf '#include <...> search starts here:\\n%s\\nEnd of search list.\\n'"
            ' "$PWD/vendor" >&2\n'
            "exit 1\n",
        )
        (self.root / "bin/fail-clang++").chmod(0o755)
        executable = str(self.root / "bin/fail-clang++")
        argv = analysis_arguments([executable, "-c", "main.cpp"], None, self.root)
        self.assertNotIn("-isystem", argv)

    def test_cpath_is_not_part_of_the_compiler_search_list(self):
        self.compiler()
        self.write("include/extra.h", "#pragma once\n")
        self.write("main.cpp", "#include <extra.h>\n")
        # extra.h resolves through the project -I only; CPATH is not a
        # compiler default, so the probe must not treat it as one.
        command = self.command("-Iinclude")
        environment = {**os.environ, "CPATH": str(self.root / "include")}
        draft = self.draft([command], "", env=environment)
        self.assertIn("[components.extra]", draft)

    def test_a_changed_compiler_invalidates_the_cache(self):
        self.compiler()
        draft = self.draft([self.command()], "", "--cache", "cache")
        self.assertIn("1 entries parsed", draft)
        # A newer compiler reports a different search list.
        self.write(
            "vendor2/third.h",
            "#pragma once\n",
        )
        self.write(
            "bin/my-clang++",
            FAKE.replace("$PWD/vendor", "$PWD/vendor2"),
        )
        (self.root / "bin/my-clang++").chmod(0o755)
        draft = self.draft([self.command()], "", "--cache", "cache")
        self.assertIn("1 entries parsed, 0 entries reused", draft)
        self.assertIn(
            "# Ownership scope: 0 generated files, 0 test files,"
            " 1 system headers excluded.\n",
            draft,
        )

    def test_gcc_drivers_report_their_own_target(self):
        self.compiler()
        self.write("bin/my-g++", FAKE)
        (self.root / "bin/my-g++").chmod(0o755)
        command = self.command()
        command["arguments"][0] = str(self.root / "bin/my-g++")
        draft = self.draft([command])
        # MinGW's libstdc++ must be parsed as MinGW, so the driver's target is
        # applied even when libclang itself targets MSVC.
        self.assertIn(
            "# Ownership scope: 0 generated files, 0 test files,"
            " 1 system headers excluded.\n",
            draft,
        )
        self.assertNotIn("[components.third]", draft)

    def test_same_target_normalizes_architectures_and_operating_systems(self):
        from cpp_arch_check.inputs.toolchain import same_target

        self.assertTrue(same_target("arm64-apple-macosx27.2.0", "aarch64-apple-darwin24.0.0"))
        self.assertTrue(same_target("x86_64-linux-gnu", "x86_64-unknown-linux-gnu"))
        self.assertFalse(
            same_target("x86_64-w64-mingw32", "x86_64-pc-windows-msvc")
        )
        self.assertFalse(
            same_target("aarch64-linux-android", "aarch64-unknown-linux-gnu")
        )

    def test_the_search_paths_are_read_once_per_compiler(self):
        self.compiler()
        self.write("second.cpp", "#include <third.h>\n")
        commands = [
            self.command(),
            {
                "directory": "..",
                "file": "second.cpp",
                "arguments": [
                    str(self.root / "bin/my-clang++"),
                    "-std=c++20",
                    "-c",
                    "second.cpp",
                    "-o",
                    "build/file.o",
                ],
            },
        ]
        draft = self.draft(commands)
        self.assertEqual(
            (self.root / "queries.log").read_text().splitlines(), ["query"]
        )
        self.assertIn("1 system headers excluded", draft)


if __name__ == "__main__":
    unittest.main()
