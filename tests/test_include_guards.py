from pathlib import Path
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


class IncludeGuardTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def test_valid_guards_pass_and_report_coverage(self):
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = ["include/core.hpp", "include/detail.hpp"]
sources = ["core.cpp"]
"""
        )
        self.project.write(
            "include/core.hpp",
            "\ufeff// core.hpp -*-C++-*-\n"
            "/* banner\n   continues */\n"
            "#ifndef INCLUDED_CORE\n#define INCLUDED_CORE\n"
            '#include "detail.hpp"\n'
            "#ifdef _WIN32\nint win;\n#endif\n"
            "namespace { int x; }\n#endif // INCLUDED_CORE\n",
        )
        self.project.write(
            "include/detail.hpp",
            "#if !defined(INCLUDED_DETAIL)\n#define INCLUDED_DETAIL\n#endif\n",
        )
        self.project.write("core.cpp", '#include "core.hpp"\nint main() {}\n')
        report = self.project.check([self.project.command("core.cpp")], 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            report["checks"]["include_guards"],
            {
                "sections": ["1.5", "2.6", "2.15"],
                "components": ["core"],
                "expected_files": 2,
                "covered_files": 2,
                "complete": True,
                "options": {
                    "pragma_once": True,
                    "pattern": None,
                    "external_guards": False,
                },
            },
        )

    def test_missing_guard_is_reported_at_the_first_substantive_line(self):
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = ["include/unguarded.hpp", "include/conditional.hpp"]
sources = ["core.cpp"]
"""
        )
        self.project.write(
            "include/unguarded.hpp",
            "\ufeff// unguarded.hpp -*-C++-*-\n\n/* banner\n   spanning lines */\n"
            "int first;\n",
        )
        self.project.write(
            "include/conditional.hpp",
            "#ifndef __cplusplus\n#error C++ required\n#endif\nclass Second {};\n",
        )
        self.project.write("core.cpp", '#include "unguarded.hpp"\nint main() {}\n')
        report = self.project.check([self.project.command("core.cpp")], 1)
        findings = {
            Path(item["location"]["file"]).name: item for item in report["findings"]
        }
        self.assertEqual(set(findings), {"unguarded.hpp", "conditional.hpp"})
        for name, line in (("unguarded.hpp", 5), ("conditional.hpp", 1)):
            finding = findings[name]
            self.assertEqual(
                finding["location"],
                {
                    "file": str(self.project.root / "include" / name),
                    "line": line,
                    "column": 1,
                    "offset": finding["location"]["offset"],
                },
            )
            self.assertEqual(finding["rule"], "include_guards")
            self.assertEqual(finding["sections"], ["1.5", "2.6", "2.15"])
            self.assertEqual(finding["component"], "core")
            self.assertEqual(finding["evidence"][0]["kind"], "missing_guard")
            self.assertEqual(finding["evidence"][0]["compile_entries"], [])

    def test_incomplete_guards_report_what_lies_outside_the_protection(self):
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = [
  "include/after.hpp", "include/before.hpp", "include/unterminated.hpp",
  "include/nodefine.hpp", "include/mismatch.hpp", "include/misplaced.hpp",
]
sources = ["core.cpp"]
"""
        )
        self.project.write(
            "include/after.hpp",
            "#ifndef AFTER\n#define AFTER\nint a;\n#endif\nint b;\n",
        )
        self.project.write(
            "include/before.hpp",
            "#include <cstddef>\n#ifndef BEFORE\n#define BEFORE\n#endif\n",
        )
        self.project.write(
            "include/unterminated.hpp", "#ifndef OPEN\n#define OPEN\nint c;\n"
        )
        self.project.write("include/nodefine.hpp", "#ifndef NODEFINE\nint d;\n#endif\n")
        self.project.write(
            "include/mismatch.hpp", "#ifndef MISMATCH\n#define OTHER\nint e;\n#endif\n"
        )
        self.project.write(
            "include/misplaced.hpp",
            "#ifndef MISPLACED\n#include <cstddef>\n#define MISPLACED\n#endif\n",
        )
        self.project.write("core.cpp", "#include <cstddef>\nint main() {}\n")
        report = self.project.check([self.project.command("core.cpp")], 1)
        located = {
            (Path(item["location"]["file"]).name, item["location"]["line"]): item
            for item in report["findings"]
        }
        self.assertEqual(
            {key: item["evidence"][0]["kind"] for key, item in located.items()},
            {
                ("after.hpp", 5): "content_after_guard",
                ("before.hpp", 1): "content_before_guard",
                ("unterminated.hpp", 1): "unterminated_guard",
                ("nodefine.hpp", 1): "define_missing",
                ("mismatch.hpp", 1): "define_mismatch",
                ("misplaced.hpp", 1): "define_misplaced",
            },
        )
        self.assertEqual(
            located["after.hpp", 5]["evidence"][0]["guard"],
            {
                "file": str(self.project.root / "include/after.hpp"),
                "line": 1,
                "column": 1,
                "offset": 0,
            },
        )
        self.assertEqual(located["before.hpp", 1]["evidence"][0]["guard"]["line"], 2)
        self.assertEqual(
            located["mismatch.hpp", 1]["evidence"][0],
            {
                "kind": "define_mismatch",
                "macro": "MISMATCH",
                "defined": "OTHER",
                "define": {
                    "file": str(self.project.root / "include/mismatch.hpp"),
                    "line": 2,
                    "column": 1,
                    "offset": 17,
                },
                "compile_entries": [],
            },
        )

    def test_crlf_headers_report_the_same_lines_and_columns(self):
        project = self.project
        project.config(
            """
