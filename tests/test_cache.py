"""Analyses are reused from the cache while the files they entered are unchanged."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project

from cpp_arch_check.analysis import cache


ROOT = ".cache/cpp-architecture-checker"
SECTIONS = """
[checks.own_header_first]
[checks.header_isolation]
[checks.external_definition_declared]
[components.core]
headers = ["include/core.hpp", "include/widget.hpp", "include/common.hpp"]
sources = ["core.cpp", "widget.cpp"]
own_headers = { "core.cpp" = "include/core.hpp", "widget.cpp" = "include/widget.hpp" }
"""


def run(config, *arguments, cwd=None, env=None):
    """Run a check; return its exit code, the report without the cache counts, and those."""
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "cpp_arch_check.cli",
            "--config",
            str(config),
            "--jobs",
            "1",
            *map(str, arguments),
        ],
        cwd=cwd or config.parent,
        env=env,
        capture_output=True,
        text=True,
    )
    path = config.parent / "build/report.json"
    report = json.loads(path.read_text()) if path.exists() else {}
    return completed, report, report.get("compilation", {}).pop("cache", None)


class ResultCacheTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)
        self.config = self.project.root / "cpp-arch-check.toml"
        self.project.config(SECTIONS)
        # A file written just before a run counts as changing during it and
        # is kept by no run; every file here is dated a minute back.
        self.stamp = time.time() - 60
        self.write("include/core.hpp", "#pragma once\nint core();\n")
        self.write("include/widget.hpp", "#pragma once\nvoid published();\n")
        self.write(
            "include/common.hpp", "#pragma once\nstruct Common { int value; };\n"
        )
        self.write(
            "core.cpp",
            '#include "core.hpp"\n#include "common.hpp"\n'
            "int core() { Common common{}; return common.value; }\n"
            "int helper() { return 1; }\n",
        )
        self.write(
            "widget.cpp",
            '#include "widget.hpp"\n#include "common.hpp"\n'
            "void published() { Common common{2}; (void)common; }\n",
        )
        self.commands = [
            self.project.command("core.cpp"),
            self.project.command("widget.cpp"),
        ]
        self.database(self.commands)

    def write(self, name, contents):
        """Write a file under a date of its own, a minute back."""
        self.project.write(name, contents)
        os.utime(self.project.root / name, (self.stamp, self.stamp))
        self.stamp += 1

    def database(self, commands):
        self.project.write("build/compile_commands.json", json.dumps(commands))

    def check(self, *arguments):
        """Run the check; the exit code must be 1: `helper` is undeclared."""
        completed, report, counts = run(self.config, *arguments)
        self.assertEqual(
            (completed.returncode, completed.stderr), (1, ""), completed.stderr
        )
        return report, counts

    def test_a_rerun_reuses_every_analysis_and_writes_the_same_report(self):
        first, counts = self.check()
        self.assertEqual(counts["directory"], str(self.project.root / ROOT))
        self.assertEqual(counts["units"], {"reused": 0, "parsed": 2})
        # Each source starts with the include of its own header, which proves
        # that header for the context both lend; only common.hpp, which they
        # include second, is parsed as the only include of a client.
        self.assertEqual(counts["headers"], {"reused": 0, "parsed": 1})
        second, counts = self.check()
        self.assertEqual(counts["units"], {"reused": 2, "parsed": 0})
        self.assertEqual(counts["headers"], {"reused": 1, "parsed": 0})
        self.assertEqual(second, first)

    def test_a_parallel_run_caches_like_the_serial_one(self):
        serial, _ = self.check()
        _, counts = self.check("--jobs", "2")
        self.assertEqual(counts["units"], {"reused": 2, "parsed": 0})
        self.assertEqual(counts["headers"], {"reused": 1, "parsed": 0})
        shutil.rmtree(self.project.root / ROOT)
        parallel, counts = self.check("--jobs", "2")
        self.assertEqual(counts["units"], {"reused": 0, "parsed": 2})
        self.assertEqual(counts["headers"], {"reused": 0, "parsed": 1})
        self.assertEqual(parallel, serial)
        # What the workers kept, a serial run finds.
        _, counts = self.check()
        self.assertEqual(counts["units"], {"reused": 2, "parsed": 0})
        self.assertEqual(counts["headers"], {"reused": 1, "parsed": 0})

    def test_a_changed_file_reparses_only_the_analyses_that_entered_it(self):
        self.check()
        self.write(
            "include/common.hpp",
            "#pragma once\nstruct Common { int value; long more; };\n",
        )
        _, counts = self.check()
        self.assertEqual(counts["units"], {"reused": 0, "parsed": 2})
        # Only common.hpp has a virtual unit, and it entered the header.
        self.assertEqual(counts["headers"], {"reused": 0, "parsed": 1})
        self.write(
            "core.cpp",
            '#include "core.hpp"\n#include "common.hpp"\n'
            "int core() { Common common{}; return common.value + 1; }\n"
            "int helper() { return 1; }\n",
        )
        _, counts = self.check()
        self.assertEqual(counts["units"], {"reused": 1, "parsed": 1})
        self.assertEqual(counts["headers"], {"reused": 1, "parsed": 0})

    def test_changed_compile_arguments_reparse_their_unit_and_its_headers(self):
        self.check()
        self.database(
            [self.commands[0], self.project.command("widget.cpp", "-DEXTRA=1")]
        )
        _, counts = self.check()
        # widget.hpp is proved under the new context by widget.cpp itself.
        self.assertEqual(counts["units"], {"reused": 1, "parsed": 1})
        self.assertEqual(counts["headers"], {"reused": 1, "parsed": 1})

    def test_a_changed_configuration_reparses_everything(self):
        self.check()
        self.project.config(SECTIONS + "[checks.include_guards]\n")
        _, counts = self.check()
        self.assertEqual(counts["units"], {"reused": 0, "parsed": 2})
        self.assertEqual(counts["headers"], {"reused": 0, "parsed": 1})

    def test_an_include_path_variable_is_part_of_the_key(self):
        self.check()
        completed, report, counts = run(
            self.config, env={**os.environ, "CPATH": str(self.project.root / "include")}
        )
        self.assertEqual(
            (completed.returncode, completed.stderr), (1, ""), completed.stderr
        )
        self.assertEqual(counts["units"], {"reused": 0, "parsed": 2})

    def test_a_unit_that_did_not_parse_is_never_reused(self):
        self.project.config(
            SECTIONS.replace('"widget.cpp"]', '"widget.cpp", "broken.cpp"]').replace(
                '"widget.cpp" = "include/widget.hpp"',
                '"widget.cpp" = "include/widget.hpp", "broken.cpp" = "include/core.hpp"',
            )
        )
        self.write("broken.cpp", '#include "core.hpp"\nthis is not C++;\n')
        commands = [*self.commands, self.project.command("broken.cpp")]
        self.database(commands)
        for _ in range(2):
            completed, report, counts = run(self.config)
            self.assertEqual(completed.returncode, 2, completed.stderr)
            self.assertTrue(
                any(item["code"] == "analysis_failed" for item in report["diagnostics"])
            )
        self.assertEqual(counts["units"], {"reused": 2, "parsed": 1})

    def test_a_damaged_record_only_counts_as_a_miss(self):
        first, _ = self.check()
        records = sorted((self.project.root / ROOT).rglob("*.record"))
        # Two units and one virtual unit.
        self.assertEqual(len(records), 3)
        records[0].write_bytes(b"not a record")
        second, counts = self.check()
        self.assertEqual(counts["units"]["parsed"] + counts["headers"]["parsed"], 1)
        self.assertEqual(second, first)
        _, counts = self.check()
        self.assertEqual(counts["units"]["parsed"] + counts["headers"]["parsed"], 0)

    def test_a_cache_that_cannot_be_opened_only_means_parsing(self):
        # A file where the directory should be.
        _, counts = self.check("--cache", self.config)
        self.assertEqual(counts["units"], {"reused": 0, "parsed": 2})
        _, counts = self.check("--cache", self.config)
        self.assertEqual(counts["units"], {"reused": 0, "parsed": 2})

    def test_without_a_cache_nothing_is_written(self):
        report, counts = self.check("--no-cache")
        self.assertIsNone(counts)
        self.assertNotIn("cache", report["compilation"])
        self.assertFalse((self.project.root / ".cache").exists())

    def test_the_cache_lives_beside_the_configuration_whatever_the_working_directory(
        self,
    ):
        project = self.project
        files = project.root / "cfg"
        files.mkdir()
        (files / "cpp-arch-check.toml").write_bytes(
            (
                'version = 1\ncompile_commands = "build/compile_commands.json"\n'
                'output = "build/report.json"\n' + SECTIONS
            ).encode("utf-8")
        )
        for name in (
            "include/core.hpp",
            "include/widget.hpp",
            "include/common.hpp",
            "core.cpp",
            "widget.cpp",
        ):
            (files / name).parent.mkdir(parents=True, exist_ok=True)
            (files / name).write_bytes((project.root / name).read_bytes())
            os.utime(files / name, (self.stamp, self.stamp))
        project.write("cfg/build/compile_commands.json", json.dumps(self.commands))
        config = files / "cpp-arch-check.toml"
        completed, report, counts = run(config, cwd=project.root)
        self.assertEqual(
            (completed.returncode, completed.stderr), (1, ""), completed.stderr
        )
        self.assertEqual(counts["directory"], str(files / ROOT))
        self.assertFalse((project.root / ROOT).exists())
        completed, report, counts = run(config, cwd=project.root)
        self.assertEqual(counts["units"], {"reused": 2, "parsed": 0})


class CacheRecordsTest(unittest.TestCase):
    def setUp(self):
        self.root = Project(self).root / "cache"

    def test_profiles_nobody_used_for_a_month_are_removed(self):
        store = cache.Store(self.root, "a" * 32)
        store.open()
        key = store.key("unit", "src/a.cpp", "build", ["-std=c++20"], False)
        store.store(key, b"body", {})
        self.assertEqual(store.load(key), b"body")
        stale = self.root / "check" / ("b" * 16)
        recent = self.root / "check" / ("c" * 16)
        for directory in (stale, recent):
            directory.mkdir()
        os.utime(stale, (0, 0))
        cache.Store(self.root, "a" * 32).open()
        self.assertFalse(stale.exists())
        self.assertTrue(recent.exists())
        # The keys of another profile differ.
        self.assertNotEqual(
            key,
            cache.Store(self.root, "d" * 32).key(
                "unit", "src/a.cpp", "build", ["-std=c++20"], False
            ),
        )

    def test_a_record_whose_file_changed_is_not_loaded(self):
        store = cache.Store(self.root, "a" * 32)
        store.open()
        source = self.root.parent / "a.cpp"
        source.write_bytes(b"int a;\n")
        os.utime(source, (0, 0))
        stat = source.stat()
        key = store.key("unit", "a.cpp")
        store.store(key, b"body", {str(source): [stat.st_mtime_ns, stat.st_size]})
        self.assertEqual(store.load(key), b"body")
        source.write_bytes(b"int ab;\n")
        self.assertIsNone(store.load(key))


class DraftCacheTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)
        self.project.config("\n")
        self.project.write("a.cpp", '#include "a.h"\n')
        self.project.write("a.h", "#pragma once\n\nint f();\n")
        self.project.write(
            "build/compile_commands.json",
            json.dumps([self.project.command("a.cpp")]),
        )

    def suggest(self, *arguments):
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "cpp_arch_check.cli",
                "--config",
                str(self.project.root / "cpp-arch-check.toml"),
                "suggest-ownership",
                *map(str, arguments),
            ],
            cwd=self.project.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            (completed.returncode, completed.stderr), (0, ""), completed.stderr
        )
        return completed.stdout

    def test_the_draft_keeps_its_facts_beside_the_configuration_by_default(self):
        self.assertIn("1 entries parsed, 0 entries reused", self.suggest())
        self.assertTrue((self.project.root / ROOT / "draft").is_dir())
        self.assertIn("0 entries parsed, 1 entries reused", self.suggest())
        self.project.write("a.h", "#pragma once\n\nint f(int);\n")
        self.assertIn("1 entries parsed, 0 entries reused", self.suggest())

    def test_without_a_cache_the_draft_writes_nothing(self):
        self.assertIn("1 entries parsed, 0 entries reused", self.suggest("--no-cache"))
        self.assertFalse((self.project.root / ".cache").exists())
        # The option goes before the command as well.
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "cpp_arch_check.cli",
                "--config",
                str(self.project.root / "cpp-arch-check.toml"),
                "--no-cache",
                "suggest-ownership",
            ],
            cwd=self.project.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            (completed.returncode, completed.stderr), (0, ""), completed.stderr
        )
        self.assertIn("1 entries parsed, 0 entries reused", completed.stdout)
        self.assertFalse((self.project.root / ".cache").exists())


if __name__ == "__main__":
    unittest.main()
