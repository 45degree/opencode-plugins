from pathlib import Path
import tempfile
import unittest

import test_cli


class SourceLayoutTest(unittest.TestCase):
    # Borrow the temporary-project harness without inheriting its tests.
    setUp = test_cli.CLITest.setUp
    write = test_cli.CLITest.write
    config = test_cli.CLITest.config
    command = test_cli.CLITest.command
    check = test_cli.CLITest.check

    def packages(self):
        self.config(
            """
[checks.include_layout]
components = ["core"]
directories = true
duplicate = false
[components.core]
sources = ["core.cpp"]
package = "app"
[components.sibling]
headers = ["include/app/sib.hpp"]
package = "app"
[components.cousin]
headers = ["include/lib/lib.hpp"]
package = "lib"
[components.other]
headers = ["include/ext/a.hpp", "include/ext/z.hpp"]
package = "ext"
[packages.app]
group = "top"
[packages.lib]
group = "top"
[packages.ext]
group = "bottom"
[package_groups.top]
[package_groups.bottom]
"""
        )

    def test_include_layout_checks_groups_and_order_within_a_group(self):
        self.packages()
        for name in ("app/sib.hpp", "lib/lib.hpp", "ext/a.hpp", "ext/z.hpp"):
            self.write(f"include/{name}", "#pragma once\n")
        self.write(
            "core.cpp",
            "#include <vector>\n"
            "#include <ext/z.hpp>\n"
            "#include <ext/a.hpp>\n"
            "#include <lib/lib.hpp>\n"
            "#include <app/sib.hpp>\n",
        )
        report = self.check([self.command("core.cpp")], 1)
        self.assertEqual(report["status"], "violations")
        findings = report["findings"]
        self.assertEqual({item["rule"] for item in findings}, {"include_layout"})
        self.assertEqual([item["location"]["line"] for item in findings], [2, 3, 4, 5])
        self.assertIn("package group", findings[0]["message"])
        self.assertIn("alphabetical", findings[1]["message"])

    def test_include_layout_honours_project_style_and_covers_angle_and_directory(self):
        self.config(
            """
[checks.include_layout]
components = ["core"]
angle_brackets = false
directories = true
groups = ["standard", "external", "group", "package"]
[components.core]
sources = ["core.cpp"]
package = "app"
[components.sibling]
headers = ["include/app/sib.hpp"]
package = "app"
[components.cousin]
headers = ["include/lib/lib.hpp"]
package = "lib"
[components.other]
headers = ["include/ext/ext.hpp"]
package = "ext"
[packages.app]
group = "top"
[packages.lib]
group = "top"
[packages.ext]
group = "bottom"
[package_groups.top]
[package_groups.bottom]
"""
        )
        for name in ("app/sib.hpp", "lib/lib.hpp", "ext/ext.hpp"):
            self.write(f"include/{name}", "#pragma once\n")
        self.write(
            "core.cpp",
            "#include <vector>\n"
            '#include "ext/ext.hpp"\n'
            '#include "lib/lib.hpp"\n'
            '#include "app/sib.hpp"\n',
        )
        self.assertEqual(self.check([self.command("core.cpp")], 0)["findings"], [])

    def test_include_layout_checks_spelling_and_duplicate_directives(self):
        self.config(
            """
[checks.include_layout]
components = ["core"]
[components.core]
sources = ["core.cpp"]
package = "app"
[components.provider]
headers = ["include/provider.hpp", "include/deep/provider.hpp"]
package = "app"
[packages.app]
"""
        )
        self.write("include/provider.hpp", "#pragma once\n")
        self.write("include/deep/provider.hpp", "#pragma once\n")
        self.write(
            "core.cpp",
            '#include "provider.hpp"\n'
            "#include <deep/provider.hpp>\n"
            "#include <provider.hpp>\n"
            "#include <provider.hpp>\n",
        )
        report = self.check([self.command("core.cpp")], 1)
        findings = report["findings"]
        self.assertEqual(
            [(item["location"]["line"], item["message"]) for item in findings],
            [
                (1, "Include directives must use angle brackets."),
                (2, "Include directives must not contain directory names."),
                (3, "The header is directly included more than once in this file."),
            ],
        )

    def test_include_layout_disabled_reports_no_layout_checks(self):
        self.config(
            """
[checks.include_layout]
enabled = false
[checks.component_cycles]
components = ["core"]
[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp"]
"""
        )
        self.write("include/core.hpp", "#pragma once\n")
        self.write("core.cpp", '#include <vector>\n#include "core.hpp"\n')
        report = self.check([self.command("core.cpp")], 0)
        self.assertEqual(report["findings"], [])
        self.assertNotIn("include_layout", report["checks"])

    def test_include_layout_marks_unattributed_targets_as_coverage_gaps(self):
        self.config(
            """
[checks.include_layout]
components = ["core"]
[components.core]
sources = ["core.cpp"]
package = "app"
[components.helper]
headers = ["include/helper.hpp"]
[packages.app]
"""
        )
        self.write("include/helper.hpp", "#pragma once\n")
        self.write("core.cpp", "#include <helper.hpp>\n")
        report = self.check([self.command("core.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertFalse(report["checks"]["include_layout"]["complete"])
        self.assertTrue(
            any(
                item["code"] == "unattributed_include" for item in report["diagnostics"]
            )
        )
        self.assertEqual(report["findings"], [])

    def test_include_layout_reports_unobserved_conditional_includes(self):
        self.config(
            """
[checks.include_layout]
components = ["core"]
[components.core]
headers = ["include/core.hpp"]
sources = ["main.cpp"]
"""
        )
        self.write(
            "include/core.hpp",
            "#pragma once\n#ifdef NEVER\n#include <vector>\n#endif\n",
        )
        self.write("main.cpp", "#include <core.hpp>\n")
        report = self.check([self.command("main.cpp")], 2)
        self.assertFalse(report["checks"]["include_layout"]["complete"])
        self.assertTrue(
            any(item["code"] == "unobserved_include" for item in report["diagnostics"])
        )
        self.assertEqual(report["findings"], [])

    def test_mutually_exclusive_branches_are_checked_per_context(self):
        self.config(
            """
[checks.include_layout]
components = ["core"]
directories = true
[components.core]
headers = ["include/core.hpp"]
sources = ["main.cpp"]
package = "app"
[components.other]
headers = ["include/ext/ext.hpp"]
package = "ext"
[packages.app]
[packages.ext]
"""
        )
        self.write("include/ext/ext.hpp", "#pragma once\n")
        self.write(
            "include/core.hpp",
            "#pragma once\n"
            "#ifdef FIRST\n"
            "#include <vector>\n"
            "#include <ext/ext.hpp>\n"
            "#else\n"
            "#include <ext/ext.hpp>\n"
            "#include <vector>\n"
            "#endif\n",
        )
        self.write("main.cpp", "#include <core.hpp>\n")
        report = self.check(
            [self.command("main.cpp", "-DFIRST"), self.command("main.cpp")], 1
        )
        (finding,) = report["findings"]
        self.assertEqual(finding["location"]["line"], 4)
        self.assertEqual(finding["evidence"][0]["compile_entries"], [0])
        self.assertTrue(report["checks"]["include_layout"]["complete"])

    def test_source_layout_checks_using_scope_class_definitions_and_free_functions(
        self,
    ):
        self.config(
            """
[checks.source_layout]
components = ["core"]
declaration_order = false
[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp"]
"""
        )
        self.write(
            "include/core.hpp",
            "#pragma once\n"
            "namespace app {\n"
            "using Count = int;\n"
            "class Thing {\n"
            "public:\n"
            "    void inside() {}\n"
            "    void outside();\n"
            "};\n"
            "inline void helper() {}\n"
            "void free();\n"
            "}\n",
        )
        self.write(
            "core.cpp",
            '#include "core.hpp"\n'
            "using namespace app;\n"
            "using app::free;\n"
            "namespace app {\n"
            "void Thing::outside() {}\n"
            "void free() {}\n"
            "}\n"
            "int main() { using namespace app; return 0; }\n",
        )
        report = self.check([self.command("core.cpp")], 1)
        findings = report["findings"]
        self.assertEqual({item["rule"] for item in findings}, {"source_layout"})
        located = {
            (Path(item["location"]["file"]).name, item["location"]["line"])
            for item in findings
        }
        self.assertEqual(
            located,
            {
                ("core.hpp", 6),
                ("core.hpp", 9),
                ("core.cpp", 2),
                ("core.cpp", 3),
                ("core.cpp", 6),
            },
        )
        self.assertFalse(any("using Count" in str(item) for item in findings))

    def test_source_layout_checks_definition_order_against_the_header(self):
        self.config(
            """
[checks.source_layout]
components = ["core"]
using_outside_function = false
class_inline_definitions = false
qualified_free_definitions = false
[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp"]
"""
        )
        self.write(
            "include/core.hpp",
            "#pragma once\nnamespace app {\nvoid second();\nvoid first();\n}\n",
        )
        self.write(
            "core.cpp",
            '#include "core.hpp"\nnamespace app {\n'
            "void first() {}\nvoid second() {}\n}\n",
        )
        report = self.check([self.command("core.cpp")], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], "source_layout")
        self.assertEqual(finding["location"]["line"], 4)
        self.assertIn("declaration", finding["message"])
        self.write(
            "core.cpp",
            '#include "core.hpp"\nnamespace app {\n'
            "void second() {}\nvoid first() {}\n}\n",
        )
        self.assertEqual(self.check([self.command("core.cpp")], 0)["findings"], [])

    def test_source_layout_reports_sources_without_a_header_pair(self):
        self.config(
            """
[checks.source_layout]
components = ["core"]
using_outside_function = false
class_inline_definitions = false
qualified_free_definitions = false
[components.core]
headers = ["include/a.hpp", "include/b.hpp"]
sources = ["core.cpp"]
"""
        )
        self.write("include/a.hpp", "#pragma once\nvoid a();\n")
        self.write("include/b.hpp", "#pragma once\nvoid b();\n")
        self.write("core.cpp", '#include "a.hpp"\nvoid a() {}\n')
        report = self.check([self.command("core.cpp")], 2)
        self.assertFalse(report["checks"]["source_layout"]["complete"])
        self.assertTrue(
            any(item["code"] == "unpaired_source" for item in report["diagnostics"])
        )
        self.assertEqual(report["findings"], [])

    def test_system_headers_are_separate_from_external_libraries(self):
        self.config(
            """
[checks.include_layout]
components = ["core"]
[components.core]
sources = ["core.cpp"]
"""
        )
        outside = tempfile.TemporaryDirectory(prefix="cpp architecture vendor ")
        self.addCleanup(outside.cleanup)
        (Path(outside.name) / "vendor_api.hpp").write_text(
            "#pragma once\n", encoding="utf-8"
        )
        self.write("core.cpp", "#include <vendor_api.hpp>\n#include <vector>\n")
        report = self.check([self.command("core.cpp", "-isystem", outside.name)], 0)
        self.assertEqual(report["findings"], [])
        self.assertTrue(report["checks"]["include_layout"]["complete"])

    def test_unregistered_non_system_header_is_a_coverage_gap(self):
        self.config(
            """
[checks.include_layout]
components = ["core"]
[components.core]
sources = ["core.cpp"]
"""
        )
        outside = tempfile.TemporaryDirectory(prefix="cpp architecture outside ")
        self.addCleanup(outside.cleanup)
        (Path(outside.name) / "outside_api.hpp").write_text(
            "#pragma once\n", encoding="utf-8"
        )
        self.write("core.cpp", "#include <outside_api.hpp>\n")
        report = self.check([self.command("core.cpp", "-I", outside.name)], 2)
        self.assertFalse(report["checks"]["include_layout"]["complete"])
        self.assertTrue(
            any(
                item["code"] == "unattributed_include" for item in report["diagnostics"]
            )
        )
        self.assertEqual(report["findings"], [])

    def test_include_scan_ignores_directives_inside_raw_strings(self):
        self.config(
            """
[checks.include_layout]
components = ["core"]
[components.core]
sources = ["core.cpp"]
"""
        )
        self.write(
            "core.cpp",
            'const char *text = R"(\n#include <vector>\n)";\n',
        )
        report = self.check([self.command("core.cpp")], 0)
        self.assertEqual(report["findings"], [])
        self.assertTrue(report["checks"]["include_layout"]["complete"])


if __name__ == "__main__":
    unittest.main()