[checks.include_guards]
[components.core]
headers = ["include/mismatch.hpp", "include/after.hpp"]
sources = ["core.cpp"]
"""
        )
        # A Windows checkout carries CRLF; lines and columns do not change.
        (project.root / "include").mkdir()
        (project.root / "include/mismatch.hpp").write_bytes(
            b"#ifndef MISMATCH\r\n#define OTHER\r\nint e;\r\n#endif\r\n"
        )
        (project.root / "include/after.hpp").write_bytes(
            b"#ifndef AFTER\r\n#define AFTER\r\nint a;\r\n#endif\r\nint b;\r\n"
        )
        project.write("core.cpp", "#include <cstddef>\nint main() {}\n")
        report = project.check([project.command("core.cpp")], 1)
        self.assertEqual(report["status"], "violations")
        located = {
            (Path(item["location"]["file"]).name, item["location"]["line"]): item
            for item in report["findings"]
        }
        self.assertEqual(
            {key: item["evidence"][0]["kind"] for key, item in located.items()},
            {
                ("mismatch.hpp", 1): "define_mismatch",
                ("after.hpp", 5): "content_after_guard",
            },
        )
        define = located["mismatch.hpp", 1]["evidence"][0]["define"]
        self.assertEqual((define["line"], define["column"]), (2, 1))

    def test_duplicate_guards_are_found_even_when_a_header_is_never_entered(self):
        self.project.config(
            """
