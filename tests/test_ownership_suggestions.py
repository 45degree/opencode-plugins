"""Ownership suggestions through the real CLI.

The seam is ``cpp-arch-check --config FILE suggest-ownership``: its exit
code, the TOML draft on stdout and stderr. Every assertion goes through a
real process and a real temporary project.
"""

import json
import os
import re
import subprocess
import sys
import tomllib
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


class OwnershipSuggestionsTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    @property
    def root(self):
        return self.project.root

    def suggest(self, commands, *arguments, text=True):
        self.project.write("build/compile_commands.json", json.dumps(commands))
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "cpp_arch_check.cli",
                "--config",
                str(self.root / "cpp-arch-check.toml"),
                "suggest-ownership",
                *map(str, arguments),
            ],
            cwd=self.root,
            capture_output=True,
            text=text,
        )

    def database_only_project(self, head=""):
        """Two paired sources beside an application entry that is declared."""
        self.project.config(
            head
            + """
[checks.dependency_graph]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        self.project.write(
            "app/main.cpp",
            '#include "balpu/balpu_parser.h"\n#include "balpu/balpu_scanner.h"\n',
        )
        self.project.write("balpu_parser.cpp", '#include "balpu/balpu_parser.h"\n')
        self.project.write("balpu_scanner.cpp", '#include "balpu/balpu_scanner.h"\n')
        self.project.write(
            "include/balpu/balpu_parser.h", '#pragma once\n#include "balpu_scanner.h"\n'
        )
        self.project.write("include/balpu/balpu_scanner.h", "#pragma once\n")
        return [
            self.project.command("app/main.cpp"),
            self.project.command("balpu_parser.cpp"),
            self.project.command("balpu_scanner.cpp"),
        ]

    def test_database_sources_pair_with_same_stem_headers_in_include_directories(self):
        commands = self.database_only_project()
        original = (self.root / "cpp-arch-check.toml").read_text()
        run = self.suggest(commands)
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        # The configuration is a verbatim prefix; proposals only follow it.
        self.assertTrue(run.stdout.startswith(original), run.stdout)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(
            draft["components"],
            {
                "main": {"sources": ["app/main.cpp"]},
                "balpu_parser": {
                    "headers": ["include/balpu/balpu_parser.h"],
                    "sources": ["balpu_parser.cpp"],
                },
                "balpu_scanner": {
                    "headers": ["include/balpu/balpu_scanner.h"],
                    "sources": ["balpu_scanner.cpp"],
                },
            },
        )
        # No package without CMake metadata, and no dependency policy at all.
        self.assertEqual(
            set(draft),
            {"version", "compile_commands", "output", "checks", "components"},
        )
        # Identifiable candidates carry their provenance.
        self.assertIn(
            "# [balpu_parser] proposed\n"
            "#   sources: 1 by same-root include\n"
            "#   compile entries 1\n",
            run.stdout,
        )
        # Read-only: no report, no configuration change.
        self.assertFalse((self.root / "build/report.json").exists())
        self.assertEqual((self.root / "cpp-arch-check.toml").read_text(), original)

    def test_a_crlf_configuration_is_printed_byte_for_byte(self):
        commands = self.database_only_project()
        original = (self.root / "cpp-arch-check.toml").read_bytes()
        crlf = original.replace(b"\n", b"\r\n")
        (self.root / "cpp-arch-check.toml").write_bytes(crlf)
        run = self.suggest(commands, text=False)
        self.assertEqual((run.returncode, run.stderr), (0, b""), run.stderr)
        # No newline translation: CRLF must not come out as CR CR LF, and the
        # proposals that follow keep their own LF endings.
        self.assertTrue(run.stdout.startswith(crlf), run.stdout)
        self.assertNotIn(b"\r", run.stdout[len(crlf) :])

    def test_duplicate_entries_count_once_and_keep_every_compile_entry(self):
        commands = self.database_only_project('exclude_dirs = ["vendor"]\n')
        commands = [
            commands[0],
            # A command string is the only entry of the parser: its include
            # directory has to come from the quoted command.
            self.project.command("balpu_parser.cpp", text=True),
            commands[2],
            commands[2],
            commands[2],
            {
                "directory": "..",
                "file": "vendor/excluded.cpp",
                "arguments": ["c++", "-c", "vendor/excluded.cpp"],
            },
            {"directory": "..", "arguments": ["c++", "-c"]},
            {
                "directory": "..",
                "file": "legacy.f90",
                "arguments": ["gfortran", "-c", "legacy.f90"],
            },
        ]
        run = self.suggest(commands)
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(
            draft["components"]["balpu_parser"],
            {
                "headers": ["include/balpu/balpu_parser.h"],
                "sources": ["balpu_parser.cpp"],
            },
        )
        self.assertIn(
            "#   sources: 1 by same-root include\n#   compile entries 2-4\n", run.stdout
        )
        self.assertIn(
            "# Compilation database build/compile_commands.json: 8 entries"
            " (5 C or C++ sources, 1 excluded, 1 invalid, 1 other files).\n",
            run.stdout,
        )
        self.assertNotIn("excluded.cpp", run.stdout)
        self.assertNotIn("legacy.f90", run.stdout)

    def test_unusable_commands_still_supply_source_paths_for_suggestions(self):
        commands = self.database_only_project()
        self.project.write("balpu_scanner.cpp", '#include "balpu_scanner.h"\n')
        self.project.write("balpu_scanner.h", "#pragma once\n")
        commands = [
            commands[0],
            self.project.command("balpu_parser.cpp", text=True, arguments=None),
            {"directory": "..", "file": "balpu_scanner.cpp", "command": "c++ '"},
        ]
        run = self.suggest(commands)
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(
            draft["components"]["balpu_parser"]["headers"],
            ["include/balpu/balpu_parser.h"],
        )
        scanner = next(
            table
            for table in draft["components"].values()
            if table.get("sources") == ["balpu_scanner.cpp"]
        )
        self.assertEqual(scanner["headers"], ["balpu_scanner.h"])
        report = self.project.check(commands, 2)
        self.assertEqual(
            report["compilation"]["entries"],
            {
                "total": 3,
                "analyzed": 1,
                "failed": 0,
                "invalid": 2,
                "excluded": 0,
                "reused": 0,
            },
        )
        self.assertEqual(
            [
                (item["entry"], item["file"])
                for item in report["diagnostics"]
                if item["code"] == "invalid_compile_entry"
            ],
            [
                (1, self.project.path("balpu_parser.cpp")),
                (2, self.project.path("balpu_scanner.cpp")),
            ],
        )

    def test_command_and_options_are_discoverable_from_help(self):
        run = subprocess.run(
            [sys.executable, "-m", "cpp_arch_check.cli", "--help"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0)
        self.assertIn("suggest-ownership", run.stdout)
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "cpp_arch_check.cli",
                "suggest-ownership",
                "--help",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("--cmake-api DIR", run.stdout)
        self.assertIn("--output FILE", run.stdout)
        self.assertIn("--jobs N", run.stdout)
        self.assertIn("--cache DIR", run.stdout)

    def review(self, run):
        """Return the review lines of a draft keyed by path."""
        lines = [
            line
            for line in run.stdout.splitlines()
            if re.match(r"^#   .*: [a-z_]+ - ", line)
        ]
        return {line[len("#   ") :].split(": ")[0]: line for line in lines}

    def test_ambiguous_pairing_is_listed_instead_of_proposed(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        self.project.write("app/main.cpp", "")
        # Two same-stem headers compete for foo.cpp.
        self.project.write("foo.cpp", '#include "foo.h"\n#include "foo.hpp"\n')
        self.project.write("foo.h", "#pragma once\n")
        self.project.write("extra/foo.hpp", "#pragma once\n")
        # bar.cpp never includes the bar.h on its include path.
        self.project.write("bar.cpp", '#include "other.h"\n')
        self.project.write("include/bar.h", "#pragma once\n")
        self.project.write("include/other.h", "#pragma once\n")
        # A source without any same-stem header.
        self.project.write("orphan.cpp", "int token;\n")
        # Two sources named util.cpp in different directories.
        self.project.write("a/util.cpp", '#include "util.h"\n')
        self.project.write("a/util.h", "#pragma once\n")
        self.project.write("b/util.cpp", '#include "util.h"\n')
        self.project.write("b/util.h", "#pragma once\n")
        run = self.suggest(
            [
                self.project.command("app/main.cpp"),
                self.project.command("foo.cpp", "-Iextra"),
                self.project.command("bar.cpp"),
                self.project.command("orphan.cpp"),
                self.project.command("a/util.cpp"),
                self.project.command("b/util.cpp"),
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        # Same-stem headers that cannot be told apart leave their source in
        # the problem list; every project header still gets a component.
        self.assertEqual(
            {name: table.get("sources") for name, table in draft["components"].items()},
            {
                "main": ["app/main.cpp"],
                "a_util": ["a/util.cpp"],
                "b_util": ["b/util.cpp"],
                "extra_foo": None,
                "other": None,
                "root_foo": None,
            },
        )
        self.assertEqual(
            {
                name: table["headers"]
                for name, table in draft["components"].items()
                if table.get("headers")
            },
            {
                "a_util": ["a/util.h"],
                "b_util": ["b/util.h"],
                "extra_foo": ["extra/foo.hpp"],
                "other": ["include/other.h"],
                "root_foo": ["foo.h"],
            },
        )
        self.assertIn(
            "# Needs review: 3 problems remain; these files are not proposed.\n",
            run.stdout,
        )
        self.assertEqual(
            self.review(run),
            {
                "foo.cpp": (
                    "#   foo.cpp: multiple_headers - extra/foo.hpp, foo.h;"
                    " compile entries 1"
                ),
                "bar.cpp": (
                    "#   bar.cpp: unpaired_source - includes no header with this stem;"
                    " same-stem headers on the include path: include/bar.h;"
                    " compile entries 2"
                ),
                "orphan.cpp": (
                    "#   orphan.cpp: unpaired_source - includes no header with this"
                    " stem; compile entries 3"
                ),
            },
        )

    def test_declared_ownership_and_generated_sources_are_left_alone(self):
        self.project.config(
            """
exclude_dirs = ["vendor"]
[checks.dependency_graph]
[components.main]
sources = ["app/main.cpp"]
[components.legacy]
headers = ["legacy_core.h"]
sources = ["legacy_core.cpp"]
[components.third]
sources = ["third_impl.cpp"]
"""
        )
        self.project.write("app/main.cpp", '#include "main.h"\n')
        self.project.write("include/main.h", "#pragma once\n")
        self.project.write("legacy_core.cpp", '#include "legacy_core.h"\n')
        self.project.write("legacy_core.h", "#pragma once\n")
        self.project.write("third.cpp", '#include "third.h"\n')
        self.project.write("third.h", "#pragma once\n")
        self.project.write("build/generated/gen.cpp", '#include "gen.h"\n')
        self.project.write("build/generated/gen.h", "#pragma once\n")
        self.project.write("vendor/x.cpp", '#include "x.h"\n')
        self.project.write("vendor/x.h", "#pragma once\n")
        run = self.suggest(
            [
                self.project.command("app/main.cpp"),
                self.project.command("legacy_core.cpp"),
                self.project.command("third.cpp"),
                self.project.command("build/generated/gen.cpp"),
                self.project.command("vendor/x.cpp"),
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        # Nothing is added to the declared ownership.
        self.assertEqual(
            draft["components"],
            {
                "main": {"sources": ["app/main.cpp"]},
                "legacy": {
                    "headers": ["legacy_core.h"],
                    "sources": ["legacy_core.cpp"],
                },
                "third": {"sources": ["third_impl.cpp"]},
            },
        )
        self.assertEqual(
            self.review(run),
            {
                "include/main.h": (
                    "#   include/main.h: existing_component - pairs with app/main.cpp,"
                    " which is declared in component main; compile entries 0"
                ),
                "third.cpp": (
                    "#   third.cpp: existing_component - component third is already"
                    " declared; compile entries 2"
                ),
                "third.h": (
                    "#   third.h: existing_component - component third is already"
                    " declared; compile entries 2"
                ),
            },
        )
        # Generated files are counted, not listed, and the build directory is
        # not parsed at all.
        self.assertIn(
            "# Ownership scope: 1 generated files, 0 test files,"
            " 0 system headers excluded.\n",
            run.stdout,
        )

    def cmake_reply(self, source, configurations, targets):
        """Write a codemodel v2 reply whose files sit in a subdirectory.

        ``jsonFile`` references are relative to the file that names them, as
        the CMake File API specifies. A source entry may list the
        configurations it belongs to.
        """
        reply = "build/.cmake/api/v1/reply/"
        self.project.write(
            reply + "index-2026-01-01T00-00-00-0.json",
            json.dumps(
                {
                    "cmake": {"version": {"major": 3, "minor": 14, "patch": 0}},
                    "objects": [
                        {
                            "kind": "codemodel",
                            "version": {"major": 2, "minor": 8},
                            "jsonFile": "sub/codemodel-v2-abc.json",
                        }
                    ],
                }
            ),
        )
        codemodel = {
            "kind": "codemodel",
            "version": {"major": 2, "minor": 8},
            "paths": {"source": source, "build": str(self.root / "build")},
            "configurations": [],
        }
        for configuration in configurations:
            codemodel["configurations"].append(
                {
                    "name": configuration,
                    "directories": [
                        {
                            "source": ".",
                            "build": ".",
                            "projectIndex": 0,
                            "targetIndexes": list(range(len(targets))),
                        }
                    ],
                    "projects": [
                        {
                            "name": "Demo",
                            "directoryIndexes": [0],
                            "targetIndexes": list(range(len(targets))),
                        }
                    ],
                    "targets": [
                        {
                            "name": target["name"],
                            "id": identifier,
                            "directoryIndex": 0,
                            "projectIndex": 0,
                            "jsonFile": f"target-{identifier}-{configuration}.json",
                        }
                        for identifier, target in targets.items()
                    ],
                }
            )
            for identifier, target in targets.items():
                selected = [
                    item
                    for item in target["sources"]
                    if configuration in item.get("configurations", configurations)
                ]
                compiled = [
                    index for index, item in enumerate(selected) if item.get("compiled")
                ]
                sources = [
                    {key: value for key, value in item.items() if key != "compiled"}
                    for item in selected
                ]
                for index in compiled:
                    sources[index]["compileGroupIndex"] = 0
                self.project.write(
                    f"{reply}sub/target-{identifier}-{configuration}.json",
                    json.dumps(
                        {
                            "name": target["name"],
                            "id": identifier,
                            "type": target["type"],
                            "paths": {"source": target["directory"], "build": "."},
                            "sources": sources,
                            "compileGroups": [{"sourceIndexes": compiled}]
                            if compiled
                            else [],
                        }
                    ),
                )
        self.project.write(reply + "sub/codemodel-v2-abc.json", json.dumps(codemodel))

    def cmake_project(self):
        """A project whose reply adds packages, generated files and targets."""
        root = str(self.root)
        self.project.config(
            """
[checks.dependency_graph]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        for name, contents in {
            "app/main.cpp": '#include "balpu_parser.h"\n#include "balpu.h"\n',
            "proj/src/balpu/balpu_scanner.cpp": '#include "balpu_scanner.h"\n',
            "proj/include/balpu/balpu_scanner.h": "#pragma once\n",
            "proj/src/balpu/balpu_parser.cpp": '#include "balpu_parser.h"\n',
            "proj/include/balpu/balpu_parser.h": (
                '#pragma once\n#include "balpu_scanner.h"\n'
            ),
            "proj/include/balpu/balpu.h": "#pragma once\n",
            "proj/src/shared.cpp": '#include "shared.h"\n',
            "proj/include/shared.h": "#pragma once\n",
            "build/generated/gen.cpp": '#include "gen.h"\n',
            "build/generated/gen.h": "#pragma once\n",
            "ext/abs.cpp": '#include "abs.h"\n',
            "ext/abs.h": "#pragma once\n",
            "proj/src/genhdr/genhdr.cpp": '#include "genhdr.h"\n',
            "proj/include/genhdr.h": "#pragma once\n",
        }.items():
            self.project.write(name, contents)
        self.cmake_reply(
            source=f"{root}/proj",
            configurations=["Debug", "Release"],
            targets={
                "balpu^1": {
                    "name": "balpu",
                    "type": "STATIC_LIBRARY",
                    "directory": "src/balpu",
                    "sources": [
                        {"path": "src/balpu/balpu_scanner.cpp", "compiled": True},
                        {"path": "src/balpu/balpu_parser.cpp", "compiled": True},
                        {"path": "include/balpu/balpu_scanner.h"},
                        {"path": "include/balpu/balpu_parser.h"},
                        {"path": "include/balpu/balpu.h"},
                        {
                            "path": "src/shared.cpp",
                            "compiled": True,
                            "configurations": ["Debug"],
                        },
                        {
                            "path": f"{root}/build/generated/gen.cpp",
                            "compiled": True,
                            "isGenerated": True,
                        },
                        {"path": f"{root}/build/generated/gen.h", "isGenerated": True},
                    ],
                },
                "tools^1": {
                    "name": "tools",
                    "type": "EXECUTABLE",
                    "directory": "src/tools",
                    "sources": [
                        {
                            "path": "src/shared.cpp",
                            "compiled": True,
                            "configurations": ["Release"],
                        },
                        {"path": "../app/main.cpp", "compiled": True},
                    ],
                },
                "extlib^1": {
                    "name": "extlib",
                    "type": "STATIC_LIBRARY",
                    "directory": ".",
                    "sources": [
                        {"path": f"{root}/ext/abs.cpp", "compiled": True},
                        {"path": f"{root}/ext/abs.h"},
                    ],
                },
                "genlib^1": {
                    "name": "genlib",
                    "type": "STATIC_LIBRARY",
                    "directory": "src/genhdr",
                    "sources": [
                        {"path": "src/genhdr/genhdr.cpp", "compiled": True},
                        {"path": "include/genhdr.h", "isGenerated": True},
                    ],
                },
                # A custom target names inputs; it owns nothing.
                "all^1": {
                    "name": "all",
                    "type": "UTILITY",
                    "directory": ".",
                    "sources": [{"path": "src/balpu/balpu_scanner.cpp"}],
                },
            },
        )
        return [
            self.project.command("app/main.cpp", "-Iproj/include/balpu"),
            self.project.command(
                "proj/src/balpu/balpu_scanner.cpp", "-Iproj/include/balpu"
            ),
            self.project.command(
                "proj/src/balpu/balpu_parser.cpp", "-Iproj/include/balpu"
            ),
            self.project.command("proj/src/shared.cpp", "-Iproj/include"),
            self.project.command("build/generated/gen.cpp"),
            self.project.command("ext/abs.cpp"),
            self.project.command("proj/src/genhdr/genhdr.cpp", "-Iproj/include"),
        ]

    def test_cmake_reply_adds_packages_and_target_provenance(self):
        commands = self.cmake_project()
        run = self.suggest(commands)
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        root = str(self.root)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(
            draft["components"],
            {
                "main": {"sources": ["app/main.cpp"]},
                "abs": {
                    "headers": ["ext/abs.h"],
                    "sources": ["ext/abs.cpp"],
                    "package": "extlib",
                },
                "balpu": {
                    "headers": ["proj/include/balpu/balpu.h"],
                    "package": "balpu",
                },
                "balpu_parser": {
                    "headers": ["proj/include/balpu/balpu_parser.h"],
                    "sources": ["proj/src/balpu/balpu_parser.cpp"],
                    "package": "balpu",
                },
                "balpu_scanner": {
                    "headers": ["proj/include/balpu/balpu_scanner.h"],
                    "sources": ["proj/src/balpu/balpu_scanner.cpp"],
                    "package": "balpu",
                },
                "shared": {
                    "headers": ["proj/include/shared.h"],
                    "sources": ["proj/src/shared.cpp"],
                },
            },
        )
        self.assertEqual(draft["packages"], {"extlib": {}, "balpu": {}})
        # Allowed dependencies are declared by maintainers, never drafted.
        for table in [*draft["components"].values(), *draft["packages"].values()]:
            self.assertNotIn("allow", table)
        self.assertEqual(
            set(draft),
            {
                "version",
                "compile_commands",
                "output",
                "checks",
                "components",
                "packages",
            },
        )
        self.assertIn(
            "# CMake File API reply build/.cmake/api/v1/reply/"
            "index-2026-01-01T00-00-00-0.json: codemodel 2.8, configurations"
            " Debug, Release, 4 targets.\n",
            run.stdout,
        )
        self.assertIn(
            "# [balpu_scanner] proposed\n"
            "#   sources: 1 by same-root include\n"
            "#   compile entries 1; target balpu (Debug, Release)\n"
            "#   package balpu <- CMake target balpu (STATIC_LIBRARY) defined in"
            " proj/src/balpu; configurations Debug, Release\n"
            "[components.balpu_scanner]\n",
            run.stdout,
        )
        self.assertIn(
            "# [extlib] proposed\n"
            "#   CMake target extlib (STATIC_LIBRARY) defined in proj;"
            " configurations Debug, Release\n"
            "[packages.extlib]\n",
            run.stdout,
        )
        self.assertEqual(
            self.review(run),
            {
                # A handwritten source whose only same-stem header is
                # generated stays in the problem list.
                "proj/src/genhdr/genhdr.cpp": (
                    "#   proj/src/genhdr/genhdr.cpp: unpaired_source - includes no"
                    " header with this stem; same-stem headers on the include path:"
                    " proj/include/genhdr.h; compile entries 6; target genlib"
                    " (Debug, Release)"
                ),
            },
        )
        self.assertIn(
            "# Ownership scope: 3 generated files, 0 test files,"
            " 0 system headers excluded.\n",
            run.stdout,
        )
        # The reply beside the database is found on its own; an explicit
        # build directory, API directory or reply directory gives the same draft.
        # Without a cache the summary reports real parses in every run.
        for directory in ("build", "build/.cmake/api", "build/.cmake/api/v1/reply"):
            with self.subTest(directory=directory):
                explicit = self.suggest(
                    commands, "--no-cache", "--cmake-api", self.root / directory
                )
                self.assertEqual((explicit.returncode, explicit.stderr), (0, ""))
                self.assertEqual(explicit.stdout, run.stdout)
        # Reading the reply creates no query and writes nothing.
        self.assertFalse((self.root / "build/.cmake/api/v1/query").exists())
        self.assertFalse((self.root / "build/report.json").exists())
        self.assertEqual(
            sorted(
                path.relative_to(self.root / "build").as_posix()
                for path in (self.root / "build").rglob("*")
                if path.is_file()
            ),
            [
                ".cmake/api/v1/reply/index-2026-01-01T00-00-00-0.json",
                ".cmake/api/v1/reply/sub/codemodel-v2-abc.json",
                ".cmake/api/v1/reply/sub/target-all^1-Debug.json",
                ".cmake/api/v1/reply/sub/target-all^1-Release.json",
                ".cmake/api/v1/reply/sub/target-balpu^1-Debug.json",
                ".cmake/api/v1/reply/sub/target-balpu^1-Release.json",
                ".cmake/api/v1/reply/sub/target-extlib^1-Debug.json",
                ".cmake/api/v1/reply/sub/target-extlib^1-Release.json",
                ".cmake/api/v1/reply/sub/target-genlib^1-Debug.json",
                ".cmake/api/v1/reply/sub/target-genlib^1-Release.json",
                ".cmake/api/v1/reply/sub/target-tools^1-Debug.json",
                ".cmake/api/v1/reply/sub/target-tools^1-Release.json",
                "compile_commands.json",
                "generated/gen.cpp",
                "generated/gen.h",
            ],
        )

    def test_unusable_cmake_replies_are_reported_without_stopping_the_draft(self):
        commands = self.cmake_project()
        reply = self.root / "build/.cmake/api/v1/reply"
        # A directory the user named must hold a readable reply.
        run = self.suggest(commands, "--cmake-api", self.root)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertIn("no CMake File API reply (index-*.json) under", run.stderr)
        self.assertFalse((self.root / "build/report.json").exists())
        # A reply found on its own is only extra evidence: without it the
        # draft still comes from the database alone.
        (reply / "index-2026-01-01T00-00-00-0.json").unlink()
        run = self.suggest(commands)
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertIn(
            "# CMake File API: no reply beside the compilation database;"
            " only the database was read.\n",
            run.stdout,
        )
        self.assertNotIn("[packages.", run.stdout)
        # An index without a codemodel object explains itself.
        self.project.write(
            reply / "index-2026-01-02T00-00-00-0.json", json.dumps({"objects": []})
        )
        run = self.suggest(commands)
        self.assertEqual(run.returncode, 0)
        self.assertIn(
            "# CMake File API: the reply beside the compilation database could not"
            " be read (",
            run.stdout,
        )
        self.assertIn(
            "index-2026-01-02T00-00-00-0.json lists no codemodel version 2 object);"
            " only the database was read.\n",
            run.stdout,
        )
        run = self.suggest(commands, "--cmake-api", self.root / "build")
        self.assertEqual(run.returncode, 2)
        self.assertIn("lists no codemodel version 2 object", run.stderr)
        # The largest index name is the current reply; a target whose id
        # differs from the codemodel reference is refused by name.
        self.project.write(
            reply / "index-2026-01-03T00-00-00-0.json",
            json.dumps(
                {
                    "objects": [
                        {
                            "kind": "codemodel",
                            "version": {"major": 2, "minor": 8},
                            "jsonFile": "sub/codemodel-v2-abc.json",
                        }
                    ]
                }
            ),
        )
        run = self.suggest(commands)
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertIn(
            "# CMake File API reply build/.cmake/api/v1/reply/"
            "index-2026-01-03T00-00-00-0.json: codemodel 2.8, configurations"
            " Debug, Release, 4 targets.\n",
            run.stdout,
        )
        self.assertIn("[packages.balpu]\n", run.stdout)
        target = reply / "sub/target-tools^1-Debug.json"
        contents = json.loads(target.read_text())
        contents["id"] = "other^1"
        target.write_text(json.dumps(contents))
        run = self.suggest(commands)
        self.assertEqual(run.returncode, 0)
        self.assertIn("does not match the codemodel reference 'tools^1')", run.stdout)
        self.assertNotIn("[packages.", run.stdout)
        run = self.suggest(commands, "--cmake-api", self.root / "build")
        self.assertEqual(run.returncode, 2)
        self.assertIn("does not match the codemodel reference 'tools^1'", run.stderr)

    def test_written_draft_drives_the_real_check(self):
        commands = self.cmake_project()
        run = self.suggest(commands, "--output", "cpp-arch-check.draft.toml")
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
        draft = self.root / "cpp-arch-check.draft.toml"
        original = (self.root / "cpp-arch-check.toml").read_text()
        self.assertTrue(draft.read_text().startswith(original))
        self.assertFalse((self.root / "build/report.json").exists())
        # Reserved names are refused before anything is written, the report
        # path included, although nothing exists there yet.
        for name in (
            "cpp-arch-check.toml",
            "build/compile_commands.json",
            "build/report.json",
        ):
            with self.subTest(name=name):
                path = self.root / name
                before = path.read_bytes() if path.exists() else None
                run = self.suggest(commands, "--output", name)
                self.assertEqual((run.returncode, run.stdout), (2, ""))
                self.assertIn(
                    "the draft would replace the configuration, the compilation"
                    " database or the report",
                    run.stderr,
                )
                after = path.read_bytes() if path.exists() else None
                self.assertEqual(after, before)
        # After review the maintainer adopts the draft and runs the check.
        (self.root / "cpp-arch-check.toml").write_text(draft.read_text())
        report = self.project.check(commands, 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            report["checks"]["dependency_graph"]["components"],
            ["abs", "balpu", "balpu_parser", "balpu_scanner", "main", "shared"],
        )
        self.assertTrue(report["checks"]["dependency_graph"]["complete"])
        self.assertEqual(
            report["dependencies"]["observed"]["component"]["levels"]["values"],
            {
                "abs": 1,
                "balpu": 1,
                "balpu_scanner": 1,
                "balpu_parser": 2,
                "main": 3,
                "shared": 1,
            },
        )
        self.assertEqual(
            sorted(report["dependencies"]["observed"]["release_unit"]["nodes"]),
            ["balpu", "extlib"],
        )

    def test_package_suggestions_name_what_they_cannot_decide(self):
        root = str(self.root)
        self.project.config(
            """
[checks.dependency_graph]
[packages.balpu]
[package_groups.grp]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        for name, contents in {
            "app/main.cpp": "",
            "split.cpp": '#include "split.h"\n',
            "include/split.h": "#pragma once\n",
            "grp.cpp": '#include "grp.h"\n',
            "grp.h": "#pragma once\n",
            "join.cpp": '#include "join.h"\n',
            "include/join.h": "#pragma once\n",
            "include/dual.h": "#pragma once\n",
            "include/hdr.h": "#pragma once\n",
        }.items():
            self.project.write(name, contents)
        self.cmake_reply(
            source=root,
            configurations=["Debug"],
            targets={
                "split_src^1": {
                    "name": "split_src",
                    "type": "STATIC_LIBRARY",
                    "directory": ".",
                    "sources": [{"path": "split.cpp", "compiled": True}],
                },
                "split_headers^1": {
                    "name": "split_headers",
                    "type": "INTERFACE_LIBRARY",
                    "directory": ".",
                    "sources": [{"path": "include/split.h"}],
                },
                "a^1": {
                    "name": "a",
                    "type": "STATIC_LIBRARY",
                    "directory": ".",
                    "sources": [
                        {"path": "include/dual.h"},
                        {"path": "include/hdr.h"},
                    ],
                },
                "b^1": {
                    "name": "b",
                    "type": "STATIC_LIBRARY",
                    "directory": ".",
                    "sources": [{"path": "include/dual.h"}],
                },
                "grp^1": {
                    "name": "grp",
                    "type": "STATIC_LIBRARY",
                    "directory": ".",
                    "sources": [
                        {"path": "grp.cpp", "compiled": True},
                        {"path": "grp.h"},
                    ],
                },
                "balpu^1": {
                    "name": "balpu",
                    "type": "STATIC_LIBRARY",
                    "directory": ".",
                    "sources": [
                        {"path": "join.cpp", "compiled": True},
                        {"path": "include/join.h"},
                    ],
                },
            },
        )
        run = self.suggest(
            [
                self.project.command("app/main.cpp"),
                self.project.command("split.cpp", "-Iinclude"),
                self.project.command("grp.cpp"),
                self.project.command("join.cpp", "-Iinclude"),
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        # A component keeps no package when its files sit in different
        # targets or when the target names a package group; it joins an
        # existing package without redefining it.
        self.assertEqual(
            {name: table.get("package") for name, table in draft["components"].items()},
            {
                "main": None,
                "split": None,
                "grp": None,
                "join": "balpu",
                "dual": None,
                "hdr": "a",
            },
        )
        self.assertEqual(list(draft["packages"]), ["balpu", "a"])
        self.assertIn(
            "#   package not proposed <- the component's files belong to different"
            " CMake targets: split_headers, split_src\n",
            run.stdout,
        )
        self.assertIn(
            "#   package not proposed <- CMake target grp is an existing package"
            " group\n",
            run.stdout,
        )
        self.assertIn(
            "#   package not proposed <- the component's files belong to different"
            " CMake targets: a, b\n",
            run.stdout,
        )
        self.assertIn(
            "#   package balpu <- CMake target balpu (STATIC_LIBRARY) defined in"
            " .; configurations Debug (an existing package)\n",
            run.stdout,
        )
        self.assertIn(
            "#   package a <- CMake target a (STATIC_LIBRARY) defined in .;"
            " configurations Debug\n",
            run.stdout,
        )
        # The existing package table is the one copied from the configuration.
        self.assertEqual(run.stdout.count("[packages.balpu]"), 1)
        self.assertEqual(self.review(run), {})

    def test_paths_outside_the_configuration_directory_stay_absolute(self):
        self.project.write(
            "cfg/cpp-arch-check.toml",
            'version = 1\ncompile_commands = "../build/compile_commands.json"\n'
            'output = "../build/report.json"\n[checks.dependency_graph]\n'
            '[components.main]\nsources = ["src/main.cpp"]\n',
        )
        # The configuration lives in cfg/; outside.cpp sits beside it.
        for name in ("src/main.cpp", "src/inside.cpp", "src/inside.h"):
            self.project.write(
                "cfg/" + name,
                '#include "inside.h"\n' if name.endswith(".cpp") else "#pragma once\n",
            )
        self.project.write("outside.h", "#pragma once\n")
        self.project.write("outside.cpp", '#include "outside.h"\n#include "inside.h"\n')
        commands = [
            self.project.command("cfg/src/main.cpp"),
            self.project.command("cfg/src/inside.cpp"),
            self.project.command("outside.cpp", "-Icfg/src"),
        ]
        self.project.write("build/compile_commands.json", json.dumps(commands))
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "cpp_arch_check.cli",
                "--config",
                str(self.root / "cfg/cpp-arch-check.toml"),
                "suggest-ownership",
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(
            {name: table["sources"] for name, table in draft["components"].items()},
            {
                "main": ["src/main.cpp"],
                "inside": ["src/inside.cpp"],
                "outside": [str(self.root / "outside.cpp")],
            },
        )
        self.assertEqual(
            draft["components"]["outside"]["headers"],
            [str(self.root / "outside.h")],
        )
        self.assertEqual(draft["components"]["inside"]["headers"], ["src/inside.h"])

    def test_component_names_that_need_quotes_round_trip(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.main]
sources = ["main.cpp"]
"""
        )
        self.project.write("main.cpp", "")
        self.project.write("balpu.test.cpp", '#include "balpu.test.h"\n')
        self.project.write("balpu.test.h", "#pragma once\n")
        self.project.write("true.cpp", '#include "true.h"\n')
        self.project.write("true.h", "#pragma once\n")
        run = self.suggest(
            [
                self.project.command("main.cpp"),
                self.project.command("balpu.test.cpp"),
                self.project.command("true.cpp"),
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertIn('[components."balpu.test"]\n', run.stdout)
        self.assertIn("[components.true]\n", run.stdout)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(sorted(draft["components"]), ["balpu.test", "main", "true"])
        self.assertEqual(
            draft["components"]["balpu.test"],
            {"headers": ["balpu.test.h"], "sources": ["balpu.test.cpp"]},
        )

    def test_a_layout_that_cannot_take_tables_is_reported_instead_of_rendered(self):
        self.project.write(
            "cpp-arch-check.toml",
            'version = 1\ncompile_commands = "build/compile_commands.json"\n'
            'output = "build/report.json"\n'
            'components = { main = { sources = ["main.cpp"] } }\n'
            "[checks.dependency_graph]\n",
        )
        self.project.write("main.cpp", "")
        self.project.write("balpu.cpp", '#include "balpu.h"\n')
        self.project.write("balpu.h", "#pragma once\n")
        run = self.suggest(
            [self.project.command("main.cpp"), self.project.command("balpu.cpp")]
        )
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertIn(
            "the configuration layout cannot be extended with the proposed tables:",
            run.stderr,
        )
        self.assertFalse((self.root / "build/report.json").exists())

    def test_output_never_replaces_an_existing_file(self):
        commands = self.cmake_project()
        config = self.root / "cpp-arch-check.toml"
        # A managed source, CMake metadata, a directory, a symlink to the
        # configuration and a symlink whose target does not exist yet.
        (self.root / "draft-link").symlink_to(config)
        (self.root / "dangling").symlink_to(self.root / "absent.toml")
        (self.root / "draft-directory").mkdir()
        occupied = [
            self.root / "proj/src/balpu/balpu_scanner.cpp",
            self.root / "build/.cmake/api/v1/reply/index-2026-01-01T00-00-00-0.json",
            self.root / "build/.cmake/api/v1/reply/sub/codemodel-v2-abc.json",
            self.root / "draft-directory",
            self.root / "dangling",
        ]
        snapshot = {
            path: (
                os.readlink(path)
                if path.is_symlink()
                else path.read_bytes()
                if path.is_file()
                else None
            )
            for path in [config, self.root / "draft-link", *occupied]
        }
        for path in occupied:
            with self.subTest(path=path.name):
                run = self.suggest(commands, "--output", path)
                self.assertEqual((run.returncode, run.stdout), (2, ""))
                self.assertIn(
                    "the draft is never written over an existing file", run.stderr
                )
                self.assertFalse((self.root / "absent.toml").exists())
                self.assertFalse((self.root / "build/report.json").exists())
        # A symlink is followed for the reserved names: it names the config.
        run = self.suggest(commands, "--output", self.root / "draft-link")
        self.assertEqual((run.returncode, run.stdout), (2, ""))
        self.assertIn("the draft would replace the configuration", run.stderr)
        for path, before in snapshot.items():
            after = (
                os.readlink(path)
                if path.is_symlink()
                else path.read_bytes()
                if path.is_file()
                else None
            )
            self.assertEqual(after, before, path)
        self.assertTrue((self.root / "draft-directory").is_dir())
        # A path that nothing occupies receives the draft and nothing else.
        run = self.suggest(commands, "--output", "reviewed.toml")
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
        self.assertTrue(
            (self.root / "reviewed.toml").read_text().startswith(config.read_text())
        )
        self.assertFalse((self.root / "build/report.json").exists())
        # A symlinked directory is seen through when it names the config.
        (self.root / "alias").symlink_to(self.root, target_is_directory=True)
        run = self.suggest(
            commands, "--output", self.root / "alias/cpp-arch-check.toml"
        )
        self.assertEqual((run.returncode, run.stdout), (2, ""))
        self.assertIn("the draft would replace the configuration", run.stderr)

    def test_minimal_configuration_onboards_through_the_draft(self):
        self.project.write(
            "cpp-arch-check.toml",
            'version = 1\ncompile_commands = "build/compile_commands.json"\n'
            'output = "build/report.json"\nexclude_dirs = ["vendor"]\n',
        )
        for name, contents in {
            "app/main.cpp": (
                '#include "balpu/balpu_parser.h"\n#include "balpu/balpu_scanner.h"\n'
            ),
            "balpu_parser.cpp": '#include "balpu/balpu_parser.h"\n',
            "include/balpu/balpu_parser.h": (
                '#pragma once\n#include "balpu_scanner.h"\n'
            ),
            "balpu_scanner.cpp": '#include "balpu/balpu_scanner.h"\n',
            "include/balpu/balpu_scanner.h": "#pragma once\n",
            "vendor/vendored.cpp": '#include "vendored.h"\n',
            "vendor/vendored.h": "#pragma once\n",
        }.items():
            self.project.write(name, contents)
        commands = [
            self.project.command("app/main.cpp"),
            self.project.command("balpu_parser.cpp"),
            self.project.command("balpu_scanner.cpp"),
            self.project.command("vendor/vendored.cpp"),
        ]
        # The checks stay strict: this configuration cannot run as it is.
        report = self.project.check(commands, 2)
        self.assertEqual(report["status"], "error")
        self.assertEqual(
            [item["message"] for item in report["diagnostics"]],
            ["components must be a TOML table"],
        )
        run = self.suggest(commands)
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertTrue(
            run.stdout.startswith((self.root / "cpp-arch-check.toml").read_text())
        )
        draft = tomllib.loads(run.stdout)
        self.assertEqual(
            {name: sorted(table) for name, table in draft["components"].items()},
            {
                "balpu_parser": ["headers", "sources"],
                "balpu_scanner": ["headers", "sources"],
            },
        )
        self.assertNotIn("vendored", run.stdout)
        self.assertIn(
            "# No check is enabled yet: before a check run, enable at least one"
            " check, for example with a [checks.dependency_graph] table; the check"
            " itself requires at least one component and one enabled check.\n",
            run.stdout,
        )
        # Populated with one check, the reviewed draft runs as it is.
        (self.root / "cpp-arch-check.toml").write_text(
            run.stdout + "\n[checks.dependency_graph]\n"
        )
        report = self.project.check(commands, 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(
            report["checks"]["dependency_graph"]["components"],
            ["balpu_parser", "balpu_scanner"],
        )

    def test_drafting_accepts_undeclared_checks_but_keeps_invalid_references(self):
        commands = self.database_only_project()
        base = (
            'version = 1\ncompile_commands = "build/compile_commands.json"\n'
            'output = "build/report.json"\n'
        )
        # (sections, what the check refuses, what drafting refuses or None)
        cases = [
            # Declared components without any check, or with every check
            # disabled: the check refuses both, drafting needs neither.
            (
                '[components.main]\nsources = ["app/main.cpp"]\n',
                "checks must be a TOML table",
                None,
            ),
            (
                '[components.main]\nsources = ["app/main.cpp"]\n'
                "[checks.own_header_first]\nenabled = false\n",
                "enable at least one check",
                None,
            ),
            # A check without components drafts; an unknown component in a
            # check selection is still a configuration error for both.
            (
                "[checks.dependency_graph]\n",
                "components must be a TOML table",
                None,
            ),
            (
                '[checks.dependency_graph]\ncomponents = ["nope"]\n',
                "components must be a TOML table",
                "checks.dependency_graph.components must select known components",
            ),
        ]
        for sections, strict, drafting in cases:
            with self.subTest(sections=sections):
                self.project.write("cpp-arch-check.toml", base + sections)
                report = self.project.check(commands, 2)
                self.assertEqual(
                    [item["message"] for item in report["diagnostics"]], [strict]
                )
                run = self.suggest(commands)
                if drafting is None:
                    self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
                    self.assertTrue(run.stdout.startswith(base + sections), run.stdout)
                    tomllib.loads(run.stdout)
                else:
                    self.assertEqual(run.returncode, 2)
                    self.assertIn(drafting, run.stderr)

    def test_parse_errors_are_listed_with_their_location(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        self.project.write("app/main.cpp", '#include "missing.h"\n')
        run = self.suggest([self.project.command("app/main.cpp")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertIn("app/main.cpp: clang_diagnostic - line 1, column ", run.stdout)
        self.assertIn("file not found", run.stdout)
        self.assertIn(
            "1 entries parsed, 0 entries reused, 0 entries failed", run.stdout
        )
        self.assertNotIn("analysis_failed", run.stdout)

    def test_an_unusable_command_lists_its_source_and_keeps_text_evidence(self):
        self.project.config("\n")
        self.project.write("near/a.cpp", '#include "a.h"\n')
        self.project.write("near/a.h", "#pragma once\n")
        run = self.suggest([self.project.command("near/a.cpp", driver="nonsense")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(
            draft["components"],
            {"a": {"headers": ["near/a.h"], "sources": ["near/a.cpp"]}},
        )
        self.assertIn(
            "near/a.cpp: analysis_failed - could not parse the translation unit:"
            " ValueError: unsupported compiler driver (expected Clang, GCC or MSVC)",
            run.stdout,
        )

    def test_warnings_are_counted_and_not_listed(self):
        self.project.config("\n")
        self.project.write("w.cpp", "#warning keep going\n")
        run = self.suggest([self.project.command("w.cpp")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertIn("1 warnings", run.stdout)
        self.assertNotIn("clang_diagnostic", run.stdout)

    def test_the_jobs_option_keeps_the_draft_identical(self):
        commands = self.database_only_project()
        serial = self.suggest(commands, "--jobs", "1", "--no-cache")
        parallel = self.suggest(commands, "--jobs", "2", "--no-cache")
        self.assertEqual((serial.returncode, serial.stderr), (0, ""), serial.stderr)
        self.assertEqual(
            (parallel.returncode, parallel.stderr), (0, ""), parallel.stderr
        )
        self.assertEqual(serial.stdout, parallel.stdout)

    def test_the_cache_reuses_facts_only_while_the_files_are_unchanged(self):
        self.project.config("\n")
        self.project.write("a.cpp", '#include "a.h"\n')
        self.project.write("a.h", "#pragma once\n\nint f();\n")
        commands = [self.project.command("a.cpp")]
        cache = self.root / ".draft-cache"
        first = self.suggest(commands, "--cache", cache)
        self.assertEqual((first.returncode, first.stderr), (0, ""), first.stderr)
        self.assertIn("1 entries parsed, 0 entries reused", first.stdout)
        second = self.suggest(commands, "--cache", cache)
        self.assertIn("0 entries parsed, 1 entries reused", second.stdout)
        self.assertEqual(
            tomllib.loads(first.stdout)["components"],
            tomllib.loads(second.stdout)["components"],
        )
        # Editing a header the entry read invalidates that entry only.
        self.project.write("a.h", "#pragma once\n\nint f(int);\n")
        third = self.suggest(commands, "--cache", cache)
        self.assertIn("1 entries parsed, 0 entries reused", third.stdout)

    def test_definition_links_group_functions_split_across_sources(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        self.project.write("app/main.cpp", "")
        self.project.write(
            "editor/alpha.h", "#pragma once\nint alpha_count();\nint alpha_reset();\n"
        )
        # Partition sources that neither include alpha.h nor share its name.
        self.project.write(
            "editor/create.cpp",
            '#include "alpha.h"\nint alpha_count() { return 1; }\n',
        )
        self.project.write(
            "editor/reset.cpp", '#include "alpha.h"\nint alpha_reset() { return 2; }\n'
        )
        # A same-root header wins; its extra definitions are noted.
        self.project.write("editor/extra.h", "#pragma once\nint beta();\n")
        self.project.write(
            "editor/extra.cpp", '#include "extra.h"\nint beta() { return 3; }\n'
        )
        run = self.suggest(
            [
                self.project.command("app/main.cpp"),
                self.project.command("editor/create.cpp", "-Ieditor"),
                self.project.command("editor/reset.cpp", "-Ieditor"),
                self.project.command("editor/extra.cpp", "-Ieditor"),
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(
            {name: table.get("sources") for name, table in draft["components"].items()},
            {
                "main": ["app/main.cpp"],
                "alpha": ["editor/create.cpp", "editor/reset.cpp"],
                "extra": ["editor/extra.cpp"],
            },
        )
        self.assertIn(
            "# [alpha] proposed\n#   sources: 2 by definition link\n", run.stdout
        )
        # The extra header received no same-root source of its own.
        self.assertEqual(draft["components"]["extra"]["headers"], ["editor/extra.h"])

    def test_a_same_root_header_wins_over_extra_definitions(self):
        self.project.config("\n")
        self.project.write("proj/a.h", "#pragma once\nint alpha();\n")
        self.project.write("proj/b.h", "#pragma once\nint beta();\n")
        self.project.write(
            "proj/a.cpp",
            '#include "a.h"\n#include "b.h"\n'
            "int alpha() { return 1; }\nint beta() { return 2; }\n",
        )
        run = self.suggest([self.project.command("proj/a.cpp", "-Iproj")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(draft["components"]["a"]["sources"], ["proj/a.cpp"])
        self.assertIn(
            "#   also defines entities declared in other headers: proj/a.cpp -> proj/b.h\n",
            run.stdout,
        )
        # b.h is still a header-only component; the violation is the check's job.
        self.assertEqual(draft["components"]["b"]["headers"], ["proj/b.h"])

    def test_fragments_follow_their_includers_through_chains(self):
        self.project.config("\n")
        self.project.write(
            "proj/a.h",
            '#pragma once\n#include "a.inl"\n#include "a_part.inl"\nint a_value();\n',
        )
        self.project.write("proj/a.inl", '#include "a_part.inl"\n')
        self.project.write("proj/a_part.inl", "inline int a_helper = 1;\n")
        self.project.write(
            "proj/right.cpp", '#include "a.h"\nint a_value() { return 2; }\n'
        )
        self.project.write(
            "proj/b.h", '#pragma once\n#include "b.inl"\nint b_value();\n'
        )
        self.project.write("proj/b.inl", "inline int b_helper = 2;\n")
        self.project.write(
            "proj/left.cpp", '#include "b.h"\nint b_value() { return 1; }\n'
        )
        # One fragment two different components include cannot be placed.
        self.project.write("proj/shared.inl", "inline int shared_value = 3;\n")
        self.project.write(
            "proj/c.h", '#pragma once\n#include "shared.inl"\nint c_value();\n'
        )
        self.project.write(
            "proj/c.cpp", '#include "c.h"\nint c_value() { return 3; }\n'
        )
        self.project.write(
            "proj/d.h", '#pragma once\n#include "shared.inl"\nint d_value();\n'
        )
        self.project.write(
            "proj/d.cpp", '#include "d.h"\nint d_value() { return 4; }\n'
        )
        run = self.suggest(
            [
                self.project.command("proj/right.cpp", "-Iproj"),
                self.project.command("proj/left.cpp", "-Iproj"),
                self.project.command("proj/c.cpp", "-Iproj"),
                self.project.command("proj/d.cpp", "-Iproj"),
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(
            draft["components"]["a"]["headers"],
            ["proj/a.h", "proj/a.inl", "proj/a_part.inl"],
        )
        self.assertEqual(
            draft["components"]["a"]["header_kinds"],
            {"proj/a.inl": "fragment", "proj/a_part.inl": "fragment"},
        )
        self.assertEqual(
            draft["components"]["b"]["headers"], ["proj/b.h", "proj/b.inl"]
        )
        self.assertIn("#   fragment: proj/a.inl <- included by proj/a.h\n", run.stdout)
        self.assertEqual(
            self.review(run)["proj/shared.inl"],
            "#   proj/shared.inl: shared_fragment - included by files of different"
            " components: proj/c.h, proj/d.h",
        )
        # c.h and d.h keep their sources; only the shared fragment is unplaced.
        self.assertEqual(draft["components"]["c"]["sources"], ["proj/c.cpp"])
        self.assertEqual(draft["components"]["d"]["sources"], ["proj/d.cpp"])

    def test_a_fragment_no_project_file_includes_is_listed(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        self.project.write("app/main.cpp", "")
        self.cmake_reply(
            source=str(self.root),
            configurations=["Debug"],
            targets={
                "lib^1": {
                    "name": "lib",
                    "type": "INTERFACE_LIBRARY",
                    "directory": ".",
                    "sources": [{"path": "proj/orphan.inl"}],
                },
            },
        )
        self.project.write("proj/orphan.inl", "inline int orphan = 1;\n")
        run = self.suggest([self.project.command("app/main.cpp")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertIn(
            "proj/orphan.inl: unpaired_fragment - no project file includes it;"
            " target lib (Debug)\n",
            run.stdout,
        )
        self.assertNotIn("[components.orphan]", run.stdout)

    def test_fragment_suffixes_add_another_extension(self):
        # The configured list appends to the default .inl, it does not replace it.
        self.project.config('fragment_suffixes = [".ipp"]\n')
        self.project.write(
            "proj/g.h", '#pragma once\n#include "g.ipp"\n#include "g.inl"\n'
        )
        self.project.write("proj/g.ipp", "inline int g_value = 4;\n")
        self.project.write("proj/g.inl", "inline int g_other = 5;\n")
        self.project.write("proj/g.cpp", '#include "g.h"\n')
        run = self.suggest([self.project.command("proj/g.cpp", "-Iproj")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(
            draft["components"]["g"]["headers"],
            ["proj/g.h", "proj/g.inl", "proj/g.ipp"],
        )
        self.assertEqual(
            draft["components"]["g"]["header_kinds"],
            {"proj/g.inl": "fragment", "proj/g.ipp": "fragment"},
        )

    def test_test_files_are_matched_from_the_configuration(self):
        self.project.config(
            """
[checks.test_drivers]
enabled = false
suffix = ["_test.cpp", "_test.mm"]
directory = ["proj/test", "proj/checks"]
"""
        )
        self.project.write("app/main.cpp", "")
        self.project.write("proj/foo.cpp", '#include "foo.h"\n')
        self.project.write("proj/foo.h", "#pragma once\n")
        self.project.write("proj/foo_test.cpp", '#include "foo.h"\n')
        self.project.write("proj/checks/fixture.cpp", '#include "fixture.h"\n')
        self.project.write("proj/checks/fixture.h", "#pragma once\n")
        self.project.write("proj/test/helper.cpp", '#include "helper.h"\n')
        self.project.write("proj/test/helper.h", "#pragma once\n")
        run = self.suggest(
            [
                self.project.command("app/main.cpp"),
                self.project.command("proj/foo.cpp", "-Iproj"),
                self.project.command("proj/foo_test.cpp", "-Iproj"),
                self.project.command("proj/checks/fixture.cpp", "-Iproj/checks"),
                self.project.command("proj/test/helper.cpp", "-Iproj/test"),
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(list(draft["components"]), ["foo"])
        # Three sources and the two headers in the test directories are all
        # outside the draft's scope.
        self.assertIn(
            "# Ownership scope: 0 generated files, 5 test files,"
            " 0 system headers excluded.\n",
            run.stdout,
        )
        self.assertIn("# Ownership parsing: 2 entries parsed,", run.stdout)

    def test_system_and_build_headers_are_not_project_files(self):
        self.project.config("\n")
        self.project.write("app/main.cpp", '#include "sys.h"\n#include "vendored.h"\n')
        self.project.write("build/third_party/vendored.h", "#pragma once\n")
        self.project.write("system/sys.h", "#pragma once\n")
        run = self.suggest(
            [
                self.project.command(
                    "app/main.cpp",
                    "-isystem",
                    self.project.path("system"),
                    "-Ibuild/third_party",
                )
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        # Without another project file the draft has no component at all.
        self.assertEqual(draft.get("components", {}), {})
        self.assertIn(
            "# Ownership scope: 0 generated files, 0 test files,"
            " 1 system headers excluded.\n",
            run.stdout,
        )
        self.assertIn(
            "#   app/main.cpp: unpaired_source - includes no header with this stem",
            run.stdout,
        )

    def test_objective_cxx_sources_take_part(self):
        self.project.config("\n")
        self.project.write("app/main.cpp", "")
        self.project.write("proj/metal.mm", '#include "metal.h"\n')
        self.project.write("proj/metal.h", "#pragma once\n")
        run = self.suggest(
            [
                self.project.command("app/main.cpp"),
                self.project.command(
                    "proj/metal.mm", "-Iproj", "-x", "objective-c++", driver="clang++"
                ),
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        # Objective-C++ is a source language, not an "other file": the entry
        # counts as a source even where libclang cannot parse it.
        self.assertIn("0 other files", run.stdout)
        self.assertIn(
            "# [metal] proposed\n"
            "#   sources: 1 by same-root include\n"
            "#   compile entries 1\n"
            "[components.metal]\n"
            'headers = ["proj/metal.h"]\n'
            'sources = ["proj/metal.mm"]\n',
            run.stdout,
        )

    def test_parse_problems_come_before_ownership_problems(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        self.project.write("app/main.cpp", '#include "missing.h"\n')
        self.project.write("orphan.cpp", "int token;\n")
        run = self.suggest(
            [self.project.command("app/main.cpp"), self.project.command("orphan.cpp")]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        lines = run.stdout.splitlines()
        diagnostic = next(
            index for index, line in enumerate(lines) if "clang_diagnostic" in line
        )
        ownership = next(
            index for index, line in enumerate(lines) if "unpaired_source" in line
        )
        self.assertLess(diagnostic, ownership)
        self.assertIn("# Needs review: 2 problems remain", run.stdout)
        self.assertNotIn("how to fix", run.stdout)

    def test_the_header_both_included_and_defined_wins_over_its_twin(self):
        self.project.config("\n")
        # foo.h pulls in extra/foo.hpp, so foo.cpp sees both declarations but
        # includes only its own header directly.
        self.project.write(
            "proj/foo.h", '#pragma once\n#include "../extra/foo.hpp"\nint alpha();\n'
        )
        self.project.write("extra/foo.hpp", "#pragma once\nint beta();\n")
        self.project.write(
            "proj/foo.cpp",
            '#include "foo.h"\nint alpha() { return 1; }\nint beta() { return 2; }\n',
        )
        run = self.suggest([self.project.command("proj/foo.cpp", "-Iproj")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(draft["components"]["proj_foo"]["sources"], ["proj/foo.cpp"])
        self.assertNotIn("multiple_headers", run.stdout)
        self.assertIn(
            "#   also defines entities declared in other headers: proj/foo.cpp ->"
            " extra/foo.hpp\n",
            run.stdout,
        )
        self.assertIn(
            "root name foo is shared by extra/foo.hpp, proj/foo.h",
            run.stdout,
        )

    def test_a_fragment_with_an_unresolved_includer_is_listed_not_proposed(self):
        self.project.config("\n")
        self.project.write(
            "proj/a.h", '#pragma once\n#include "a.inl"\nint a_value();\n'
        )
        self.project.write("proj/a.inl", "inline int a_helper = 1;\n")
        self.project.write("proj/a.cpp", '#include "a.h"\nint a_value() { return 1; }\n')
        self.project.write("proj/orphan.cpp", '#include "a.inl"\n')
        run = self.suggest(
            [
                self.project.command("proj/a.cpp", "-Iproj"),
                self.project.command("proj/orphan.cpp", "-Iproj"),
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(draft["components"]["a"]["headers"], ["proj/a.h"])
        self.assertIn("proj/a.inl: unpaired_fragment", run.stdout)
        self.assertIn("proj/orphan.cpp: unpaired_source", run.stdout)

    def test_identical_compile_commands_are_parsed_once(self):
        self.project.config("\n")
        self.project.write("a.cpp", '#include "a.h"\nint a_value() { return 1; }\n')
        self.project.write("a.h", "#pragma once\nint a_value();\n")
        command = self.project.command("a.cpp")
        run = self.suggest([command, command])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertIn("1 entries parsed, 0 entries reused, 0 entries failed", run.stdout)
        # Both entries still show up as provenance for the one parse.
        self.assertIn("compile entries 0-1", run.stdout)

    def test_upper_case_header_suffix_is_not_a_source(self):
        self.project.config("\n")
        self.project.write("proj/x.HXX", "#pragma once\n")
        run = self.suggest([self.project.command("proj/x.HXX")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertIn("1 other files", run.stdout)
        self.assertEqual(tomllib.loads(run.stdout).get("components", {}), {})

    def test_a_defaulted_template_member_counts_as_a_definition(self):
        self.project.config("\n")
        self.project.write(
            "proj/w.h", "#pragma once\ntemplate <class T> struct W { W(); };\n"
        )
        self.project.write(
            "proj/w_impl.cpp",
            '#include "w.h"\ntemplate <class T> W<T>::W() = default;\n',
        )
        run = self.suggest([self.project.command("proj/w_impl.cpp", "-Iproj")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertEqual(draft["components"]["w"]["sources"], ["proj/w_impl.cpp"])
        self.assertIn("#   sources: 1 by definition link\n", run.stdout)

    def test_a_disabled_include_is_not_evidence(self):
        self.project.config("\n")
        self.project.write("proj/a.cpp", '#if 0\n#include "a.h"\n#endif\nint token;\n')
        self.project.write("proj/a.h", "#pragma once\n")
        run = self.suggest([self.project.command("proj/a.cpp", "-Iproj")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertEqual(tomllib.loads(run.stdout).get("components", {}), {})
        self.assertIn("proj/a.cpp: unpaired_source", run.stdout)

    def test_a_definition_seen_through_another_header_is_labelled_as_one(self):
        self.project.config("\n")
        self.project.write("proj/target.h", "#pragma once\nint alpha();\n")
        self.project.write("proj/wrapper.h", '#pragma once\n#include "target.h"\n')
        self.project.write(
            "proj/impl.cpp", '#include "wrapper.h"\nint alpha() { return 1; }\n'
        )
        run = self.suggest([self.project.command("proj/impl.cpp", "-Iproj")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertIn("# [target] proposed\n#   sources: 1 by definition link\n", run.stdout)
        self.assertNotIn("by same-root include", run.stdout)

    def test_diagnostics_on_test_files_stay_out_of_the_problem_list(self):
        self.project.config(
            """
[checks.test_drivers]
enabled = false
directory = ["proj/test"]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        self.project.write("app/main.cpp", '#include "broken.h"\n')
        self.project.write("proj/test/broken.h", '#pragma once\n#include "missing.h"\n')
        run = self.suggest([self.project.command("app/main.cpp", "-Iproj/test")])
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        self.assertNotIn("clang_diagnostic", run.stdout)
        self.assertIn("nothing was left out", run.stdout)
        self.assertIn("1 test files", run.stdout)

    def test_a_fragment_in_another_target_blocks_the_package(self):
        root = str(self.root)
        self.project.config(
            """
[checks.dependency_graph]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        self.project.write("app/main.cpp", "")
        self.project.write("proj/a.h", '#pragma once\n#include "a.inl"\nint a_value();\n')
        self.project.write("proj/a.inl", "inline int a_helper = 1;\n")
        self.project.write("proj/a.cpp", '#include "a.h"\nint a_value() { return 1; }\n')
        self.cmake_reply(
            source=root,
            configurations=["Debug"],
            targets={
                "pkg^1": {
                    "name": "pkg",
                    "type": "STATIC_LIBRARY",
                    "directory": ".",
                    "sources": [
                        {"path": "proj/a.h"},
                        {"path": "proj/a.cpp", "compiled": True},
                    ],
                },
                "extra^1": {
                    "name": "extra",
                    "type": "INTERFACE_LIBRARY",
                    "directory": ".",
                    "sources": [{"path": "proj/a.inl"}],
                },
            },
        )
        run = self.suggest(
            [
                self.project.command("app/main.cpp"),
                self.project.command("proj/a.cpp", "-Iproj"),
            ]
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stderr)
        draft = tomllib.loads(run.stdout)
        self.assertNotIn("package", draft["components"]["a"])
        self.assertIn(
            "package not proposed <- the component's files belong to different"
            " CMake targets: extra, pkg\n",
            run.stdout,
        )

    def test_a_rerun_reports_only_the_problems_that_remain(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.main]
sources = ["app/main.cpp"]
"""
        )
        self.project.write("app/main.cpp", '#include "missing.h"\n')
        first = self.suggest([self.project.command("app/main.cpp")])
        self.assertEqual((first.returncode, first.stderr), (0, ""), first.stderr)
        self.assertIn("1 problems remain", first.stdout)
        self.assertIn("missing.h", first.stdout)
        self.project.write("app/main.cpp", "int main() { return 0; }\n")
        second = self.suggest([self.project.command("app/main.cpp")])
        self.assertEqual((second.returncode, second.stderr), (0, ""), second.stderr)
        self.assertIn("nothing was left out", second.stdout)
        self.assertNotIn("missing.h", second.stdout)


if __name__ == "__main__":
    unittest.main()
