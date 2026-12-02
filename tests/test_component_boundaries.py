from pathlib import Path
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


RULE = "component_boundaries"


def of_kind(report, kind):
    return [item for item in report["findings"] if item["evidence"][0]["kind"] == kind]


class ComponentBoundariesTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def test_private_entity_direct_use_is_reported_but_public_alias_and_owner_pass(
        self,
    ):
        project = self.project
        project.config(
            """
[checks.component_boundaries]
[components.list]
headers = ["include/list.hpp"]
sources = ["list.cpp"]
private_patterns = ["list::*_*"]
[components.app]
sources = ["app.cpp"]
"""
        )
        project.write(
            "include/list.hpp",
            "#pragma once\n"
            "namespace list {\n"
            "class List_Link { public: int next; };\n"
            "struct List { using iterator = List_Link; List_Link head; };\n"
            "}\n",
        )
        # The owner writes its own private type in its implementation.
        project.write(
            "list.cpp",
            '#include "list.hpp"\n'
            "namespace list { int touch(List_Link* link) { return link->next; } }\n",
        )
        project.write(
            "app.cpp",
            '#include "list.hpp"\n'
            "list::List_Link* direct = nullptr;\n"
            "list::List::iterator aliased;\n"
            "struct Bridge { friend class list::List_Link; };\n",
        )
        report = project.check(
            [project.command("app.cpp"), project.command("list.cpp")], 1
        )
        (finding,) = of_kind(report, "private_entity")
        self.assertEqual(report["findings"], [finding])
        self.assertEqual(finding["rule"], RULE)
        self.assertEqual(finding["sections"], ["2.6", "2.7"])
        self.assertEqual(finding["component"], "app")
        self.assertEqual(
            (Path(finding["location"]["file"]).name, finding["location"]["line"]),
            ("app.cpp", 2),
        )
        self.assertIn("private to component 'list'", finding["message"])
        self.assertIn("component 'app'", finding["message"])
        evidence = finding["evidence"][0]
        self.assertEqual(evidence["symbol"], "list::List_Link")
        self.assertEqual(evidence["entity"], "c:@N@list@S@List_Link")
        self.assertEqual(evidence["declaration_kind"], "CLASS_DECL")
        self.assertEqual(evidence["type"], "list::List_Link")
        self.assertEqual(evidence["provider"]["component"], "list")
        self.assertEqual(evidence["provider"]["matched_pattern"], "list::*_*")
        self.assertEqual(evidence["use"]["component"], "app")
        self.assertEqual(
            [
                (Path(item["location"]["file"]).name, item["location"]["line"])
                for item in evidence["provider"]["declarations"]
            ],
            [("list.hpp", 3)],
        )
        self.assertEqual(evidence["compile_entries"], [0])
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["2.6", "2.7"],
                "components": ["app", "list"],
                "expected_files": 3,
                "covered_files": 3,
                "complete": True,
            },
        )
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(report["status"], "violations")

        # Using the public alias alone is not a direct use of the private type.
        project.write(
            "app.cpp",
            '#include "list.hpp"\nlist::List::iterator aliased;\nlist::List other;\n',
        )
        report = project.check(
            [project.command("app.cpp"), project.command("list.cpp")], 0
        )
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(report["status"], "passed")

    def test_friend_grant_passes_but_a_friend_function_body_is_still_a_use(self):
        project = self.project
        project.config(
            """
[checks.component_boundaries]
[components.list]
headers = ["include/list.hpp"]
private_patterns = ["list::*_*"]
[components.app]
sources = ["app.cpp"]
"""
        )
        project.write(
            "include/list.hpp",
            "#pragma once\nnamespace list { class List_Link { public: int next; }; }\n",
        )
        # The signature only grants friendship; the body really reads the type.
        project.write(
            "app.cpp",
            '#include "list.hpp"\n'
            "struct Bridge {\n"
            "  friend int probe(list::List_Link* link) { return link->next; }\n"
            "};\n",
        )
        report = project.check([project.command("app.cpp")], 1)
        (finding,) = of_kind(report, "private_entity")
        self.assertEqual(report["findings"], [finding])
        self.assertEqual(
            (Path(finding["location"]["file"]).name, finding["location"]["line"]),
            ("app.cpp", 3),
        )
        self.assertEqual(finding["evidence"][0]["symbol"], "list::List_Link::next")

    def test_private_entity_of_a_subordinate_is_still_private_to_the_component(self):
        project = self.project
        project.config(
            """
[checks.component_boundaries]
[components.impl]
headers = ["include/impl.hpp"]
sources = ["impl.cpp"]
[components.impl_guts]
headers = ["include/impl_guts.hpp"]
sources = ["impl_guts.cpp"]
subordinate_to = "impl"
private_patterns = ["impl::*_*"]
"""
        )
        project.write("include/impl.hpp", "#pragma once\n")
        project.write(
            "include/impl_guts.hpp",
            "#pragma once\nnamespace impl { class Guts_ { public: int value; }; }\n",
        )
        project.write(
            "impl.cpp",
            '#include "impl.hpp"\n#include "impl_guts.hpp"\n'
            "namespace impl { Guts_* make() { return nullptr; } }\n",
        )
        project.write(
            "impl_guts.cpp",
            '#include "impl_guts.hpp"\n'
            "namespace impl { int touch(Guts_* guts) { return guts->value; } }\n",
        )
        report = project.check(
            [project.command("impl.cpp"), project.command("impl_guts.cpp")], 1
        )
        (finding,) = of_kind(report, "private_entity")
        self.assertEqual(report["findings"], [finding])
        self.assertEqual(finding["component"], "impl")
        self.assertEqual(
            (Path(finding["location"]["file"]).name, finding["location"]["line"]),
            ("impl.cpp", 3),
        )
        self.assertEqual(finding["evidence"][0]["provider"]["component"], "impl_guts")
        self.assertEqual(finding["evidence"][0]["symbol"], "impl::Guts_")
        self.assertEqual(report["diagnostics"], [])

    def test_includes_of_subordinates_are_limited_to_parent_and_ancestors(self):
        project = self.project
        project.config(
            """
[checks.component_boundaries]
[components.impl]
headers = ["include/impl.hpp"]
sources = ["impl.cpp"]
[components.impl_util]
headers = ["include/impl_util.hpp"]
sources = ["impl_util.cpp"]
subordinate_to = "impl"
[components.impl_util_guts]
headers = ["include/impl_util_guts.hpp"]
sources = ["impl_util_guts.cpp"]
subordinate_to = "impl_util"
[components.app]
sources = ["app.cpp"]
"""
        )
        for name in ("impl", "impl_util", "impl_util_guts"):
            project.write(f"include/{name}.hpp", "#pragma once\n")
        # The root may include its grandchild, and the parent its child.
        project.write(
            "impl.cpp",
            '#include "impl.hpp"\n#include "impl_util.hpp"\n'
            '#include "impl_util_guts.hpp"\n',
        )
        project.write(
            "impl_util.cpp",
            '#include "impl_util.hpp"\n#include "impl_util_guts.hpp"\n',
        )
        project.write("impl_util_guts.cpp", '#include "impl_util_guts.hpp"\n')
        project.write(
            "app.cpp",
            '#include "impl.hpp"\n#include "impl_util.hpp"\n'
            '#include "impl_util_guts.hpp"\n',
        )
        report = project.check(
            [
                project.command("impl.cpp"),
                project.command("impl_util.cpp"),
                project.command("impl_util_guts.cpp"),
                project.command("app.cpp"),
            ],
            1,
        )
        found = of_kind(report, "subordinate_include")
        self.assertEqual(len(found), 2)
        self.assertEqual(report["findings"], found)
        self.assertEqual({item["component"] for item in found}, {"app"})
        self.assertEqual(
            {
                item["evidence"][0]["target"]["component"]: item["location"]["line"]
                for item in found
            },
            {"impl_util": 2, "impl_util_guts": 3},
        )
        for item in found:
            evidence = item["evidence"][0]
            self.assertEqual(evidence["source"]["component"], "app")
            self.assertEqual(
                (Path(evidence["include"]["file"]).name, evidence["include"]["line"]),
                ("app.cpp", item["location"]["line"]),
            )
            self.assertEqual(evidence["include"]["target"], evidence["target"]["file"])
        guts = next(
            item
            for item in found
            if item["evidence"][0]["target"]["component"] == "impl_util_guts"
        )
        self.assertEqual(
            guts["evidence"][0]["target"]["allowed_callers"],
            ["impl", "impl_util"],
        )
        self.assertIn("'impl_util_guts'", guts["message"])
        self.assertIn("'impl'", guts["message"])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(report["status"], "violations")
        self.assertEqual(
            report["checks"][RULE]["covered_files"],
            report["checks"][RULE]["expected_files"],
        )

    def test_entity_access_and_subordinate_include_are_reported_separately(self):
        project = self.project
        project.config(
            """
[checks.component_boundaries]
[components.list]
headers = ["include/list.hpp"]
private_patterns = ["list::*_*"]
[components.impl]
headers = ["include/impl.hpp"]
[components.impl_guts]
headers = ["include/impl_guts.hpp"]
subordinate_to = "impl"
[components.app]
sources = ["app.cpp"]
"""
        )
        project.write(
            "include/list.hpp",
            "#pragma once\nnamespace list { struct Secret_ {}; }\n",
        )
        project.write("include/impl.hpp", "#pragma once\n")
        project.write("include/impl_guts.hpp", "#pragma once\n")
        project.write(
            "app.cpp",
            '#include "list.hpp"\n'
            '#include "impl.hpp"\n'
            '#include "impl_guts.hpp"\n'
            "list::Secret_* secret = nullptr;\n",
        )
        report = project.check([project.command("app.cpp")], 1)
        self.assertEqual(
            sorted(item["evidence"][0]["kind"] for item in report["findings"]),
            ["private_entity", "subordinate_include"],
        )
        self.assertEqual({item["component"] for item in report["findings"]}, {"app"})
        self.assertEqual(
            sorted(
                (Path(item["location"]["file"]).name, item["location"]["line"])
                for item in report["findings"]
            ),
            [("app.cpp", 3), ("app.cpp", 4)],
        )
        self.assertTrue(report["checks"][RULE]["complete"])
        self.assertEqual(report["diagnostics"], [])

    def test_rule_components_limit_which_private_entities_are_protected(self):
        project = self.project
        project.config(
            """
[checks.component_boundaries]
components = ["alpha"]
[components.alpha]
headers = ["include/alpha.hpp"]
private_patterns = ["alpha::*_*"]
[components.beta]
headers = ["include/beta.hpp"]
private_patterns = ["beta::*_*"]
[components.app]
sources = ["app.cpp"]
"""
        )
        project.write(
            "include/alpha.hpp",
            "#pragma once\nnamespace alpha { struct Secret_ {}; }\n",
        )
        project.write(
            "include/beta.hpp",
            "#pragma once\nnamespace beta { struct Hidden_ {}; }\n",
        )
        project.write(
            "app.cpp",
            '#include "alpha.hpp"\n#include "beta.hpp"\n'
            "alpha::Secret_ first;\n"
            "beta::Hidden_ second;\n",
        )
        report = project.check([project.command("app.cpp")], 1)
        (finding,) = of_kind(report, "private_entity")
        self.assertEqual(report["findings"], [finding])
        self.assertEqual(finding["evidence"][0]["provider"]["component"], "alpha")
        self.assertEqual(finding["evidence"][0]["symbol"], "alpha::Secret_")
        self.assertEqual(report["checks"][RULE]["components"], ["alpha"])
        self.assertEqual(report["diagnostics"], [])

    def test_ambiguous_private_entity_owner_is_a_coverage_gap(self):
        project = self.project
        project.config(
            """
[checks.component_boundaries]
[components.api]
headers = ["include/api.hpp"]
private_patterns = ["*_*"]
[components.bridge]
headers = ["include/bridge.hpp"]
private_patterns = ["*_*"]
[components.app]
sources = ["app.cpp"]
"""
        )
        project.write(
            "include/api.hpp",
            "#pragma once\nnamespace shared { struct Widget_ { int size; }; }\n",
        )
        project.write(
            "include/bridge.hpp",
            "#pragma once\nnamespace shared { struct Widget_ { int width; }; }\n",
        )
        project.write("app.cpp", '#include "api.hpp"\nshared::Widget_ widget;\n')
        project.write("bridge.cpp", '#include "bridge.hpp"\nint bridge_token = 0;\n')
        report = project.check(
            [project.command("app.cpp"), project.command("bridge.cpp")], 2
        )
        self.assertEqual(report["findings"], [])
        (gap,) = [item for item in report["diagnostics"] if item["rule"] == RULE]
        self.assertEqual(gap["code"], "ambiguous_owner")
        self.assertEqual(gap["subject"], "shared::Widget_")
        self.assertEqual((Path(gap["file"]).name, gap["line"]), ("app.cpp", 2))
        self.assertIn("'api'", gap["message"])
        self.assertIn("'bridge'", gap["message"])
        self.assertEqual(
            sorted(item["component"] for item in gap["declarations"]),
            ["api", "bridge"],
        )
        self.assertFalse(report["checks"][RULE]["complete"])
        self.assertEqual(report["status"], "incomplete")

    def test_unregistered_lookalike_include_target_is_a_coverage_gap(self):
        project = self.project
        project.config(
            """
[checks.component_boundaries]
[components.impl]
headers = ["include/impl.hpp"]
sources = ["impl.cpp"]
[components.impl_guts]
headers = ["include/impl_guts.hpp"]
subordinate_to = "impl"
[components.app]
sources = ["app.cpp"]
"""
        )
        project.write("include/impl.hpp", "#pragma once\n")
        project.write("include/impl_guts.hpp", "#pragma once\n")
        project.write("impl.cpp", '#include "impl.hpp"\n#include "impl_guts.hpp"\n')
        # This file is not registered to any component but is named like the
        # subordinate, so whether it is part of the subordinate cannot be told.
        project.write("include/impl_guts_extra.hpp", "#pragma once\nint extra();\n")
        project.write(
            "app.cpp",
            '#include "impl.hpp"\n#include "impl_guts_extra.hpp"\nint use = extra();\n',
        )
        report = project.check(
            [project.command("app.cpp"), project.command("impl.cpp")], 2
        )
        self.assertEqual(report["findings"], [])
        (gap,) = [item for item in report["diagnostics"] if item["rule"] == RULE]
        self.assertEqual(gap["code"], "unverified_target")
        self.assertEqual((Path(gap["file"]).name, gap["line"]), ("app.cpp", 2))
        self.assertEqual(Path(gap["target"]).name, "impl_guts_extra.hpp")
        self.assertEqual(report["status"], "incomplete")

    def test_a_name_alone_does_not_make_a_component_subordinate(self):
        project = self.project
        project.config(
            """
[checks.component_boundaries]
[components.impl_guts]
headers = ["include/impl_guts.hpp"]
[components.app]
sources = ["app.cpp"]
"""
        )
        project.write("include/impl_guts.hpp", "#pragma once\n")
        project.write("app.cpp", '#include "impl_guts.hpp"\nint token = 0;\n')
        report = project.check([project.command("app.cpp")], 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(report["status"], "passed")

    def test_subordinate_membership_must_be_grounded_in_the_component_name(self):
        base = (
            "[checks.component_boundaries]\n"
            '[components.impl]\nheaders = ["include/impl.hpp"]\n'
            '[components.impl_guts]\nheaders = ["include/impl_guts.hpp"]\n'
        )
        cases = {
            "components.impl_guts.subordinate_to must name a declared component": (
                'subordinate_to = "nosuch"\n'
            ),
            "components.impl_guts.subordinate_to must name a component whose name "
            "is a prefix of impl_guts": 'subordinate_to = "impl_guts"\n',
            "components.impl_guts.subordinate_to must be a nonempty string": (
                "subordinate_to = 1\n"
            ),
        }
        for message, line in cases.items():
            with self.subTest(message=message):
                project = Project(self)
                project.config(
                    base.replace('impl_guts.hpp"]', f'impl_guts.hpp"]\n{line}')
                )
                project.write("include/impl.hpp", "#pragma once\n")
                project.write("include/impl_guts.hpp", "#pragma once\n")
                report = project.check([], 2)
                self.assertEqual(report["status"], "error")
                self.assertEqual(
                    [(item["code"], item["message"]) for item in report["diagnostics"]],
                    [("run_error", message)],
                )


if __name__ == "__main__":
    unittest.main()