[checks.include_guards]
components = ["a"]
[components.a]
headers = ["include/a/config.h", "include/a/unique.h"]
sources = ["main.cpp"]
[components.b]
headers = ["include/b/config.h"]
"""
        )
        for name in ("a/config.h", "b/config.h"):
            self.project.write(
                f"include/{name}",
                "// config\n#ifndef CONFIG_H\n#define CONFIG_H\nint config;\n#endif\n",
            )
        self.project.write(
            "include/a/unique.h", "#ifndef A_UNIQUE_H\n#define A_UNIQUE_H\n#endif\n"
        )
        self.project.write("main.cpp", '#include "config.h"\nint main() {}\n')
        command = self.project.command("main.cpp", "-Iinclude/a")
        command["arguments"].remove("-Iinclude")
        report = self.project.check([command], 1)
        self.assertEqual(report["status"], "violations")
        self.assertEqual(report["translation_units"]["analyzed"], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], "include_guards")
        self.assertEqual(finding["component"], "a")
        self.assertEqual(
            finding["location"],
            {
                "file": str(self.project.root / "include/a/config.h"),
                "line": 2,
                "column": 1,
                "offset": 10,
            },
        )
        self.assertIn("CONFIG_H", finding["message"])
        evidence = finding["evidence"]
        self.assertEqual(
            [
                (item["component"], Path(item["file"]).name, item["line"])
                for item in evidence
            ],
            [("a", "config.h", 2), ("b", "config.h", 2)],
        )
        self.assertEqual({item["kind"] for item in evidence}, {"duplicate_guard"})
        self.assertEqual({item["macro"] for item in evidence}, {"CONFIG_H"})
        self.assertEqual(report["checks"]["include_guards"]["expected_files"], 2)
        self.assertEqual(report["checks"]["include_guards"]["complete"], True)

    def test_pragma_once_is_accepted_or_rejected_by_configuration(self):
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = ["include/once.hpp", "include/both.hpp", "include/conditional.hpp"]
sources = ["core.cpp"]
"""
        )
        self.project.write("include/once.hpp", "// once.hpp\n#pragma once\nint once;\n")
        self.project.write(
            "include/conditional.hpp",
            "#if __has_include(<x.h>)\n#pragma once\n#endif\nint conditional;\n",
        )
        self.project.write(
            "include/both.hpp", "#pragma once\n#ifndef BOTH\n#define BOTH\n#endif\n"
        )
        self.project.write(
            "core.cpp",
            '#include "once.hpp"\n#include "both.hpp"\n#include "conditional.hpp"\n'
            "int main() {}\n",
        )
        commands = [self.project.command("core.cpp")]
        # A #pragma once inside a condition does not protect the file.
        report = self.project.check(commands, 1)
        (finding,) = report["findings"]
        self.assertEqual(Path(finding["location"]["file"]).name, "conditional.hpp")
        self.assertEqual(finding["location"]["line"], 1)
        self.assertEqual(finding["evidence"][0]["kind"], "missing_guard")
        self.assertEqual(
            report["checks"]["include_guards"]["options"]["pragma_once"], True
        )
        self.project.config(
            """
[checks.include_guards]
pragma_once = false
[components.core]
headers = ["include/once.hpp", "include/both.hpp", "include/conditional.hpp"]
sources = ["core.cpp"]
"""
        )
        report = self.project.check(commands, 1)
        findings = {
            Path(item["location"]["file"]).name: item for item in report["findings"]
        }
        # once.hpp relies on the pragma alone: the pragma finding replaces missing.
        self.assertEqual(set(findings), {"once.hpp", "both.hpp", "conditional.hpp"})
        self.assertEqual(
            [findings[name]["location"]["line"] for name in ("once.hpp", "both.hpp")],
            [2, 1],
        )
        self.assertEqual(
            findings["conditional.hpp"]["evidence"][0]["kind"], "pragma_once_rejected"
        )
        self.assertEqual(
            findings["once.hpp"]["evidence"][0],
            {"kind": "pragma_once_rejected", "compile_entries": []},
        )
        self.assertEqual(
            report["checks"]["include_guards"]["options"]["pragma_once"], False
        )

    def test_predictable_guard_names_follow_the_configured_pattern(self):
        headers = """
headers = [
  "include/core.hpp", "include/other-name.hpp", "include/detail.hpp",
  "include/once.hpp",
]
sources = ["core.cpp"]
"""
        self.project.config(
            '\n[checks.include_guards]\npattern = "INCLUDED_{STEM}"\n[components.core]'
            + headers
        )
        self.project.write(
            "include/core.hpp", "#ifndef INCLUDED_CORE\n#define INCLUDED_CORE\n#endif\n"
        )
        self.project.write(
            "include/other-name.hpp",
            "#ifndef INCLUDED_OTHER_NAME\n#define INCLUDED_OTHER_NAME\n#endif\n",
        )
        self.project.write(
            "include/detail.hpp", "#ifndef DETAIL_HPP\n#define DETAIL_HPP\n#endif\n"
        )
        self.project.write("include/once.hpp", "#pragma once\n")
        self.project.write("core.cpp", "#include <cstddef>\nint main() {}\n")
        commands = [self.project.command("core.cpp")]
        report = self.project.check(commands, 1)
        (finding,) = report["findings"]
        self.assertEqual(Path(finding["location"]["file"]).name, "detail.hpp")
        self.assertEqual(finding["location"]["line"], 1)
        self.assertEqual(
            finding["evidence"][0],
            {
                "kind": "unpredictable_guard",
                "macro": "DETAIL_HPP",
                "expected": "INCLUDED_DETAIL",
                "pattern": "INCLUDED_{STEM}",
                "compile_entries": [],
            },
        )
        self.project.config(
            '\n[checks.include_guards]\npattern = "{file}_guard"\n[components.core]'
            + headers
        )
        self.project.write(
            "include/core.hpp", "#ifndef INCLUDED_CORE\n#define INCLUDED_CORE\n#endif\n"
        )
        report = self.project.check(commands, 1)
        finding = next(
            item
            for item in report["findings"]
            if Path(item["location"]["file"]).name == "core.hpp"
        )
        self.assertEqual(finding["evidence"][0]["expected"], "core_hpp_guard")
        self.assertEqual(
            report["checks"]["include_guards"]["options"]["pattern"], "{file}_guard"
        )

    def write_external_guard_project(self):
        self.project.write(
            "include/foo.hpp",
            "#ifndef INCLUDED_FOO\n#define INCLUDED_FOO\nint foo();\n#endif\n",
        )
        self.project.write("include/plain.h", "int plain();\n")
        self.project.write("include/once.hpp", "#pragma once\nint once();\n")
        self.project.write(
            "include/core.hpp",
            "#ifndef CORE_HPP\n#define CORE_HPP\n"
            '#ifndef INCLUDED_FOO\n#include "foo.hpp"\n#endif\n#endif\n',
        )
        self.project.write(
            "include/ordinary.hpp",
            "#ifndef ORDINARY_HPP\n#define ORDINARY_HPP\n"
            '#ifdef USE_FOO\n#include "foo.hpp"\n#endif\n'
            "#ifndef OTHER_FEATURE\n#define OTHER_FEATURE 1\n"
            '#include "foo.hpp"\n#endif\n'
            "#endif\n",
        )
        self.project.write(
            "guarded.cpp",
            '#ifndef INCLUDED_FOO\n#include "foo.hpp"\n#endif\n'
            '#ifndef ONCE_HPP\n#include "once.hpp"\n#endif\n'
            '#ifndef PLAIN_H\n#include "plain.h"\n#define PLAIN_H\n#endif\n'
            "int value = foo() + plain();\n",
        )
        self.project.write(
            "core.cpp",
            '#include "core.hpp"\n#include "ordinary.hpp"\n'
            "int main() { return foo(); }\n",
        )

    def test_redundant_external_guards_are_reported_only_when_enabled(self):
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = ["include/core.hpp", "include/ordinary.hpp"]
sources = ["core.cpp", "guarded.cpp"]
"""
        )
        self.write_external_guard_project()
        commands = [
            self.project.command("core.cpp"),
            self.project.command("guarded.cpp"),
        ]
        report = self.project.check(commands, 0)
        self.assertEqual(report["findings"], [])
        self.project.config(
            """
