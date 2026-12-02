from pathlib import Path
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


class NamingTemplatesTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def run_project(self, sections, files, entries, status):
        self.project.config(sections)
        for name, text in files.items():
            self.project.write(name, text)
        return self.project.check(
            [self.project.command(name) for name in entries], status
        )

    def test_component_file_template_can_change_the_separator(self):
        report = self.run_project(
            """
[checks.naming]
[conventions]
component_file = "{package}__{base}"
[components.pkg_foo]
headers = ["include/pkg__foo.h"]
sources = ["src/pkg__foo.cpp"]
package = "pkg"
[packages.pkg]
""",
            {
                "include/pkg__foo.h": "#pragma once\n",
                "src/pkg__foo.cpp": '#include <pkg__foo.h>\n',
            },
            ["src/pkg__foo.cpp"],
            0,
        )
        self.assertEqual(report["findings"], [])

    def test_component_file_template_rejects_the_default_separator(self):
        report = self.run_project(
            """
[checks.naming]
[conventions]
component_file = "{package}__{base}"
[components.pkg_foo]
headers = ["include/pkg_foo.h"]
sources = ["src/pkg_foo.cpp"]
package = "pkg"
[packages.pkg]
""",
            {
                "include/pkg_foo.h": "#pragma once\n",
                "src/pkg_foo.cpp": '#include <pkg_foo.h>\n',
            },
            ["src/pkg_foo.cpp"],
            1,
        )
        self.assertIn(
            "component file pattern",
            report["findings"][0]["message"],
        )

    def test_entity_pattern_can_replace_the_default_prefix(self):
        report = self.run_project(
            """
[checks.naming]
[conventions]
entity_pattern = "X{base}"
[components.pkg_date]
headers = ["include/pkg_date.h"]
sources = ["src/pkg_date.cpp"]
package = "pkg"
[packages.pkg]
""",
            {
                "include/pkg_date.h": (
                    "#pragma once\n"
                    "namespace pkg { class XDate { public: int day; }; }\n"
                ),
                "src/pkg_date.cpp": '#include <pkg_date.h>\n',
            },
            ["src/pkg_date.cpp"],
            0,
        )
        self.assertEqual(report["findings"], [])

    def test_macro_pattern_can_require_a_separator(self):
        report = self.run_project(
            """
[checks.naming]
[conventions]
macro_pattern = "{component_upper}_"
[components.pkg_date]
headers = ["include/pkg_date.h"]
sources = ["src/pkg_date.cpp"]
package = "pkg"
[packages.pkg]
""",
            {
                "include/pkg_date.h": (
                    "#pragma once\n"
                    "#define PKG_DATE_ONLY 1\n"
                    "#define PKG_DATE 2\n"
                ),
                "src/pkg_date.cpp": '#include <pkg_date.h>\n',
            },
            ["src/pkg_date.cpp"],
            1,
        )
        symbols = {item["evidence"][0]["symbol"] for item in report["findings"]}
        self.assertEqual(symbols, {"PKG_DATE"})

    def test_test_driver_template_checks_the_component_root(self):
        report = self.run_project(
            """
[checks.test_drivers]
[conventions]
test_driver = "{component}.t.cpp"
[components.foo]
headers = ["include/foo.h"]
sources = ["src/foo.cpp"]
[test_drivers.bad]
component = "foo"
sources = ["tests/notfoo.t.cpp"]
""",
            {
                "include/foo.h": "#pragma once\nint foo();\n",
                "src/foo.cpp": '#include <foo.h>\nint foo() { return 0; }\n',
                "tests/notfoo.t.cpp": '#include <foo.h>\nint main() { return foo(); }\n',
            },
            ["src/foo.cpp", "tests/notfoo.t.cpp"],
            1,
        )
        kinds = {item["evidence"][0]["kind"] for item in report["findings"]}
        self.assertEqual(kinds, {"root"})

    def test_subordinate_hierarchy_can_be_inferred_from_names(self):
        report = self.run_project(
            """
[checks.component_boundaries]
[conventions]
infer_subordinates = true
[components.impl]
sources = ["impl.cpp"]
[components.impl_guts]
headers = ["include/impl_guts.h"]
[components.app]
sources = ["app.cpp"]
""",
            {
                "include/impl_guts.h": "#pragma once\n",
                "impl.cpp": "",
                "app.cpp": '#include <impl_guts.h>\n',
            },
            ["app.cpp", "impl.cpp"],
            1,
        )
        self.assertEqual(
            [item["evidence"][0]["kind"] for item in report["findings"]],
            ["subordinate_include"],
        )

    def test_extra_underscore_can_mark_private_entities(self):
        report = self.run_project(
            """
[checks.component_boundaries]
[conventions]
private_extra_underscore = true
[components.list]
headers = ["include/list.h"]
[components.app]
sources = ["app.cpp"]
""",
            {
                "include/list.h": (
                    "#pragma once\n"
                    "namespace list { class List_Link { public: int next; }; }\n"
                ),
                "app.cpp": '#include <list.h>\nlist::List_Link* link = nullptr;\n',
            },
            ["app.cpp"],
            1,
        )
        self.assertEqual(
            [item["evidence"][0]["kind"] for item in report["findings"]],
            ["private_entity"],
        )
