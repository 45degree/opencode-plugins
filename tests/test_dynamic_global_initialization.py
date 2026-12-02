from pathlib import Path
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project

RULE = "dynamic_global_initialization"


class DynamicGlobalInitializationTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def enable(self, sections):
        self.project.config(f"[checks.{RULE}]\n" + sections)

    def findings(self, report):
        return {
            (Path(item["location"]["file"]).name, item["location"]["line"]): item
            for item in report["findings"]
        }

    def test_runtime_initialization_is_reported_with_evidence(self):
        project = self.project
        self.enable(
            'components = ["core"]\n'
            '[components.core]\nsources = ["core.cpp"]\n'
            '[components.other]\nsources = ["other.cpp"]\n'
        )
        project.write(
            "core.cpp",
            "int compute();\n"
            "int counter = compute();\n"
            "namespace cfg { int setting = compute(); }\n"
            "thread_local int per_thread = compute();\n",
        )
        project.write("other.cpp", "int compute();\nint other_value = compute();\n")
        report = project.check(
            [project.command("core.cpp"), project.command("other.cpp")], 1
        )
        findings = self.findings(report)
        self.assertEqual(
            {key: item["evidence"][0]["object"] for key, item in findings.items()},
            {("core.cpp", 2): "counter", ("core.cpp", 3): "cfg::setting"},
        )
        # Thread storage duration is not a file-scope static object.
        self.assertNotIn(("core.cpp", 4), findings)
        counter = findings["core.cpp", 2]
        self.assertEqual(counter["rule"], RULE)
        self.assertEqual(counter["sections"], ["2.6"])
        self.assertEqual(counter["component"], "core")
        self.assertEqual(counter["location"]["column"], 5)
        self.assertEqual(
            counter["evidence"],
            [
                {
                    "object": "counter",
                    "scope": "file",
                    "thread_local": False,
                    "global_constructor": ("declaration requires a global constructor"),
                    "global_destructor": None,
                    "runtime_constructor": None,
                    "compile_entries": [0],
                }
            ],
        )
        self.assertFalse(counter["evidence"][0]["thread_local"])
        self.assertEqual(findings["core.cpp", 3]["evidence"][0]["scope"], "namespace")
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["2.6"],
                "components": ["core"],
                "expected_files": 1,
                "covered_files": 1,
                "complete": True,
            },
        )

    def test_constant_initialization_is_not_reported(self):
        project = self.project
        self.enable('[components.core]\nsources = ["core.cpp"]\n')
        project.write(
            "core.cpp",
            "int compute();\n"
            "constexpr int add(int a, int b) { return a + b; }\n"
            "struct Point {\n"
            "  int x, y;\n"
            "  constexpr Point(int a, int b) : x(a), y(b) {}\n"
            "};\n"
            "int zero = 0;\n"
            "const double ratio = 1.5;\n"
            "constexpr Point origin{1, 2};\n"
            "const Point moved{add(1, 1), 2};\n"
            "int folded = add(1, 2);\n"
            "int primes[] = {2, 3, 5};\n"
            "Point corners[] = {{1, 2}, {3, 4}};\n"
            "static int internal = 7;\n"
            "constinit const Point fixed{1, 2};\n",
        )
        report = project.check([project.command("core.cpp")], 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["2.6"],
                "components": ["core"],
                "expected_files": 1,
                "covered_files": 1,
                "complete": True,
            },
        )

    def test_destructor_only_objects_are_classified_or_flagged(self):
        project = self.project
        self.enable('[components.core]\nsources = ["core.cpp"]\n')
        project.write(
            "core.cpp",
            "int compute();\n"
            "struct Watch { int value; ~Watch(); };\n"
            "struct Clock {\n"
            "  constexpr Clock() : v(0) {}\n"
            "  ~Clock();\n"
            "  int v;\n"
            "};\n"
            "struct Registry { Registry(); ~Registry(); };\n"
            "const Watch w{1};\n"
            "const Clock c{};\n"
            "constinit const Watch frozen{1};\n"
            "Registry r;\n"
            "Registry& registry() { static Registry local; return local; }\n",
        )
        report = project.check([project.command("core.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        findings = self.findings(report)
        self.assertEqual(set(findings), {("core.cpp", 12)})
        evidence = findings["core.cpp", 12]["evidence"][0]
        self.assertEqual(evidence["object"], "r")
        self.assertIsNone(evidence["global_constructor"])
        self.assertEqual(
            evidence["global_destructor"],
            "declaration requires a global destructor",
        )
        self.assertEqual(evidence["runtime_constructor"], "Registry::Registry")
        self.assertEqual(
            [
                (Path(item["file"]).name, item["line"], item["object"])
                for item in report["diagnostics"]
                if item["code"] == "initialization_undetermined"
            ],
            [("core.cpp", 9, "w"), ("core.cpp", 10, "c")],
        )
        self.assertFalse(
            [
                item
                for item in report["diagnostics"]
                if item["code"] == "clang_diagnostic"
            ]
        )
        self.assertFalse(report["checks"][RULE]["complete"])
        self.assertEqual(report["checks"][RULE]["covered_files"], 1)

    def test_function_local_statics_are_not_applicable(self):
        project = self.project
        self.enable('[components.core]\nsources = ["core.cpp"]\n')
        project.write(
            "core.cpp",
            "int compute();\n"
            "struct Registry { Registry(); ~Registry(); };\n"
            "int& counter() { static int value = compute(); return value; }\n"
            "Registry& registry() { static Registry instance; return instance; }\n"
            "Registry& thread_state() {\n"
            "  static thread_local Registry local;\n"
            "  return local;\n"
            "}\n",
        )
        report = project.check([project.command("core.cpp")], 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(report["checks"][RULE]["covered_files"], 1)
        self.assertTrue(report["checks"][RULE]["complete"])

    def test_static_data_members_and_converting_initializers_are_reported(self):
        project = self.project
        self.enable('[components.core]\nsources = ["core.cpp"]\n')
        project.write(
            "core.cpp",
            "struct Registry { Registry(); ~Registry(); };\n"
            "struct Service { Service(int); ~Service(); };\n"
            "struct Holder { static Registry instance; };\n"
            "Registry Holder::instance;\n"
            "Service service = 1;\n"
            "Registry copy = Registry();\n",
        )
        report = project.check([project.command("core.cpp")], 1)
        self.assertEqual(
            {
                (Path(item["location"]["file"]).name, item["location"]["line"]): (
                    item["evidence"][0]["object"],
                    item["evidence"][0]["scope"],
                    item["evidence"][0]["runtime_constructor"],
                )
                for item in report["findings"]
            },
            {
                ("core.cpp", 4): (
                    "Holder::instance",
                    "static_member",
                    "Registry::Registry",
                ),
                ("core.cpp", 5): ("service", "file", "Service::Service"),
                ("core.cpp", 6): ("copy", "file", "Registry::Registry"),
            },
        )
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(report["status"], "violations")

    def test_warning_suppression_records_coverage_gaps(self):
        project = self.project
        self.enable(
            "[components.core]\n"
            'headers = ["include/core.hpp"]\n'
            'sources = ["core.cpp"]\n'
        )
        project.write(
            "include/core.hpp",
            "#pragma once\nint compute();\ninline int shared = compute();\n",
        )
        project.write("core.cpp", '#include "core.hpp"\nint counter = compute();\n')
        for flag in ("-w", "--no-warnings"):
            report = project.check([project.command("core.cpp", flag)], 2)
            self.assertEqual(report["status"], "incomplete")
            self.assertEqual(report["findings"], [])
            self.assertEqual(
                [
                    (item["code"], Path(item["file"]).name, item["message"])
                    for item in report["diagnostics"]
                    if item["rule"] == RULE
                ],
                [
                    (
                        "warnings_suppressed",
                        "core.cpp",
                        "The compile entry suppresses warnings, so runtime "
                        "initialization of file- and namespace-scope objects "
                        "cannot be diagnosed.",
                    ),
                    (
                        "warnings_suppressed",
                        "core.hpp",
                        "The compile entry suppresses warnings, so runtime "
                        "initialization of file- and namespace-scope objects "
                        "cannot be diagnosed.",
                    ),
                ],
            )
            self.assertEqual(
                report["checks"][RULE],
                {
                    "sections": ["2.6"],
                    "components": ["core"],
                    "expected_files": 2,
                    "covered_files": 0,
                    "complete": False,
                },
            )

    def test_class_members_and_thread_locals_are_out_of_scope(self):
        project = self.project
        self.enable('[components.core]\nsources = ["core.cpp"]\n')
        project.write(
            "core.cpp",
            "int compute();\n"
            "struct Registry { Registry(); ~Registry(); };\n"
            "struct Holder {\n"
            "  static inline int count = compute();\n"
            "  static inline Registry instance{};\n"
            "  static thread_local Registry per_thread;\n"
            "};\n"
            "thread_local Registry Holder::per_thread;\n"
            "thread_local int tls_counter = compute();\n"
            "thread_local Registry tls_object;\n"
            "Registry& registry() { static Registry local; return local; }\n",
        )
        report = project.check([project.command("core.cpp")], 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        coverage = report["checks"][RULE]
        self.assertEqual(coverage["covered_files"], coverage["expected_files"])
        self.assertTrue(report["checks"][RULE]["complete"])

    def test_unpopped_pragma_suppression_records_coverage_gaps(self):
        project = self.project
        self.enable(
            "[components.core]\n"
            'headers = ["include/core.hpp"]\n'
            'sources = ["core.cpp", "other.cpp"]\n'
        )
        project.write(
            "include/core.hpp",
            "#pragma once\n"
            "int compute();\n"
            '#pragma clang diagnostic ignored "-Wglobal-constructors"\n'
            "inline int hidden_shared = compute();\n",
        )
        project.write("core.cpp", '#include "core.hpp"\nint own = compute();\n')
        project.write("other.cpp", '#include "core.hpp"\nint other = compute();\n')
        report = project.check(
            [project.command("core.cpp"), project.command("other.cpp")], 2
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        suppressed = [
            item
            for item in report["diagnostics"]
            if item["code"] == "diagnostic_suppressed"
        ]
        self.assertEqual(
            [
                (
                    Path(item["file"]).name,
                    item["line"],
                    item["compile_entries"],
                    sorted(Path(path).name for path in item["affects"]),
                )
                for item in suppressed
                if "line" in item
            ],
            [
                (
                    "core.hpp",
                    3,
                    [0, 1],
                    ["core.cpp", "core.hpp", "other.cpp"],
                )
            ],
        )
        self.assertEqual(
            sorted(
                Path(item["file"]).name for item in suppressed if "line" not in item
            ),
            ["core.cpp", "core.hpp", "other.cpp"],
        )
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["2.6"],
                "components": ["core"],
                "expected_files": 3,
                "covered_files": 0,
                "complete": False,
            },
        )

    def test_pragma_window_unverifies_its_file_and_what_it_includes(self):
        project = self.project
        self.enable(
            "[components.core]\n"
            'headers = ["include/core.hpp", "include/inner.hpp"]\n'
            'sources = ["core.cpp"]\n'
        )
        project.write(
            "include/inner.hpp", "#pragma once\ninline int inner = compute();\n"
        )
        project.write(
            "include/core.hpp",
            "#pragma once\n"
            "int compute();\n"
            "#pragma clang diagnostic push\n"
            '#pragma clang diagnostic ignored "-Wglobal-constructors"\n'
            "inline int hidden_shared = compute();\n"
            '#include "inner.hpp"\n'
            "#pragma clang diagnostic pop\n"
            "inline int visible_shared = compute();\n",
        )
        project.write("core.cpp", '#include "core.hpp"\nint own = compute();\n')
        report = project.check([project.command("core.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            [
                (Path(item["location"]["file"]).name, item["location"]["line"])
                for item in report["findings"]
            ],
            [("core.cpp", 2), ("core.hpp", 8)],
        )
        suppressed = [
            item
            for item in report["diagnostics"]
            if item["code"] == "diagnostic_suppressed"
        ]
        self.assertEqual(
            [
                (Path(item["file"]).name, item["line"], item["compile_entries"])
                for item in suppressed
                if "line" in item
            ],
            [("core.hpp", 4, [0])],
        )
        self.assertEqual(
            sorted(
                Path(item["file"]).name for item in suppressed if "line" not in item
            ),
            ["core.hpp", "inner.hpp"],
        )
        coverage = report["checks"][RULE]
        self.assertEqual(coverage["expected_files"], 3)
        self.assertEqual(coverage["covered_files"], 1)

    def test_inactive_or_reenabling_pragma_text_does_not_unverify(self):
        project = self.project
        self.enable('[components.core]\nsources = ["core.cpp"]\n')
        project.write(
            "core.cpp",
            "int compute();\n"
            '// #pragma clang diagnostic ignored "-Wglobal-constructors"\n'
            "const char* note =\n"
            '    "#pragma clang diagnostic ignored \\"-Wglobal-constructors\\"";\n'
            "#if 0\n"
            '#pragma clang diagnostic ignored "-Wglobal-constructors"\n'
            "#endif\n"
            '#pragma clang diagnostic warning "-Wglobal-constructors"\n'
            "int visible = compute();\n",
        )
        report = project.check([project.command("core.cpp")], 1)
        self.assertEqual(
            [
                (Path(item["location"]["file"]).name, item["location"]["line"])
                for item in report["findings"]
            ],
            [("core.cpp", 9)],
        )
        self.assertFalse(
            [
                item
                for item in report["diagnostics"]
                if item.get("code") == "diagnostic_suppressed"
            ]
        )
        self.assertTrue(report["checks"][RULE]["complete"])

    def test_pragma_operator_form_is_tracked(self):
        project = self.project
        self.enable('[components.core]\nsources = ["core.cpp"]\n')
        project.write(
            "core.cpp",
            "int compute();\n"
            '_Pragma("clang diagnostic ignored \\"-Wglobal-constructors\\"")\n'
            "int hidden = compute();\n",
        )
        report = project.check([project.command("core.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            [
                (Path(item["file"]).name, item["line"], item["compile_entries"])
                for item in report["diagnostics"]
                if item["code"] == "diagnostic_suppressed" and "line" in item
            ],
            [("core.cpp", 2, [0])],
        )
        self.assertEqual(report["checks"][RULE]["covered_files"], 0)

    def test_header_objects_merge_compile_entries(self):
        project = self.project
        self.enable(
            "[components.core]\n"
            'headers = ["include/core.hpp"]\n'
            'sources = ["core.cpp", "client.cpp"]\n'
        )
        project.write(
            "include/core.hpp",
            "#pragma once\nint compute();\ninline int shared = compute();\n",
        )
        project.write("core.cpp", '#include "core.hpp"\n')
        project.write("client.cpp", '#include "core.hpp"\n')
        report = project.check(
            [project.command("core.cpp"), project.command("client.cpp")], 1
        )
        (item,) = report["findings"]
        self.assertEqual(Path(item["location"]["file"]).name, "core.hpp")
        self.assertEqual(item["location"]["line"], 3)
        self.assertEqual(item["evidence"][0]["compile_entries"], [0, 1])
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["2.6"],
                "components": ["core"],
                "expected_files": 3,
                "covered_files": 3,
                "complete": True,
            },
        )

    def test_rule_stays_dormant_without_its_section(self):
        project = self.project
        project.config(
            '[checks.component_cycles]\n[components.core]\nsources = ["core.cpp"]\n'
        )
        project.write("core.cpp", "int compute();\nint counter = compute();\n")
        report = project.check([project.command("core.cpp")], 0)
        self.assertNotIn(RULE, report["checks"])
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.enable('[components.core]\nsources = ["core.cpp"]\n')
        report = project.check([project.command("core.cpp")], 1)
        self.assertEqual(len(report["findings"]), 1)

    def test_disabled_rule_stays_dormant(self):
        project = self.project
        project.config(
            f"[checks.{RULE}]\nenabled = false\n"
            '[components.core]\nsources = ["core.cpp"]\n'
        )
        project.write("core.cpp", "int compute();\nint counter = compute();\n")
        report = project.check([project.command("core.cpp")], 2)
        self.assertEqual(report["status"], "error")
        self.assertIn("enable at least one check", report["diagnostics"][0]["message"])

    def test_project_error_flags_do_not_turn_evidence_into_failures(self):
        project = self.project
        self.enable('[components.core]\nsources = ["core.cpp"]\n')
        project.write("core.cpp", "int compute();\nint counter = compute();\n")
        report = project.check([project.command("core.cpp", "-Werror")], 1)
        self.assertEqual(len(report["findings"]), 1)
        self.assertEqual(report["translation_units"], {"analyzed": 1, "failed": 0})

    def test_inconclusive_constructors_are_not_reported(self):
        project = self.project
        self.enable('[components.core]\nsources = ["core.cpp"]\n')
        project.write(
            "core.cpp",
            "struct Registry { Registry(); ~Registry(); };\n"
            "struct Implicit { int value; ~Implicit(); };\n"
            "template <class T>\n"
            "struct Fixed {\n"
            "  T value;\n"
            "  constexpr Fixed() : value(T()) {}\n"
            "  ~Fixed();\n"
            "};\n"
            "struct Watch { int value; ~Watch(); };\n"
            "Implicit implicit;\n"
            "const Fixed<int> fixed{};\n"
            "const Watch watch{1};\n"
            "Registry& registry() { static Registry local; return local; }\n",
        )
        report = project.check([project.command("core.cpp")], 2)
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            [
                (Path(item["file"]).name, item["line"], item["object"])
                for item in report["diagnostics"]
                if item["code"] == "initialization_undetermined"
            ],
            [
                ("core.cpp", 10, "implicit"),
                ("core.cpp", 11, "fixed"),
                ("core.cpp", 12, "watch"),
            ],
        )
        self.assertFalse(report["checks"][RULE]["complete"])


if __name__ == "__main__":
    unittest.main()