[checks.include_guards]
external_guards = true
[components.core]
headers = ["include/core.hpp", "include/ordinary.hpp"]
sources = ["core.cpp", "guarded.cpp"]
"""
        )
        report = self.project.check(commands, 1)
        self.assertEqual(report["status"], "violations")
        located = {
            (Path(item["location"]["file"]).name, item["location"]["line"]): item
            for item in report["findings"]
        }
        self.assertEqual(
            set(located),
            {("core.hpp", 3), ("guarded.cpp", 1), ("guarded.cpp", 4)},
        )
        core = located["core.hpp", 3]
        self.assertEqual(core["component"], "core")
        self.assertEqual(core["sections"], ["1.5", "2.6", "2.15"])
        self.assertIn("external", core["message"].lower())
        self.assertEqual(
            core["evidence"][0],
            {
                "kind": "external_guard",
                "macro": "INCLUDED_FOO",
                "include": {
                    "file": str(self.project.root / "include/core.hpp"),
                    "line": 4,
                    "column": 1,
                    "offset": 55,
                },
                "target": str(self.project.root / "include/foo.hpp"),
                "target_macro": "INCLUDED_FOO",
                "target_guard": {
                    "file": str(self.project.root / "include/foo.hpp"),
                    "line": 1,
                    "column": 1,
                    "offset": 0,
                },
                "target_pragma": None,
                "compile_entries": [0],
            },
        )
        guarded = located["guarded.cpp", 1]
        self.assertEqual(guarded["evidence"][0]["include"]["line"], 2)
        self.assertEqual(guarded["evidence"][0]["compile_entries"], [1])
        pragma = located["guarded.cpp", 4]["evidence"][0]
        self.assertEqual(
            {
                key: pragma[key]
                for key in ("macro", "target_macro", "target_guard", "target_pragma")
            },
            {
                "macro": "ONCE_HPP",
                "target_macro": None,
                "target_guard": None,
                "target_pragma": {
                    "file": str(self.project.root / "include/once.hpp"),
                    "line": 1,
                    "column": 1,
                    "offset": 0,
                },
            },
        )
        self.assertEqual(report["checks"]["include_guards"]["complete"], True)

    def test_unobserved_external_guard_includes_are_coverage_gaps(self):
        self.project.config(
            """
