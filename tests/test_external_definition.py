from pathlib import Path
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


RULE = "external_definition_declared"


class ExternalDefinitionTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def test_undeclared_external_definition_is_reported_with_evidence(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
"""
        )
        project.write("include/widget.hpp", "#pragma once\nvoid published();\n")
        project.write(
            "widget.cpp",
            '#include "widget.hpp"\nvoid published() {}\nvoid helper() {}\n',
        )
        report = project.check([project.command("widget.cpp")], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], RULE)
        self.assertEqual(finding["sections"], ["1.6.2"])
        self.assertEqual(finding["component"], "widget")
        self.assertEqual(
            Path(finding["location"]["file"]).name, "widget.cpp"
        )
        self.assertEqual(finding["location"]["line"], 3)
        evidence = finding["evidence"][0]
        self.assertEqual(evidence["symbol"], "helper")
        self.assertEqual(evidence["compile_entries"], [0])
        self.assertEqual(
            evidence["headers_examined"],
            [
                {
                    "file": str(project.root / "include/widget.hpp"),
                    "included": True,
                    "before_definition": True,
                }
            ],
        )
        self.assertEqual(report["checks"][RULE]["complete"], True)
        self.assertEqual(report["status"], "violations")

    def test_any_owned_header_counts_but_foreign_or_late_declarations_do_not(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.other]
headers = ["include/other.hpp"]
[components.widget]
headers = ["include/widget.hpp", "include/widget_extra.hpp"]
sources = ["extra.cpp", "foreign.cpp", "late.cpp"]
"""
        )
        project.write("include/widget.hpp", "#pragma once\nvoid late();\n")
        project.write("include/widget_extra.hpp", "#pragma once\nvoid extra();\n")
        project.write("include/other.hpp", "#pragma once\nvoid theirs();\n")
        project.write("extra.cpp", '#include "widget_extra.hpp"\nvoid extra() {}\n')
        project.write("foreign.cpp", '#include "other.hpp"\nvoid theirs() {}\n')
        project.write("late.cpp", 'void late() {}\n#include "widget.hpp"\n')
        report = project.check(
            [project.command("extra.cpp"), project.command("foreign.cpp"), project.command("late.cpp")],
            1,
        )
        findings = {item["evidence"][0]["symbol"]: item for item in report["findings"]}
        self.assertEqual(set(findings), {"theirs", "late"})
        foreign = findings["theirs"]["evidence"][0]
        self.assertEqual(
            foreign["declarations"],
            [
                {
                    "location": {
                        "file": str(project.root / "include/other.hpp"),
                        "line": 2,
                        "column": 6,
                        "offset": 18,
                    },
                    "role": "header",
                    "component": "other",
                    "before_definition": True,
                }
            ],
        )
        late = findings["late"]["evidence"][0]
        self.assertEqual(late["declarations"][0]["component"], "widget")
        self.assertFalse(late["declarations"][0]["before_definition"])
        self.assertEqual(
            late["headers_examined"],
            [
                {
                    "file": str(project.root / "include/widget.hpp"),
                    "included": True,
                    "before_definition": False,
                },
                {
                    "file": str(project.root / "include/widget_extra.hpp"),
                    "included": False,
                    "before_definition": False,
                },
            ],
        )
        self.assertEqual(
            [item["evidence"][0]["compile_entries"] for item in report["findings"]],
            [[1], [2]],
        )

    def test_definitions_match_declarations_by_full_identity(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
"""
        )
        project.write(
            "include/widget.hpp",
            "#pragma once\n"
            "namespace api { void f(int); int f(double); }\n"
            "extern int counter;\n"
            "extern \"C\" { void c_block(int); }\n",
        )
        project.write(
            "widget.cpp",
            '#include "widget.hpp"\n'
            "namespace api { void f(int) {} int f(double) { return 0; } void f(const char *) {} }\n"
            "int counter = 0;\n"
            "double other_counter = 0.0;\n"
            "extern \"C\" void c_block(int) {}\n"
            'extern "C" void c_only() {}\n',
        )
        report = project.check([project.command("widget.cpp")], 1)
        found = [
            (item["evidence"][0]["symbol"], item["location"]["line"], item["evidence"][0]["type"])
            for item in report["findings"]
        ]
        self.assertEqual(
            found,
            [
                ("api::f", 2, "void (const char *)"),
                ("other_counter", 4, "double"),
                ("c_only", 6, "void ()"),
            ],
        )
        self.assertEqual(report["findings"][0]["evidence"][0]["entity"], "c:@N@api@F@f#*1C#")
        self.assertEqual(report["findings"][2]["evidence"][0]["linkage_spec"], "C")
        self.assertIsNone(report["findings"][1]["evidence"][0]["linkage_spec"])

    def test_internal_linkage_and_program_entry_are_exempt(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
"""
        )
        project.write("include/widget.hpp", "#pragma once\nint run();\n")
        project.write(
            "widget.cpp",
            '#include "widget.hpp"\n'
            "namespace { int hidden_var; void hidden_fn() {} struct Hidden { void m(); }; }\n"
            "void Hidden::m() {}\n"
            "static int file_static;\n"
            "static void file_static_fn() {}\n"
            "const int file_const = 1;\n"
            "constexpr int file_constexpr = 2;\n"
            "auto lambda_var = []() {};\n"
            "namespace ns { static int ns_static; }\n"
            "typedef int LocalTypedef;\n"
            "using LocalAlias = int;\n"
            "int run() { return 0; }\n"
            "int main(int argc, char **argv) { return argc; }\n",
        )
        report = project.check([project.command("widget.cpp")], 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["status"], "passed")

    def test_members_follow_the_fate_of_their_class(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
"""
        )
        project.write(
            "include/widget.hpp",
            "#pragma once\n"
            "class Plain {\n"
            "public:\n"
            "  Plain();\n"
            "  ~Plain();\n"
            "  void pm();\n"
            "  operator int() const;\n"
            "  template <class T> void tm(T);\n"
            "  static int sm;\n"
            "  static const int scm = 3;\n"
            "private:\n"
            "  int field;\n"
            "};\n",
        )
        project.write(
            "widget.cpp",
            '#include "widget.hpp"\n'
            "Plain::Plain() : field(0) {}\n"
            "Plain::~Plain() {}\n"
            "void Plain::pm() {}\n"
            "Plain::operator int() const { return field; }\n"
            "template <class T> void Plain::tm(T) {}\n"
            "int Plain::sm = 0;\n"
            "const int Plain::scm;\n"
            "class Local {\n"
            "public:\n"
            "  void m();\n"
            "  Local();\n"
            "  static int lm;\n"
            "};\n"
            "void Local::m() {}\n"
            "Local::Local() {}\n"
            "int Local::lm = 0;\n"
            "struct Host {\n"
            "  friend int hidden_friend(Host) { return 1; }\n"
            "};\n"
            "struct Outer {\n"
            "  struct Inner {\n"
            "    void im();\n"
            "  };\n"
            "  enum Kind { A, B };\n"
            "};\n"
            "void Outer::Inner::im() {}\n"
            "enum Color { Red, Green };\n",
        )
        report = project.check([project.command("widget.cpp")], 1)
        self.assertEqual(
            [
                (
                    item["evidence"][0]["symbol"],
                    item["location"]["line"],
                    item["evidence"][0]["kind"],
                )
                for item in report["findings"]
            ],
            [
                ("Local", 9, "CLASS_DECL"),
                ("Host", 18, "STRUCT_DECL"),
                ("Outer", 21, "STRUCT_DECL"),
                ("Color", 28, "ENUM_DECL"),
            ],
        )

    def test_template_definitions_follow_their_declarations(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
"""
        )
        project.write(
            "include/widget.hpp",
            "#pragma once\n"
            "namespace api {\n"
            "template <class T> T tfunc(T);\n"
            "template <class T> struct TClass {\n"
            "  void m();\n"
            "};\n"
            "template <class T> struct Part;\n"
            "template <class T> struct Part<T *> {\n"
            "  void pm();\n"
            "};\n"
            "template <class T> extern T vtemp;\n"
            "template <> int vtemp<int>;\n"
            "template <class T> struct Inst {\n"
            "  void im();\n"
            "};\n"
            "template <class T> struct Declared;\n"
            "template <> struct Declared<bool> {\n"
            "  void dm();\n"
            "};\n"
            "}  // namespace api\n",
        )
        project.write(
            "widget.cpp",
            '#include "widget.hpp"\n'
            "template <class U> U api::tfunc(U value) { return value; }\n"
            "template <class T> void api::TClass<T>::m() {}\n"
            "template <class T> void api::Part<T *>::pm() {}\n"
            "template <class T> T api::vtemp;\n"
            "template <> int api::vtemp<bool>;\n"
            "template struct api::Inst<double>;\n"
            "extern template struct api::Inst<char>;\n"
            "void api::Declared<bool>::dm() {}\n"
            "template <> struct api::TClass<long> {\n"
            "  void lm();\n"
            "};\n"
            "void api::TClass<long>::lm() {}\n"
            "template <class T> struct LocalTemplate {\n"
            "  void m();\n"
            "};\n"
            "template <class T> void LocalTemplate<T>::m() {}\n",
        )
        report = project.check([project.command("widget.cpp")], 1)
        self.assertEqual(
            [
                (
                    item["evidence"][0]["symbol"],
                    item["location"]["line"],
                    item["evidence"][0]["kind"],
                )
                for item in report["findings"]
            ],
            [
                ("api::vtemp<bool>", 6, "UNEXPOSED_DECL"),
                ("api::TClass<long>", 10, "STRUCT_DECL"),
                ("LocalTemplate", 14, "CLASS_TEMPLATE"),
            ],
        )
        self.assertEqual(report["diagnostics"], [])

    def test_private_naming_convention_exempts_entities_and_their_members(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
private_patterns = ["widget::*_"]
"""
        )
        project.write("include/widget.hpp", "#pragma once\nnamespace widget { void visible(); }\n")
        project.write(
            "widget.cpp",
            '#include "widget.hpp"\n'
            "namespace widget {\n"
            "void helper_() {}\n"
            "class Guard_ {\n"
            "public:\n"
            "  void m();\n"
            "  Guard_();\n"
            "};\n"
            "void Guard_::m() {}\n"
            "Guard_::Guard_() {}\n"
            "struct Outer_ {\n"
            "  struct Inner {\n"
            "    void im();\n"
            "  };\n"
            "};\n"
            "void Outer_::Inner::im() {}\n"
            "void visible() {}\n"
            "void visible_helper() {}\n"
            "}  // namespace widget\n"
            "void outside_() {}\n",
        )
        report = project.check([project.command("widget.cpp")], 1)
        self.assertEqual(
            [
                (item["evidence"][0]["symbol"], item["location"]["line"])
                for item in report["findings"]
            ],
            [("widget::visible_helper", 18), ("outside_", 20)],
        )
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
private_patterns = ["*_"]
"""
        )
        report = project.check([project.command("widget.cpp")], 1)
        self.assertEqual(
            [item["evidence"][0]["symbol"] for item in report["findings"]],
            ["widget::visible_helper"],
        )

    def test_private_patterns_must_be_nonempty_strings(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
private_patterns = ["*_", ""]
"""
        )
        project.write("include/widget.hpp", "#pragma once\n")
        project.write("widget.cpp", '#include "widget.hpp"\n')
        report = project.check([project.command("widget.cpp")], 2)
        self.assertEqual(report["status"], "error")
        (diagnostic,) = report["diagnostics"]
        self.assertEqual(diagnostic["code"], "run_error")
        self.assertIn("private_patterns", diagnostic["message"])

    def test_declaration_under_another_configuration_does_not_substitute(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
"""
        )
        project.write(
            "include/widget.hpp", "#pragma once\n#ifdef FEATURE\nvoid conditional();\n#endif\n"
        )
        project.write("widget.cpp", '#include "widget.hpp"\nvoid conditional() {}\n')
        featured = project.command("widget.cpp", "-DFEATURE")
        plain = project.command("widget.cpp")
        report = project.check([featured, plain], 1)
        self.assertEqual(report, project.check([featured, plain], 1))
        (finding,) = report["findings"]
        self.assertEqual(finding["evidence"][0]["compile_entries"], [1])
        self.assertEqual(finding["evidence"][0]["declarations"], [])
        self.assertEqual(report["translation_units"]["analyzed"], 2)
        self.assertEqual(project.check([featured], 0)["findings"], [])

    def test_source_without_compile_command_leaves_coverage_incomplete(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["compiled.cpp", "uncompiled.cpp"]
"""
        )
        project.write("include/widget.hpp", "#pragma once\n")
        project.write("compiled.cpp", '#include "widget.hpp"\nvoid helper() {}\n')
        project.write("uncompiled.cpp", '#include "widget.hpp"\n')
        report = project.check([project.command("compiled.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual([item["evidence"][0]["symbol"] for item in report["findings"]], ["helper"])
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["1.6.2"],
                "components": ["widget"],
                "expected_files": 2,
                "covered_files": 1,
                "complete": False,
            },
        )
        self.assertEqual(
            [
                (item["code"], item["rule"], Path(item["file"]).name)
                for item in report["diagnostics"]
            ],
            [("source_not_analyzed", RULE, "uncompiled.cpp")],
        )

    def test_rule_runs_only_when_enabled(self):
        project = self.project
        sections = """
[checks.own_header_first]
[checks.external_definition_declared]
enabled = false
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
"""
        project.config(sections)
        project.write("include/widget.hpp", "#pragma once\n")
        project.write("widget.cpp", '#include "widget.hpp"\nvoid helper() {}\n')
        report = project.check([project.command("widget.cpp")], 0)
        self.assertEqual(report["status"], "passed")
        self.assertNotIn(RULE, report["checks"])

    def test_definitions_are_judged_for_the_component_owning_their_file(self):
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
[components.other]
headers = ["include/other.hpp"]
sources = ["other.cpp"]
"""
        )
        project.write("include/widget.hpp", "#pragma once\nvoid widget_api();\n")
        project.write("include/other.hpp", "#pragma once\nvoid other_api();\n")
        project.write(
            "widget.cpp",
            '#include "widget.hpp"\nvoid widget_api() {}\nvoid widget_helper() {}\n',
        )
        project.write(
            "other.cpp",
            '#include "other.hpp"\nvoid other_api() {}\nvoid other_helper() {}\n',
        )
        project.write("unity.cpp", '#include "other.cpp"\n#include "widget.cpp"\n')
        report = project.check([project.command("unity.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            [
                (
                    item["component"],
                    item["evidence"][0]["symbol"],
                    Path(item["location"]["file"]).name,
                    item["evidence"][0]["compile_entries"],
                )
                for item in report["findings"]
            ],
            [
                ("other", "other_helper", "other.cpp", [0]),
                ("widget", "widget_helper", "widget.cpp", [0]),
            ],
        )
        self.assertEqual(
            sorted(Path(item["file"]).name for item in report["diagnostics"]),
            ["other.cpp", "widget.cpp"],
        )


if __name__ == "__main__":
    unittest.main()
