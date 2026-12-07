import json
from pathlib import Path
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


class HeaderIsolationTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def test_self_contained_header_is_covered_with_its_clients_context(self):
        project = self.project
        project.config(
            """
[checks.header_isolation]
[components.core]
headers = ["include/core.hpp"]
sources = ["client.cpp"]
"""
        )
        project.write(
            "include/provider.hpp", "#pragma once\nstruct Provider { int value; };\n"
        )
        project.write(
            "include/core.hpp",
            '#include "provider.hpp"\ninline int limit() { return PROJECT_LIMIT; }\n'
            "consteval int standard() { return 1; }\n",
        )
        project.write(
            "client.cpp",
            '#include "provider.hpp"\n#include "core.hpp"\n'
            "int main() { return limit() + standard(); }\n",
        )
        # A command string with an absolute input still lends its context.
        report = project.check(
            [
                project.command(
                    project.path("client.cpp"), "-DPROJECT_LIMIT=7", text=True
                )
            ],
            0,
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(
            report["checks"]["header_isolation"],
            {
                "sections": ["2.6"],
                "components": ["core"],
                "expected_files": 1,
                "covered_files": 1,
                "complete": True,
            },
        )
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])

    def test_a_client_that_includes_the_header_first_proves_its_context(self):
        project = self.project
        project.config(
            """
[checks.header_isolation]
[components.core]
headers = ["include/core.hpp"]
sources = ["client.cpp"]
"""
        )
        project.write(
            "include/provider.hpp", "#pragma once\nstruct Provider { int value; };\n"
        )
        project.write(
            "include/core.hpp",
            '#include "provider.hpp"\n'
            "inline int read(const Provider &provider) { return provider.value; }\n",
        )
        body = "int main() { Provider provider{1}; return read(provider); }\n"
        # Comments before the include do not matter.
        project.write(
            "client.cpp",
            "// The own header comes first.\n\n" + '#include "core.hpp"\n' + body,
        )
        (command,) = [project.command("client.cpp")]
        first = project.check([command], 0, "--cache", str(project.path("cache-first")))
        self.assertEqual(first["compilation"]["cache"]["headers"], {"reused": 0, "parsed": 0})
        self.assertEqual(first["checks"]["header_isolation"]["covered_files"], 1)
        # Forced includes are dropped from a virtual unit, so the client shows
        # nothing about it; and a client that includes another header first
        # shows nothing about the first include of its own.
        forced = project.check(
            [project.command("client.cpp", "-include", "provider.hpp")],
            0,
            "--cache",
            str(project.path("cache-forced")),
        )
        self.assertEqual(forced["compilation"]["cache"]["headers"], {"reused": 0, "parsed": 1})
        project.write(
            "client.cpp",
            '#include "provider.hpp"\n#include "core.hpp"\n' + body,
        )
        later = project.check([command], 0, "--cache", str(project.path("cache-later")))
        self.assertEqual(later["compilation"]["cache"]["headers"], {"reused": 0, "parsed": 1})
        # What the proof changes is what is parsed, and nothing else in the report.
        del first["compilation"]["cache"], later["compilation"]["cache"]
        self.assertEqual(first, later)

    def test_client_include_order_masks_a_missing_dependency(self):
        project = self.project
        project.config(
            """
[checks.header_isolation]
[components.core]
headers = ["include/a.hpp", "include/b.hpp", "include/detail.hpp"]
sources = ["client.cpp"]
[components.provider]
headers = ["include/provider.hpp"]
"""
        )
        project.write(
            "include/provider.hpp", "#pragma once\nstruct Provider { int value; };\n"
        )
        project.write(
            "include/a.hpp",
            "#pragma once\ninline int read(const Provider &p) { return p.value; }\n",
        )
        project.write(
            "include/detail.hpp",
            "#pragma once\ninline int field(const Provider &p) { return p.value; }\n",
        )
        project.write("include/b.hpp", '#pragma once\n#include "detail.hpp"\n')
        project.write(
            "client.cpp",
            '#include "provider.hpp"\n#include "a.hpp"\n#include "b.hpp"\n'
            '#include "detail.hpp"\nint main() { return read(Provider{}) + field(Provider{}); }\n',
        )
        report = project.check([project.command("client.cpp")], 1)
        self.assertEqual(report["status"], "violations")
        self.assertTrue(report["checks"]["header_isolation"]["complete"])
        findings = {
            (
                Path(item["location"]["file"]).name,
                Path(item["evidence"][0]["header"]).name,
            ): item
            for item in report["findings"]
        }
        self.assertEqual(
            set(findings),
            {("a.hpp", "a.hpp"), ("detail.hpp", "b.hpp"), ("detail.hpp", "detail.hpp")},
        )
        (direct,) = [
            item
            for (where, header), item in findings.items()
            if where == header == "a.hpp"
        ]
        self.assertEqual(direct["rule"], "header_isolation")
        self.assertEqual(direct["sections"], ["2.6"])
        self.assertEqual(direct["component"], "core")
        self.assertEqual(direct["location"]["line"], 2)
        evidence = direct["evidence"][0]
        self.assertEqual(evidence["kind"], "include_order")
        self.assertIn(
            "unknown type name 'Provider'", evidence["diagnostics"][0]["message"]
        )
        self.assertEqual(
            evidence["diagnostics"][0]["location"]["file"], direct["location"]["file"]
        )
        self.assertEqual(
            evidence["include_chain"],
            [
                {
                    "kind": "virtual_translation_unit",
                    "target": project.path("include/a.hpp"),
                }
            ],
        )
        self.assertEqual(evidence["compile_entries"], [0])
        self.assertEqual(evidence["forced_includes"], [])
        (nested,) = [
            item for (where, header), item in findings.items() if header == "b.hpp"
        ]
        self.assertEqual(nested["location"]["file"], project.path("include/detail.hpp"))
        self.assertEqual(
            [
                {
                    key: hop[key]
                    for key in ("kind", "file", "line", "target")
                    if key in hop
                }
                for hop in nested["evidence"][0]["include_chain"]
            ],
            [
                {
                    "kind": "virtual_translation_unit",
                    "target": project.path("include/b.hpp"),
                },
                {
                    "file": project.path("include/b.hpp"),
                    "line": 2,
                    "target": project.path("include/detail.hpp"),
                },
            ],
        )

    def test_forced_include_masks_a_missing_dependency(self):
        project = self.project
        project.config(
            """
[checks.header_isolation]
[components.core]
headers = ["include/a.hpp", "include/b.hpp"]
sources = ["client.cpp"]
"""
        )
        project.write(
            "include/provider.hpp", "#pragma once\nstruct Provider { int value; };\n"
        )
        project.write("include/base.hpp", "#pragma once\nstruct Base { int base; };\n")
        project.write(
            "include/a.hpp",
            "#pragma once\ninline int read(const Provider &p) { return p.value; }\n",
        )
        project.write(
            "include/b.hpp", "#pragma once\nstruct Derived : public Base {};\n"
        )
        project.write(
            "client.cpp",
            '#include "base.hpp"\n#include "a.hpp"\n#include "b.hpp"\n'
            "int use = sizeof(Derived);\n",
        )
        forced = project.command("client.cpp", "-include", "provider.hpp")
        report = project.check([forced], 1)
        self.assertEqual(report["status"], "violations")
        findings = {
            Path(item["evidence"][0]["header"]).name: item
            for item in report["findings"]
        }
        (masked,) = [item for name, item in findings.items() if name == "a.hpp"]
        evidence = masked["evidence"]
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["kind"], "forced_include")
        self.assertEqual(
            evidence[0]["forced_includes"], [project.path("include/provider.hpp")]
        )
        self.assertIn(
            "unknown type name 'Provider'", evidence[0]["diagnostics"][0]["message"]
        )
        self.assertEqual(evidence[0]["compile_entries"], [0])
        self.assertIn("force-includes", masked["message"])
        (unexplained,) = [item for name, item in findings.items() if name == "b.hpp"]
        self.assertEqual(unexplained["evidence"][0]["kind"], "include_order")
        self.assertEqual(unexplained["evidence"][0]["forced_includes"], [])
        self.assertIn("before including it", unexplained["message"])

    def test_header_without_usable_context_is_not_covered(self):
        project = self.project
        project.config(
            """
[checks.header_isolation]
[components.core]
headers = ["include/used.hpp", "include/orphan.hpp", "include/pch.hpp"]
sources = ["client.cpp"]
"""
        )
        for name in ("used.hpp", "orphan.hpp", "pch.hpp"):
            project.write(f"include/{name}", "#pragma once\nstruct Used {};\n")
        project.write("client.cpp", '#include "used.hpp"\nUsed used;\n')
        project.write("pch_client.cpp", '#include "pch.hpp"\nUsed used;\n')
        unsupported = project.command(
            "pch_client.cpp", "-include-pch", "precompiled.h.pch"
        )
        report = project.check(
            [project.command("client.cpp"), unsupported, unsupported], 2
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            report["checks"]["header_isolation"],
            {
                "sections": ["2.6"],
                "components": ["core"],
                "expected_files": 3,
                "covered_files": 1,
                "complete": False,
            },
        )
        self.assertEqual(report["findings"], [])
        gaps = {
            Path(item["file"]).name: item
            for item in report["diagnostics"]
            if item["code"] == "no_compile_context"
        }
        self.assertEqual(set(gaps), {"orphan.hpp", "pch.hpp"})
        self.assertEqual(gaps["orphan.hpp"]["rule"], "header_isolation")
        self.assertIn("compile context", gaps["orphan.hpp"]["message"])
        self.assertTrue(
            any(
                item["code"] == "invalid_compile_entry" and item["entry"] in (1, 2)
                for item in report["diagnostics"]
            )
        )

    def test_readable_unobserved_header_has_rule_specific_coverage(self):
        project = self.project
        project.config(
            """
[checks.include_guards]
[checks.header_isolation]
[components.core]
headers = ["include/unused.hpp"]
sources = ["client.cpp"]
"""
        )
        project.write("include/unused.hpp", "#pragma once\n")
        project.write("client.cpp", "int main() { return 0; }\n")
        report = project.check([project.command("client.cpp")], 2)
        guard = report["checks"]["include_guards"]
        isolation = report["checks"]["header_isolation"]
        self.assertEqual(guard["expected_files"], 1)
        self.assertEqual(guard["covered_files"], 1)
        self.assertTrue(guard["complete"])
        self.assertEqual(isolation["expected_files"], 1)
        self.assertEqual(isolation["covered_files"], 0)
        self.assertFalse(isolation["complete"])
        self.assertEqual(
            [(item["rule"], item["code"]) for item in report["diagnostics"]],
            [("header_isolation", "no_compile_context")],
        )

    def test_fragments_are_exempt_by_default_but_still_participate(self):
        project = self.project
        project.config(
            """
[checks.header_isolation]
[checks.transitive_include]
components = ["core"]
[components.core]
headers = ["include/core.hpp", "include/core.inl"]
sources = ["client.cpp"]
[components.provider]
headers = ["include/provider.hpp"]
"""
        )
        project.write("include/provider.hpp", "#pragma once\nint provided();\n")
        project.write("include/bridge.hpp", '#pragma once\n#include "provider.hpp"\n')
        project.write(
            "include/core.hpp",
            '#pragma once\n#include "bridge.hpp"\n'
            "template <class T> T identity(T value) { return value; }\n",
        )
        project.write("include/core.inl", "inline int call() { return provided(); }\n")
        project.write(
            "client.cpp",
            '#include "core.hpp"\n#include "core.inl"\nint use = call();\n',
        )
        report = project.check([project.command("client.cpp")], 1)
        self.assertEqual(
            [
                (item["rule"], Path(item["location"]["file"]).name)
                for item in report["findings"]
            ],
            [("transitive_include", "core.inl")],
        )
        self.assertEqual(report["findings"][0]["evidence"][0]["symbol"], "provided")
        self.assertEqual(
            report["checks"]["header_isolation"],
            {
                "sections": ["2.6"],
                "components": ["core", "provider"],
                # core.hpp and provider.hpp; the .inl fragment is not expected.
                "expected_files": 2,
                "covered_files": 2,
                "complete": True,
            },
        )

    def test_header_kinds_override_the_suffix_default_per_file(self):
        project = self.project
        project.config(
            """
[checks.header_isolation]
[components.core]
headers = ["include/core.hpp", "include/core.inl", "include/detail.hpp", "include/extra.tpp"]
header_kinds = { "include/core.inl" = "standalone", "include/detail.hpp" = "fragment" }
sources = ["client.cpp"]
"""
        )
        project.write("include/provider.hpp", "#pragma once\nstruct Provider {};\n")
        project.write("include/core.hpp", "#pragma once\nstruct Core {};\n")
        project.write(
            "include/core.inl", "inline int call() { return sizeof(Provider); }\n"
        )
        project.write(
            "include/detail.hpp",
            "#pragma once\ninline int read() { return sizeof(Provider); }\n",
        )
        project.write("include/extra.tpp", "#pragma once\nProvider extra;\n")
        project.write(
            "client.cpp",
            '#include "core.hpp"\n#include "provider.hpp"\n#include "core.inl"\n'
            '#include "detail.hpp"\n#include "extra.tpp"\n'
            "int use = call() + read() + sizeof(extra);\n",
        )
        report = project.check([project.command("client.cpp")], 1)
        self.assertEqual(report["status"], "violations")
        self.assertEqual(
            report["checks"]["header_isolation"],
            {
                "sections": ["2.6"],
                "components": ["core"],
                "expected_files": 2,
                "covered_files": 2,
                "complete": True,
            },
        )
        self.assertEqual(
            [Path(item["evidence"][0]["header"]).name for item in report["findings"]],
            ["core.inl"],
        )
        self.assertEqual(report["findings"][0]["location"]["line"], 1)
        self.assertIn(
            "undeclared identifier 'Provider'",
            report["findings"][0]["evidence"][0]["diagnostics"][0]["message"],
        )

    def test_header_kinds_must_name_registered_headers_and_known_kinds(self):
        project = self.project
        project.write("include/core.hpp", "#pragma once\n")
        project.write("client.cpp", '#include "core.hpp"\n')
        for kinds, message in (
            ({"include/unknown.hpp": "standalone"}, "registered headers"),
            ({"client.cpp": "standalone"}, "registered headers"),
            ({"include/core.hpp": "header"}, '"standalone" or "fragment"'),
        ):
            sections = (
                "[checks.header_isolation]\n[components.core]\n"
                'headers = ["include/core.hpp"]\nsources = ["client.cpp"]\n'
                "header_kinds = { "
                + ", ".join(
                    f"{json.dumps(k)} = {json.dumps(v)}" for k, v in kinds.items()
                )
                + " }\n"
            )
            project.config(sections)
            with self.subTest(kinds=kinds):
                report = project.check([project.command("client.cpp")], 2)
                (error,) = [
                    item
                    for item in report["diagnostics"]
                    if item["code"] == "run_error"
                ]
                self.assertIn("components.core.header_kinds", error["message"])
                self.assertIn(message, error["message"])

    def test_each_compile_context_is_checked_and_attributed_to_its_entries(self):
        project = self.project
        project.config(
            """
[checks.header_isolation]
[components.core]
headers = ["include/limits.hpp"]
sources = ["plain.cpp", "forced.cpp", "clean.cpp"]
[components.provider]
headers = ["include/provider.hpp"]
"""
        )
        project.write(
            "include/provider.hpp",
            "#pragma once\n#define PROVIDER_LIMIT 7\nstruct Provider {};\n",
        )
        project.write(
            "include/limits.hpp",
            "#pragma once\ninline int limit() { return PROVIDER_LIMIT; }\n",
        )
        project.write("plain.cpp", '#include "provider.hpp"\n#include "limits.hpp"\n')
        project.write("forced.cpp", '#include "limits.hpp"\n')
        project.write("clean.cpp", '#include "limits.hpp"\n')
        report = project.check(
            [
                project.command("plain.cpp"),
                project.command("forced.cpp", "-imacros", "provider.hpp"),
                project.command("clean.cpp", "-DPROVIDER_LIMIT=9"),
            ],
            1,
        )
        (finding,) = report["findings"]
        self.assertEqual(
            finding["location"]["file"], project.path("include/limits.hpp")
        )
        evidence = {item["kind"]: item for item in finding["evidence"]}
        self.assertEqual(set(evidence), {"include_order", "forced_include"})
        self.assertEqual(evidence["include_order"]["compile_entries"], [0])
        self.assertEqual(evidence["include_order"]["forced_includes"], [])
        self.assertEqual(evidence["forced_include"]["compile_entries"], [1])
        self.assertEqual(
            evidence["forced_include"]["forced_includes"],
            [project.path("include/provider.hpp")],
        )
        for item in evidence.values():
            self.assertIn("PROVIDER_LIMIT", item["diagnostics"][0]["message"])
        self.assertEqual(
            report["checks"]["header_isolation"]["covered_files"],
            report["checks"]["header_isolation"]["expected_files"],
        )

    def test_c_headers_are_parsed_as_c_in_a_c_context(self):
        project = self.project
        project.config(
            """
[checks.header_isolation]
[components.core]
headers = ["include/types.h", "include/pointer.h"]
sources = ["main.c"]
"""
        )
        # Not size_t: Clang predefines it in C mode for the MSVC target.
        project.write("include/width.h", "typedef int width_t;\n")
        project.write("include/types.h", "width_t width;\n")
        project.write(
            "include/pointer.h",
            "#include <stddef.h>\ninline int *pointer(void *raw) { return raw; }\n",
        )
        project.write(
            "main.c",
            '#include <stddef.h>\n#include "width.h"\n#include "types.h"\n'
            '#include "pointer.h"\n',
        )
        report = project.check([project.command("main.c", driver="cc")], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["location"]["file"], project.path("include/types.h"))
        self.assertEqual(finding["location"]["line"], 1)
        self.assertIn(
            "unknown type name 'width_t'",
            finding["evidence"][0]["diagnostics"][0]["message"],
        )
        self.assertEqual(
            report["checks"]["header_isolation"]["covered_files"],
            report["checks"]["header_isolation"]["expected_files"],
        )


if __name__ == "__main__":
    unittest.main()