[checks.include_guards]
external_guards = true
[components.core]
headers = ["include/core.hpp", "include/late.hpp"]
sources = ["core.cpp", "late.cpp", "uncompiled.cpp", "vanished.cpp"]
"""
        )
        self.write_external_guard_project()
        self.project.write(
            "include/late.hpp",
            "#ifndef LATE_HPP\n#define LATE_HPP\n#ifndef INCLUDED_FOO\n"
            '#include "foo.hpp"\n#endif\n#endif\n',
        )
        self.project.write(
            "late.cpp", '#include "foo.hpp"\n#include "late.hpp"\nint late = foo();\n'
        )
        self.project.write(
            "uncompiled.cpp",
            '#ifndef INCLUDED_FOO\n#include "foo.hpp"\n#endif\nint x = foo();\n',
        )
        report = self.project.check(
            [self.project.command("core.cpp"), self.project.command("late.cpp")], 2
        )
        self.assertEqual(report["status"], "incomplete")
        (finding,) = report["findings"]
        self.assertEqual(Path(finding["location"]["file"]).name, "core.hpp")
        gaps = {
            (Path(item["file"]).name, item["line"]): item
            for item in report["diagnostics"]
            if item["code"] == "external_guard_unresolved"
        }
        self.assertEqual(set(gaps), {("late.hpp", 4), ("uncompiled.cpp", 2)})
        self.assertEqual(gaps["uncompiled.cpp", 2]["rule"], "include_guards")
        vanished = [
            item
            for item in report["diagnostics"]
            if item["code"] == "source_unreadable"
        ]
        self.assertEqual(
            [(item["file"], item["rule"]) for item in vanished],
            [(str(self.project.root / "vanished.cpp"), "include_guards")],
        )
        self.assertEqual(gaps["uncompiled.cpp", 2]["macro"], "INCLUDED_FOO")
        self.assertEqual(report["checks"]["include_guards"]["complete"], False)
        self.assertEqual(report["checks"]["include_guards"]["expected_files"], 2)
        self.assertEqual(report["checks"]["include_guards"]["covered_files"], 2)

    def test_invalid_options_are_configuration_errors(self):
        cases = {
            'pragma_once = "yes"': (
                "checks.include_guards.pragma_once must be a boolean"
            ),
            "external_guards = 1": (
                "checks.include_guards.external_guards must be a boolean"
            ),
            'pattern = "INCLUDED_{"': (
                "checks.include_guards.pattern may only use the placeholders "
                "STEM, stem, FILE, file"
            ),
            'pattern = ""': "checks.include_guards.pattern must be a nonempty string",
            'pattern = "INCLUDED_{NAME}"': (
                "checks.include_guards.pattern may only use the placeholders "
                "STEM, stem, FILE, file"
            ),
            "guards = true": "checks.include_guards has unknown fields: guards",
        }
        self.project.write("include/core.hpp", "#pragma once\n")
        for option, message in cases.items():
            self.project.config(
                f"\n[checks.include_guards]\n{option}\n"
                '[components.core]\nheaders = ["include/core.hpp"]\n'
            )
            report = self.project.check([], 2)
            self.assertEqual(report["status"], "error", option)
            (diagnostic,) = report["diagnostics"]
            self.assertEqual(diagnostic["code"], "run_error", option)
            self.assertEqual(diagnostic["message"], message)

    def test_fragments_need_no_guard_but_take_part_in_uniqueness(self):
        # header_kinds (ticket 04) decides which headers must carry a guard.
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = [
  "include/detail.inl", "include/plain.hpp", "include/shared.hpp", "include/shared.inl",
]
header_kinds = { "include/detail.inl" = "standalone", "include/plain.hpp" = "fragment" }
sources = ["core.cpp"]
"""
        )
        self.project.write("include/detail.inl", "int fragment() { return 1; }\n")
        self.project.write("include/plain.hpp", "int plain();\n")
        self.project.write(
            "include/shared.inl", "#ifndef SHARED\n#define SHARED\nint inl();\n#endif\n"
        )
        self.project.write(
            "include/shared.hpp", "#ifndef SHARED\n#define SHARED\nint hpp();\n#endif\n"
        )
        self.project.write(
            "core.cpp", '#include "shared.hpp"\nint main() { return hpp(); }\n'
        )
        report = self.project.check([self.project.command("core.cpp")], 1)
        findings = {item["evidence"][0]["kind"]: item for item in report["findings"]}
        self.assertEqual(set(findings), {"missing_guard", "duplicate_guard"})
        self.assertEqual(
            Path(findings["missing_guard"]["location"]["file"]).name, "detail.inl"
        )
        self.assertEqual(
            sorted(
                Path(item["file"]).name
                for item in findings["duplicate_guard"]["evidence"]
            ),
            ["shared.hpp", "shared.inl"],
        )
        self.assertEqual(report["checks"]["include_guards"]["expected_files"], 2)
        self.assertEqual(report["checks"]["include_guards"]["covered_files"], 2)

    def test_unreadable_headers_are_coverage_gaps_not_violations(self):
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = ["include/core.hpp", "include/missing.hpp", "include/wide.hpp"]
sources = ["core.cpp"]
"""
        )
        self.project.write("include/core.hpp", "#ifndef CORE\n#define CORE\n#endif\n")
        (self.project.root / "include/wide.hpp").write_bytes(
            "#ifndef WIDE\n#define WIDE\nint wide;\n#endif\n".encode("utf-16")
        )
        self.project.write("core.cpp", "#include <cstddef>\nint main() {}\n")
        report = self.project.check([self.project.command("core.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        gaps = {
            Path(item["file"]).name: item
            for item in report["diagnostics"]
            if item["code"] == "header_unreadable"
        }
        self.assertEqual(set(gaps), {"missing.hpp", "wide.hpp"})
        self.assertEqual(gaps["wide.hpp"]["rule"], "include_guards")
        self.assertEqual(
            report["checks"]["include_guards"],
            {
                "sections": ["1.5", "2.6", "2.15"],
                "components": ["core"],
                "expected_files": 3,
                "covered_files": 1,
                "complete": False,
                "options": {
                    "pragma_once": True,
                    "pattern": None,
                    "external_guards": False,
                },
            },
        )

    def test_comments_strings_and_splices_do_not_fake_a_guard(self):
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = [
  "include/fake.hpp", "include/spliced.hpp", "include/fakes.hpp",
  "include/spaces.hpp", "include/early.hpp",
]
sources = ["core.cpp"]
"""
        )
        self.project.write(
            "include/fake.hpp",
            '#ifndef FAKE\n#define FAKE\nconst char* sample = R"code(\n'
            '#endif\n)code";\n'
            "int fake;\n#endif\n",
        )
        self.project.write(
            "include/spliced.hpp",
            "# /* c */ ifndef SPLICED\n#define SPLICED \\\n\n"
            "// comment ending with a backslash \\\n#endif\nint after;\n#endif\n",
        )
        self.project.write(
            "include/fakes.hpp",
            "#ifndef FAKES\n#define FAKES\n"
            'const char* a = "/* not a comment */"; // trailing /* ...\n'
            "int b = 1'000'000; // don't\n// #endif\nint c = 1'000'000'000LL;\n"
            "/* #endif */\n#endif\n",
        )
        self.project.write(
            "include/spaces.hpp", "#  ifndef SPACES\n#\tdefine SPACES\n#  endif\n"
        )
        self.project.write(
            "include/early.hpp",
            "#ifndef EARLY\n#define EARLY\n#ifdef _WIN32\nint win;\n#endif\n"
            "int after;\n",
        )
        self.project.write("core.cpp", "#include <cstddef>\nint main() {}\n")
        report = self.project.check([self.project.command("core.cpp")], 1)
        (finding,) = report["findings"]
        self.assertEqual(Path(finding["location"]["file"]).name, "early.hpp")
        self.assertEqual(finding["location"]["line"], 1)
        self.assertEqual(finding["evidence"][0]["kind"], "unterminated_guard")

    def test_guard_alternative_branches_cannot_escape_protection(self):
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = [
  "include/else.hpp", "include/elif.hpp", "include/empty.hpp", "include/nested.hpp",
  "include/opener.hpp",
]
sources = ["core.cpp"]
"""
        )
        self.project.write(
            "include/else.hpp",
            "#ifndef ELSE\n#define ELSE\nint a;\n#else\nint b;\n#endif\n",
        )
        self.project.write(
            "include/elif.hpp",
            "#ifndef ELIF\n#define ELIF\nint a;\n#elif ELIF_EXTRA\nint b;\n"
            "#else\n#endif\n",
        )
        # An alternative that holds only comments cannot reprocess anything.
        self.project.write(
            "include/empty.hpp",
            "#ifndef EMPTY\n#define EMPTY\nint a;\n#else\n// nothing\n#endif\n",
        )
        # Branches of a conditional nested in the guarded body are fine.
        self.project.write(
            "include/nested.hpp",
            "#ifndef NESTED\n#define NESTED\n#ifdef _WIN32\nint win;\n#else\n"
            "int posix;\n#endif\n#endif\n",
        )
        # A conditional opened inside the alternative is itself content there.
        self.project.write(
            "include/opener.hpp",
            "#ifndef OPENER\n#define OPENER\nint a;\n#else\n#ifdef X\nint b;\n"
            "#endif\n#endif\n",
        )
        self.project.write("core.cpp", "#include <cstddef>\nint main() {}\n")
        report = self.project.check([self.project.command("core.cpp")], 1)
        located = {
            (Path(item["location"]["file"]).name, item["location"]["line"]): item
            for item in report["findings"]
        }
        self.assertEqual(
            set(located), {("else.hpp", 5), ("elif.hpp", 5), ("opener.hpp", 5)}
        )
        text = (self.project.root / "include/else.hpp").read_text()
        self.assertEqual(
            located["else.hpp", 5]["evidence"][0],
            {
                "kind": "content_in_alternative_branch",
                "macro": "ELSE",
                "branch": {
                    "file": str(self.project.root / "include/else.hpp"),
                    "line": 4,
                    "column": 1,
                    "offset": text.index("#else"),
                },
                "guard": {
                    "file": str(self.project.root / "include/else.hpp"),
                    "line": 1,
                    "column": 1,
                    "offset": 0,
                },
                "compile_entries": [],
            },
        )
        self.assertIn("ELSE", located["else.hpp", 5]["message"])
        self.assertEqual(located["elif.hpp", 5]["evidence"][0]["branch"]["line"], 4)
        self.assertEqual(located["opener.hpp", 5]["evidence"][0]["branch"]["line"], 4)
        self.assertEqual(report["checks"]["include_guards"]["complete"], True)

    def test_undefining_the_guard_macro_in_the_body_is_reported_or_a_gap(self):
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = ["include/undef.hpp", "include/toggle.hpp",\n  "include/after.hpp"]
sources = ["core.cpp"]
"""
        )
        # The macro is undefined when the first inclusion ends: nothing is protected.
        self.project.write(
            "include/undef.hpp",
            "#ifndef UNDEF\n#define UNDEF\nint a;\n#undef UNDEF\n#endif\n",
        )
        # Defined again before the inclusion ends, so the guard still holds.
        self.project.write(
            "include/toggle.hpp",
            "#ifndef TOGGLE\n#define TOGGLE\n#undef TOGGLE\n#define TOGGLE\n"
            "int a;\n#endif\n",
        )
        # After the guard this is content outside the protection, as before.
        self.project.write(
            "include/after.hpp",
            "#ifndef AFTER\n#define AFTER\nint a;\n#endif\n#undef AFTER\n",
        )
        self.project.write("core.cpp", "#include <cstddef>\nint main() {}\n")
        report = self.project.check([self.project.command("core.cpp")], 1)
        located = {
            (Path(item["location"]["file"]).name, item["location"]["line"]): item
            for item in report["findings"]
        }
        self.assertEqual({("undef.hpp", 4), ("after.hpp", 5)}, set(located))
        text = (self.project.root / "include/undef.hpp").read_text()
        self.assertEqual(
            located["undef.hpp", 4]["evidence"][0],
            {
                "kind": "guard_undefined",
                "macro": "UNDEF",
                "undef": {
                    "file": str(self.project.root / "include/undef.hpp"),
                    "line": 4,
                    "column": 1,
                    "offset": text.index("#undef"),
                },
                "guard": {
                    "file": str(self.project.root / "include/undef.hpp"),
                    "line": 1,
                    "column": 1,
                    "offset": 0,
                },
                "compile_entries": [],
            },
        )
        self.assertEqual(
            located["after.hpp", 5]["evidence"][0]["kind"], "content_after_guard"
        )
        # Whether a nested #undef runs depends on the translation unit: a gap.
        self.project.write(
            "include/conditional.hpp",
            "#ifndef COND\n#define COND\n#ifdef FEATURE\n#undef COND\n#endif\n"
            "int a;\n#endif\n",
        )
        self.project.config(
            """
[checks.include_guards]
[components.core]
headers = ["include/conditional.hpp"]
sources = ["core.cpp"]
"""
        )
        text = (self.project.root / "include/conditional.hpp").read_text()
        report = self.project.check([self.project.command("core.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            [
                {key: item[key] for key in ("rule", "code", "file", "line", "offset")}
                for item in report["diagnostics"]
            ],
            [
                {
                    "rule": "include_guards",
                    "code": "guard_undef_ambiguous",
                    "file": str(self.project.root / "include/conditional.hpp"),
                    "line": 4,
                    "offset": text.index("#undef"),
                }
            ],
        )
        self.assertEqual(report["checks"]["include_guards"]["complete"], False)


if __name__ == "__main__":
    unittest.main()
