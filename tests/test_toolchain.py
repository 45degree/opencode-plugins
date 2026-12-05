"""The toolchain search paths come from the compiler the database names."""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import test_cli


FAKE = """#!/bin/sh
if [ "$1" = "-E" ]; then
  echo query >> "$PWD/queries.log"
  {
    printf '#include "..." search starts here:\\n'
    printf '#include <...> search starts here:\\n'
    printf '%s\\n' "$PWD/vendor"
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

    def draft(self, commands, sections="", *arguments):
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
