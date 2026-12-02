from pathlib import Path
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


RULE = "cross_component_friends"


class CrossComponentFriendTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def friend_sections(self, checks=""):
        return (
            checks
            + """
[components.canvas]
headers = ["include/canvas.hpp"]
sources = ["canvas.cpp"]
[components.graph]
headers = ["include/graph.hpp"]
sources = ["graph.cpp"]
"""
        )

    def write_cross_component_friend(self):
        # The friend declaration needs no include: it only grants access to a
        # type that the graph component defines.
        self.project.write(
            "include/canvas.hpp",
            "#pragma once\n"
            "class Canvas {\n"
            "public:\n"
            "  void paint();\n"
            "  friend class RenderGraph;\n"
            "};\n",
        )
        self.project.write(
            "include/graph.hpp",
            "#pragma once\n"
            "class Canvas;\n"
            "class RenderGraph { public: void visit(Canvas &c); };\n",
        )
        self.project.write(
            "canvas.cpp", '#include "canvas.hpp"\nvoid Canvas::paint() {}\n'
        )
        self.project.write(
            "graph.cpp",
            '#include "graph.hpp"\n#include "canvas.hpp"\n'
            "void RenderGraph::visit(Canvas &c) { c.paint(); }\n",
        )
        return [self.project.command("canvas.cpp"), self.project.command("graph.cpp")]

    def test_cross_component_friend_reports_both_components_and_definition(self):
        project = self.project
        project.config(
            self.friend_sections(
                "[checks.cross_component_friends]\n[checks.transitive_include]\n"
            )
        )
        commands = self.write_cross_component_friend()
        report = project.check(commands, 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], RULE)
        self.assertEqual(finding["sections"], ["2.6"])
        self.assertEqual(finding["component"], "canvas")
        self.assertEqual(
            (Path(finding["location"]["file"]).name, finding["location"]["line"]),
            ("canvas.hpp", 5),
        )
        self.assertIn("Component 'canvas'", finding["message"])
        self.assertIn("component 'graph'", finding["message"])
        self.assertIn("RenderGraph", finding["message"])
        evidence = finding["evidence"][0]
        self.assertEqual(evidence["symbol"], "RenderGraph")
        self.assertEqual(evidence["granting_component"], "canvas")
        self.assertEqual(evidence["receiving_component"], "graph")
        self.assertEqual(evidence["ownership"], "definition")
        self.assertEqual(
            [
                (
                    Path(site["location"]["file"]).name,
                    site["component"],
                    site["definition"],
                )
                for site in evidence["receiver_sites"]
            ],
            [("graph.hpp", "graph", True)],
        )
        self.assertEqual(evidence["compile_entries"], [0, 1])
        # The pure friend declaration is not an indirect use of graph.hpp.
        self.assertEqual([item["rule"] for item in report["findings"]], [RULE])
        self.assertTrue(report["checks"][RULE]["complete"])
        self.assertTrue(report["checks"]["transitive_include"]["complete"])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(report["status"], "violations")

    def test_pure_friend_is_not_a_transitive_include_without_the_friend_rule(self):
        project = self.project
        project.config(
            "[checks.transitive_include]\n"
            + """
[components.canvas]
headers = ["include/canvas.hpp"]
sources = ["canvas.cpp"]
[components.graph]
headers = ["include/graph.hpp"]
sources = ["graph.cpp"]
"""
        )
        commands = self.write_cross_component_friend()
        report = project.check(commands, 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertTrue(report["checks"]["transitive_include"]["complete"])
        self.assertEqual(report["status"], "passed")

    def test_same_component_friend_passes(self):
        project = self.project
        project.config(
            """
[checks.cross_component_friends]
[components.scene]
headers = ["include/canvas.hpp", "include/graph.hpp"]
sources = ["canvas.cpp", "graph.cpp"]
"""
        )
        project.write(
            "include/canvas.hpp",
            "#pragma once\nclass Canvas {\npublic:\n  friend class RenderGraph;\n};\n",
        )
        project.write(
            "include/graph.hpp",
            "#pragma once\nclass RenderGraph { public: void visit(); };\n",
        )
        project.write("canvas.cpp", '#include "canvas.hpp"\n')
        project.write(
            "graph.cpp",
            '#include "graph.hpp"\n#include "canvas.hpp"\nvoid RenderGraph::visit() {}\n',
        )
        report = project.check(
            [project.command("canvas.cpp"), project.command("graph.cpp")], 0
        )
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertTrue(report["checks"][RULE]["complete"])
        self.assertEqual(report["status"], "passed")

    def test_defaulted_comparison_friend_is_defined_in_its_own_component(self):
        project = self.project
        project.config(
            """
[checks.cross_component_friends]
[components.canvas]
headers = ["include/canvas.hpp"]
sources = ["canvas.cpp"]
"""
        )
        project.write(
            "include/canvas.hpp",
            "#pragma once\n"
            "struct Canvas {\n"
            "  friend bool operator==(const Canvas&, const Canvas&) = default;\n"
            "};\n"
            "#define DEFAULTED = default\n"
            "struct Shape {\n"
            "  friend bool operator==(const Shape&, const Shape&) DEFAULTED;\n"
            "  friend void draw(Shape&) = delete;\n"
            '  friend void move(Shape&) = delete("shapes cannot move");\n'
            "};\n",
        )
        project.write("canvas.cpp", '#include "canvas.hpp"\n')
        report = project.check([project.command("canvas.cpp", "-std=c++26")], 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertTrue(report["checks"][RULE]["complete"])

    def test_unproven_friend_owner_is_a_coverage_gap(self):
        project = self.project
        project.config(
            """
[checks.cross_component_friends]
[components.canvas]
headers = ["include/canvas.hpp"]
sources = ["canvas.cpp"]
"""
        )
        # RenderGraph is only named by the friend declaration and is neither
        # declared nor defined in a managed file.
        project.write(
            "include/canvas.hpp",
            "#pragma once\nclass Canvas {\npublic:\n  friend class RenderGraph;\n};\n",
        )
        project.write("canvas.cpp", '#include "canvas.hpp"\n')
        report = project.check([project.command("canvas.cpp")], 2)
        self.assertEqual(report["findings"], [])
        (gap,) = [item for item in report["diagnostics"] if item["rule"] == RULE]
        self.assertEqual(gap["code"], "ambiguous_owner")
        self.assertEqual(gap["subject"], "RenderGraph")
        self.assertEqual((Path(gap["file"]).name, gap["line"]), ("canvas.hpp", 4))
        self.assertEqual(gap["granting_component"], "canvas")
        self.assertEqual(gap["candidates"], [])
        self.assertIn("cannot be determined", gap["message"])
        self.assertFalse(report["checks"][RULE]["complete"])
        self.assertEqual(report["status"], "incomplete")

    def test_friend_function_defined_elsewhere_is_cross_component(self):
        project = self.project
        project.config(
            """
[checks.cross_component_friends]
[components.canvas]
headers = ["include/canvas.hpp"]
sources = ["canvas.cpp"]
[components.inspector]
sources = ["inspector.cpp"]
"""
        )
        project.write(
            "include/canvas.hpp",
            "#pragma once\n"
            "class Canvas {\n"
            "public:\n"
            "  friend void inspect(Canvas &c);\n"
            "};\n",
        )
        project.write("canvas.cpp", '#include "canvas.hpp"\n')
        project.write(
            "inspector.cpp",
            '#include "canvas.hpp"\nvoid inspect(Canvas &c) { (void)c; }\n',
        )
        report = project.check(
            [project.command("canvas.cpp"), project.command("inspector.cpp")], 1
        )
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], RULE)
        self.assertEqual(finding["component"], "canvas")
        self.assertEqual(
            (Path(finding["location"]["file"]).name, finding["location"]["line"]),
            ("canvas.hpp", 4),
        )
        evidence = finding["evidence"][0]
        self.assertEqual(evidence["symbol"], "inspect")
        self.assertEqual(
            (evidence["granting_component"], evidence["receiving_component"]),
            ("canvas", "inspector"),
        )
        self.assertEqual(
            [
                (Path(site["location"]["file"]).name, site["component"])
                for site in evidence["receiver_sites"]
            ],
            [("inspector.cpp", "inspector")],
        )
        self.assertEqual(report["diagnostics"], [])

    def test_friend_function_body_use_is_still_a_transitive_include(self):
        project = self.project
        project.config(
            """
[checks.cross_component_friends]
[checks.transitive_include]
components = ["canvas"]
[components.canvas]
headers = ["include/canvas.hpp"]
sources = ["canvas.cpp"]
[components.provider]
headers = ["include/provider.hpp"]
"""
        )
        project.write("include/provider.hpp", "#pragma once\nstruct Value {};\n")
        project.write("include/bridge.hpp", '#include "provider.hpp"\n')
        # The inline friend definition is written in canvas.hpp and uses Value
        # in its body; only the introduction is exempt, not the body.
        project.write(
            "include/canvas.hpp",
            "#pragma once\n"
            "class Canvas {\n"
            "public:\n"
            "  friend void inspect(Canvas &c) { Value value; (void)value; }\n"
            "};\n",
        )
        project.write("canvas.cpp", '#include "bridge.hpp"\n#include "canvas.hpp"\n')
        report = project.check([project.command("canvas.cpp")], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], "transitive_include")
        self.assertEqual(
            (Path(finding["location"]["file"]).name, finding["location"]["line"]),
            ("canvas.hpp", 4),
        )
        self.assertEqual(finding["evidence"][0]["symbol"], "Value")
        self.assertTrue(finding["evidence"][0]["requires_definition"])
        self.assertEqual(
            [
                Path(edge["target"]).name
                for edge in finding["evidence"][0]["include_chain"]
            ],
            ["bridge.hpp", "provider.hpp"],
        )
        # The inline friend is defined in the granting component, so the
        # friendship rule passes it.
        self.assertEqual(
            [item["rule"] for item in report["findings"]], ["transitive_include"]
        )
        self.assertEqual(report["diagnostics"], [])


if __name__ == "__main__":
    unittest.main()
