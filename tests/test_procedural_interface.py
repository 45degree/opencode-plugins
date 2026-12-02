import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


class ProceduralInterfaceTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def write_point(self):
        """A C interface component z_point translating the C++ component point."""
        project = self.project
        project.write(
            "include/point.hpp",
            "#pragma once\nnamespace geo {\nclass Point {\n    int d_x;\n\npublic:\n"
            "    explicit Point(int x);\n    int x() const;\n};\n}\n",
        )
        project.write(
            "src/point.cpp",
            '#include "point.hpp"\nnamespace geo {\nPoint::Point(int x) : d_x(x) {}\n'
            "int Point::x() const { return d_x; }\n}\n",
        )
        project.write(
            "include/z_point.h",
            "#ifndef INCLUDED_Z_POINT\n#define INCLUDED_Z_POINT\n"
            '#ifdef __cplusplus\nnamespace geo {\nclass Point;\n}\nextern "C" {\n'
            "typedef geo::Point z_point;\n#else\ntypedef struct z_point z_point;\n#endif\n"
            "z_point *z_point_create(int x);\nint z_point_x(const z_point *object);\n"
            "void z_point_destroy(z_point *object);\n"
            "#ifdef __cplusplus\n}\n#endif\n#endif\n",
        )
        project.write(
            "src/z_point.cpp",
            '#include "z_point.h"\n#include "point.hpp"\n'
            "z_point *z_point_create(int x) { return new geo::Point(x); }\n"
            "int z_point_x(const z_point *object) { return object->x(); }\n"
            "void z_point_destroy(z_point *object) { delete object; }\n",
        )
        project.write(
            "main.c",
            '#include "z_point.h"\nint main(void) {\n    z_point *point = z_point_create(4);\n'
            "    int value = z_point_x(point);\n    z_point_destroy(point);\n    return value;\n}\n",
        )

    def write_segment(self):
        """A second interface component of the layer, translating segment."""
        project = self.project
        project.write(
            "include/segment.hpp",
            '#pragma once\n#include "point.hpp"\nnamespace geo {\nclass Segment {\n    Point d_from;\n'
            "    Point d_to;\n\npublic:\n"
            "    Segment(const Point &from, const Point &to);\n    const Point &from() const;\n};\n}\n",
        )
        project.write(
            "src/segment.cpp",
            '#include "point.hpp"\n#include "segment.hpp"\nnamespace geo {\n'
            "Segment::Segment(const Point &from, const Point &to) : d_from(from), d_to(to) {}\n"
            "const Point &Segment::from() const { return d_from; }\n}\n",
        )
        project.write(
            "include/z_segment.h",
            "#ifndef INCLUDED_Z_SEGMENT\n#define INCLUDED_Z_SEGMENT\n"
            '#include "z_point.h"\n'
            '#ifdef __cplusplus\nnamespace geo {\nclass Segment;\n}\nextern "C" {\n'
            "typedef geo::Segment z_segment;\n#else\n"
            "typedef struct z_segment z_segment;\n#endif\n"
            "z_segment *z_segment_create(const z_point *from, const z_point *to);\n"
            "const z_point *z_segment_from(const z_segment *object);\n"
            "void z_segment_destroy(z_segment *object);\n"
            "#ifdef __cplusplus\n}\n#endif\n#endif\n",
        )
        project.write(
            "src/z_segment.cpp",
            '#include "z_segment.h"\n#include "point.hpp"\n#include "segment.hpp"\n'
            "z_segment *z_segment_create(const z_point *from, const z_point *to) {\n"
            "    return new geo::Segment(*from, *to);\n}\n"
            "const z_point *z_segment_from(const z_segment *object) { return &object->from(); }\n"
            "void z_segment_destroy(z_segment *object) { delete object; }\n",
        )

    def config(
        self,
        layer='components = { z_point = "point" }',
        rule="",
        components='[components.z_point]\nheaders = ["include/z_point.h"]\n'
        'sources = ["src/z_point.cpp"]\n[components.point]\n'
        'headers = ["include/point.hpp"]\nsources = ["src/point.cpp"]\n',
    ):
        layers = (
            "" if layer is None else "[procedural_interfaces.geometry]\n" + layer + "\n"
        )
        self.project.config(
            "[checks.procedural_interface]\n" + rule + layers + components
        )

    def commands(self, *sources):
        project = self.project
        return [
            project.command(source, driver="cc" if source.endswith(".c") else "c++")
            for source in sources
        ]

    def point_commands(self):
        return self.commands("src/point.cpp", "src/z_point.cpp", "main.c")

    SEGMENT_COMPONENTS = (
        '[components.z_segment]\nheaders = ["include/z_segment.h"]\n'
        'sources = ["src/z_segment.cpp"]\n[components.segment]\n'
        'headers = ["include/segment.hpp"]\nsources = ["src/segment.cpp"]\n'
    )

    def test_valid_c_interface_layer_passes_with_its_c_clients_context(self):
        self.write_point()
        self.config()
        report = self.project.check(self.point_commands(), 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(
            report["checks"]["procedural_interface"],
            {
                "sections": ["3.11.7"],
                "components": ["point", "z_point"],
                "expected_files": 4,
                "covered_files": 4,
                "complete": True,
            },
        )
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])

    def test_interface_header_without_a_c_client_context_is_not_covered(self):
        self.write_point()
        self.config()
        point, interface, _ = self.point_commands()
        # A C++ client entering the header lends no C context, even for a .c input.
        c_input_as_cxx = self.project.command("main.c")
        report = self.project.check([point, interface, c_input_as_cxx], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            report["checks"]["procedural_interface"],
            {
                "sections": ["3.11.7"],
                "components": ["point", "z_point"],
                "expected_files": 4,
                "covered_files": 3,
                "complete": False,
            },
        )
        gaps = [
            item
            for item in report["diagnostics"]
            if item["code"] == "no_c_compile_context"
        ]
        self.assertEqual(
            [item["file"] for item in gaps], [self.project.path("include/z_point.h")]
        )
        self.assertEqual(gaps[0]["rule"], "procedural_interface")
        self.assertIn("C", gaps[0]["message"])

    def test_header_only_parseable_as_cxx_is_reported_with_the_c_clients_context(self):
        self.write_point()
        project = self.project
        # The opaque alias is spelled in C++ only, so no plain C client can include it.
        project.write(
            "include/z_point.h",
            "#ifndef INCLUDED_Z_POINT\n#define INCLUDED_Z_POINT\nnamespace geo {\n"
            'class Point;\n}\nextern "C" {\ntypedef geo::Point z_point;\n'
            "z_point *z_point_create(int x);\nvoid z_point_destroy(z_point *object);\n}\n"
            "#endif\n",
        )
        self.config()
        report = self.project.check(self.point_commands(), 2)
        # The failing C client leaves the analysis incomplete but keeps the finding.
        self.assertEqual(report["status"], "incomplete")
        (finding,) = [
            item
            for item in report["findings"]
            if item["rule"] == "procedural_interface"
        ]
        self.assertEqual(finding["component"], "z_point")
        self.assertEqual(finding["sections"], ["3.11.7"])
        self.assertEqual(finding["location"]["file"], project.path("include/z_point.h"))
        self.assertEqual(finding["location"]["line"], 3)
        self.assertIn("parse as C", finding["message"])
        evidence = finding["evidence"]
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["kind"], "c_parse")
        self.assertEqual(evidence[0]["layer"], "geometry")
        self.assertEqual(evidence[0]["compile_entries"], [2])
        self.assertEqual(
            evidence[0]["diagnostics"][0]["location"]["file"],
            project.path("include/z_point.h"),
        )
        self.assertIn("namespace", evidence[0]["diagnostics"][0]["message"])
        self.assertEqual(
            evidence[0]["include_chain"],
            [
                {
                    "kind": "virtual_translation_unit",
                    "target": project.path("include/z_point.h"),
                }
            ],
        )
        self.assertFalse(
            any(
                item["code"] == "no_c_compile_context" for item in report["diagnostics"]
            )
        )
        self.assertEqual(
            report["checks"]["procedural_interface"]["covered_files"],
            report["checks"]["procedural_interface"]["expected_files"],
        )

    def test_components_of_one_layer_must_not_include_each_other(self):
        project = self.project
        self.write_point()
        self.write_segment()
        self.config(
            layer='components = { z_point = "point", z_segment = "segment" }',
            components=(
                '[components.z_point]\nheaders = ["include/z_point.h"]\n'
                'sources = ["src/z_point.cpp"]\n[components.point]\n'
                'headers = ["include/point.hpp"]\nsources = ["src/point.cpp"]\n'
                + self.SEGMENT_COMPONENTS
            ),
        )
        project.write(
            "main.c",
            '#include "z_point.h"\n#include "z_segment.h"\n'
            "int main(void) {\n    z_point *point = z_point_create(4);\n"
            "    z_segment *segment = z_segment_create(point, point);\n"
            "    const z_point *from = z_segment_from(segment);\n"
            "    int value = z_point_x(from);\n    z_segment_destroy(segment);\n"
            "    z_point_destroy(point);\n    return value;\n}\n",
        )
        commands = self.commands(
            "src/point.cpp",
            "src/z_point.cpp",
            "src/segment.cpp",
            "src/z_segment.cpp",
            "main.c",
        )
        report = self.project.check(commands, 1)
        self.assertEqual(report["status"], "violations")
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], "procedural_interface")
        self.assertEqual(finding["sections"], ["3.11.7"])
        self.assertEqual(finding["component"], "z_segment")
        self.assertEqual(
            finding["location"]["file"], project.path("include/z_segment.h")
        )
        self.assertEqual(finding["location"]["line"], 3)
        self.assertIn("must not include each other", finding["message"])
        self.assertEqual(
            finding["evidence"],
            [
                {
                    "kind": "layer_include",
                    "layer": "geometry",
                    "target_component": "z_point",
                    "target": project.path("include/z_point.h"),
                    "compile_entries": [3, 4],
                }
            ],
        )
        # The include was observed in every translation unit, so the check is complete.
        self.assertTrue(report["checks"]["procedural_interface"]["complete"])
        self.assertEqual(report["checks"]["procedural_interface"]["expected_files"], 8)

    def test_underlying_component_must_not_include_the_interface_header(self):
        project = self.project
        self.write_point()
        self.config()
        # The insulated implementation reaches for its own interface type.
        project.write(
            "src/point.cpp",
            '#include "point.hpp"\n#include "z_point.h"\nnamespace geo {\n'
            "Point::Point(int x) : d_x(x) {}\nint Point::x() const { return d_x; }\n}\n"
            "z_point *point_from_value(int x) { return z_point_create(x); }\n",
        )
        report = self.project.check(self.point_commands(), 1)
        self.assertEqual(report["status"], "violations")
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], "procedural_interface")
        self.assertEqual(finding["component"], "z_point")
        self.assertEqual(finding["location"]["file"], project.path("src/point.cpp"))
        self.assertEqual(finding["location"]["line"], 2)
        self.assertIn("physically separate", finding["message"])
        self.assertEqual(
            finding["evidence"],
            [
                {
                    "kind": "physical_separation",
                    "layer": "geometry",
                    "includer": "point",
                    "target": project.path("include/z_point.h"),
                    "compile_entries": [0],
                }
            ],
        )
        self.assertTrue(report["checks"]["procedural_interface"]["complete"])

    def test_two_interface_components_for_one_underlying_component_conflict(self):
        project = self.project
        self.write_point()
        project.write("include/z_copy.h", "#pragma once\nint z_copy_count(void);\n")
        project.write(
            "src/z_copy.cpp", '#include "point.hpp"\nint z_copy_count() { return 1; }\n'
        )
        project.write(
            "main.c",
            '#include "z_point.h"\n#include "z_copy.h"\nint main(void) { return z_copy_count(); }\n',
        )
        self.config(
            layer='components = { z_point = "point", z_copy = "point" }',
            components=(
                '[components.z_point]\nheaders = ["include/z_point.h"]\n'
                'sources = ["src/z_point.cpp"]\n[components.point]\n'
                'headers = ["include/point.hpp"]\nsources = ["src/point.cpp"]\n'
                '[components.z_copy]\nheaders = ["include/z_copy.h"]\n'
                'sources = ["src/z_copy.cpp"]\n'
            ),
        )
        report = self.project.check(
            self.commands(
                "src/point.cpp", "src/z_point.cpp", "src/z_copy.cpp", "main.c"
            ),
            1,
        )
        self.assertEqual(report["status"], "violations")
        findings = {item["component"]: item for item in report["findings"]}
        self.assertEqual(set(findings), {"z_point", "z_copy"})
        for name, finding in findings.items():
            self.assertEqual(finding["rule"], "procedural_interface")
            self.assertEqual(finding["sections"], ["3.11.7"])
            # Like declared dependency cycles, a declaration conflict locates the
            # TOML field instead of a source line.
            self.assertEqual(
                finding["location"],
                {
                    "file": project.path("cpp-arch-check.toml"),
                    "field": f"procedural_interfaces.geometry.components.{name}",
                },
            )
            self.assertIn("one-to-one", finding["message"])
            self.assertEqual(
                finding["evidence"],
                [
                    {
                        "kind": "shared_counterpart",
                        "layer": "geometry",
                        "counterpart": "point",
                        "declarations": [
                            {
                                "component": "z_copy",
                                "field": "procedural_interfaces.geometry.components.z_copy",
                            },
                            {
                                "component": "z_point",
                                "field": "procedural_interfaces.geometry.components.z_point",
                            },
                        ],
                        "compile_entries": [],
                    }
                ],
            )
        self.assertTrue(report["checks"]["procedural_interface"]["complete"])

    def test_an_interface_component_is_no_underlying_component(self):
        project = self.project
        self.write_point()
        project.write("include/z_copy.h", "#pragma once\nint z_copy_count(void);\n")
        project.write(
            "src/z_copy.cpp", '#include "z_point.h"\nint z_copy_count() { return 1; }\n'
        )
        project.write(
            "main.c",
            '#include "z_point.h"\n#include "z_copy.h"\nint main(void) { return z_copy_count(); }\n',
        )
        self.config(
            layer='components = { z_point = "point", z_copy = "z_point" }',
            components=(
                '[components.z_point]\nheaders = ["include/z_point.h"]\n'
                'sources = ["src/z_point.cpp"]\n[components.point]\n'
                'headers = ["include/point.hpp"]\nsources = ["src/point.cpp"]\n'
                '[components.z_copy]\nheaders = ["include/z_copy.h"]\n'
                'sources = ["src/z_copy.cpp"]\n'
            ),
        )
        report = self.project.check(
            self.commands(
                "src/point.cpp", "src/z_point.cpp", "src/z_copy.cpp", "main.c"
            ),
            1,
        )
        self.assertEqual(report["status"], "violations")
        findings = {
            (item["component"], item["evidence"][0]["kind"]): item
            for item in report["findings"]
        }
        # z_copy includes z_point.h directly: the layer include is reported as well.
        self.assertEqual(
            set(findings),
            {
                ("z_copy", "interface_counterpart"),
                ("z_copy", "layer_include"),
            },
        )
        finding = findings["z_copy", "interface_counterpart"]
        self.assertEqual(
            finding["location"],
            {
                "file": project.path("cpp-arch-check.toml"),
                "field": "procedural_interfaces.geometry.components.z_copy",
            },
        )
        self.assertIn("interface component", finding["message"])
        self.assertEqual(
            finding["evidence"],
            [
                {
                    "kind": "interface_counterpart",
                    "layer": "geometry",
                    "counterpart": "z_point",
                    "declarations": [
                        {
                            "component": "z_copy",
                            "field": "procedural_interfaces.geometry.components.z_copy",
                        },
                        {
                            "component": "z_point",
                            "field": "procedural_interfaces.geometry.components.z_point",
                        },
                    ],
                    "compile_entries": [],
                }
            ],
        )

    def write_vector(self):
        """Two interface components for distinct instantiations of a class template."""
        project = self.project
        project.write(
            "include/vector.hpp",
            "#pragma once\ntemplate <class T> class Vector {\npublic:\n"
            "    T at(int index) const { return T(); }\n};\n",
        )
        project.write(
            "src/vector.cpp",
            '#include "vector.hpp"\ntemplate class Vector<int>;\n'
            "template class Vector<double>;\n",
        )
        for kind in ("int", "double"):
            upper = f"INCLUDED_Z_VECTOR_{kind.upper()}"
            project.write(
                f"include/z_vector_{kind}.h",
                f"#ifndef {upper}\n#define {upper}\n"
                f"typedef struct z_vector_{kind} z_vector_{kind};\n"
                f"{kind} z_vector_{kind}_at(const z_vector_{kind} *vector, int index);\n"
                "#endif\n",
            )
            project.write(
                f"src/z_vector_{kind}.cpp",
                f'#include "z_vector_{kind}.h"\n#include "vector.hpp"\n'
                f"{kind} z_vector_{kind}_at(const z_vector_{kind} *vector, int index) {{\n"
                f"    return ((const Vector<{kind}> *)vector)->at(index);\n}}\n",
            )
        project.write(
            "main.c",
            '#include "z_point.h"\n#include "z_vector_int.h"\n#include "z_vector_double.h"\n'
            "int main(void) {\n    z_point *point = z_point_create(4);\n"
            "    int value = z_point_x(point) + z_vector_int_at(0, 0);\n"
            "    value += (int) z_vector_double_at(0, 0);\n    z_point_destroy(point);\n"
            "    return value;\n}\n",
        )

    VECTOR_COMPONENTS = (
        '[components.vector]\nheaders = ["include/vector.hpp"]\n'
        'sources = ["src/vector.cpp"]\n'
        '[components.z_vector_int]\nheaders = ["include/z_vector_int.h"]\n'
        'sources = ["src/z_vector_int.cpp"]\n'
        '[components.z_vector_double]\nheaders = ["include/z_vector_double.h"]\n'
        'sources = ["src/z_vector_double.cpp"]\n'
    )

    def vector_commands(self):
        return self.commands(
            "src/point.cpp",
            "src/z_point.cpp",
            "src/vector.cpp",
            "src/z_vector_int.cpp",
            "src/z_vector_double.cpp",
            "main.c",
        )

    VECTOR_LAYER = (
        'components = { z_point = "point", z_vector_int = "vector", '
        'z_vector_double = "vector" }'
    )

    def test_template_instantiations_may_share_a_declared_counterpart(self):
        self.write_point()
        self.write_vector()
        # Section 3.11.7.16: each instantiation of a class template gets its own
        # interface component; the layer names the template counterparts explicitly.
        self.config(
            layer=self.VECTOR_LAYER + '\ntemplate_counterparts = ["vector"]',
            components=(
                '[components.z_point]\nheaders = ["include/z_point.h"]\n'
                'sources = ["src/z_point.cpp"]\n[components.point]\n'
                'headers = ["include/point.hpp"]\nsources = ["src/point.cpp"]\n'
                + self.VECTOR_COMPONENTS
            ),
        )
        report = self.project.check(self.vector_commands(), 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            report["checks"]["procedural_interface"],
            {
                "sections": ["3.11.7"],
                "components": [
                    "point",
                    "vector",
                    "z_point",
                    "z_vector_double",
                    "z_vector_int",
                ],
                "expected_files": 10,
                "covered_files": 10,
                "complete": True,
            },
        )

    def test_template_declaration_does_not_relax_the_mapping_for_other_counterparts(
        self,
    ):
        project = self.project
        self.write_point()
        self.write_vector()
        self.config(
            layer='components = { z_point = "point", z_copy = "point", '
            'z_vector_int = "vector", z_vector_double = "vector" }\n'
            'template_counterparts = ["vector"]',
            components=(
                '[components.z_point]\nheaders = ["include/z_point.h"]\n'
                'sources = ["src/z_point.cpp"]\n[components.point]\n'
                'headers = ["include/point.hpp"]\nsources = ["src/point.cpp"]\n'
                '[components.z_copy]\nheaders = ["include/z_copy.h"]\n'
                'sources = ["src/z_copy.cpp"]\n' + self.VECTOR_COMPONENTS
            ),
        )
        project.write("include/z_copy.h", "#pragma once\nint z_copy_count(void);\n")
        project.write(
            "src/z_copy.cpp", '#include "point.hpp"\nint z_copy_count() { return 1; }\n'
        )
        project.write(
            "main.c",
            '#include "z_point.h"\n#include "z_copy.h"\n#include "z_vector_int.h"\n'
            '#include "z_vector_double.h"\n'
            "int main(void) { return z_copy_count(); }\n",
        )
        report = self.project.check(
            self.vector_commands() + self.commands("src/z_copy.cpp"), 1
        )
        self.assertEqual(report["status"], "violations")
        # Only the undeclared sharing of point is reported; vector is permitted.
        self.assertEqual(
            [
                (item["component"], item["evidence"][0]["counterpart"])
                for item in report["findings"]
            ],
            [("z_copy", "point"), ("z_point", "point")],
        )

    def test_ordinary_cxx_components_are_not_subject_to_the_rule(self):
        project = self.project
        self.write_point()
        # An ordinary C++ client includes the interface header like any other client.
        project.write(
            "include/app.hpp",
            "#pragma once\n#include <string>\nclass Application {\n    std::string d_name;\n"
            "public:\n    void run();\n};\n",
        )
        project.write(
            "src/app.cpp",
            '#include "app.hpp"\n#include "z_point.h"\n'
            "void Application::run() { z_point_destroy(z_point_create(1)); }\n",
        )
        self.config(
            components=(
                '[components.z_point]\nheaders = ["include/z_point.h"]\n'
                'sources = ["src/z_point.cpp"]\n[components.point]\n'
                'headers = ["include/point.hpp"]\nsources = ["src/point.cpp"]\n'
                '[components.app]\nheaders = ["include/app.hpp"]\nsources = ["src/app.cpp"]\n'
            )
        )
        report = self.project.check(
            self.commands("src/app.cpp", "src/point.cpp", "src/z_point.cpp", "main.c"),
            0,
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            report["checks"]["procedural_interface"],
            {
                "sections": ["3.11.7"],
                "components": ["app", "point", "z_point"],
                # Only the interface and its underlying component need evidence.
                "expected_files": 4,
                "covered_files": 4,
                "complete": True,
            },
        )

    def test_rule_without_declared_layers_expects_no_evidence(self):
        project = self.project
        project.write("include/core.hpp", "#pragma once\nclass Core {};\n")
        project.write("src/core.cpp", '#include "core.hpp"\nCore core;\n')
        self.config(
            layer=None,
            components='[components.core]\nheaders = ["include/core.hpp"]\nsources = ["src/core.cpp"]\n',
        )
        report = self.project.check(self.commands("src/core.cpp"), 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(
            report["checks"]["procedural_interface"],
            {
                "sections": ["3.11.7"],
                "components": ["core"],
                "expected_files": 0,
                "covered_files": 0,
                "complete": True,
            },
        )

    def test_invalid_layer_declarations_are_config_errors(self):
        project = self.project
        self.write_point()
        point = '[components.point]\nheaders = ["include/point.hpp"]\nsources = ["src/point.cpp"]\n'
        interface = (
            '[components.z_point]\nheaders = ["include/z_point.h"]\n'
            '[components.z_copy]\nheaders = ["include/z_copy.h"]\n'
        )
        project.write("include/z_copy.h", "#pragma once\n")
        sharing = (
            '[procedural_interfaces.geometry]\ncomponents = { z_point = "point" }\n'
        )
        cases = (
            (
                '[procedural_interfaces.geometry]\ncomponents = { z_point = "missing" }\n',
                "procedural_interfaces.geometry.components.z_point must name a declared component",
            ),
            (
                "[procedural_interfaces.geometry]\ncomponents = { z_point = 1 }\n",
                "procedural_interfaces.geometry.components.z_point must name the underlying component",
            ),
            (
                '[procedural_interfaces.geometry]\ncomponents = { z_point = "point" }\n'
                '[procedural_interfaces.other]\ncomponents = { z_point = "point" }\n',
                "procedural_interfaces.other.components.z_point already belongs to layer geometry",
            ),
            (
                '[procedural_interfaces.geometry]\nmapping = { z_point = "point" }\n',
                "procedural_interfaces.geometry has unknown fields: mapping",
            ),
            (
                '[procedural_interfaces.geometry]\ncomponents = ["z_point"]\n',
                "procedural_interfaces.geometry.components must be a TOML table",
            ),
            (
                "procedural_interfaces = 1\n",
                "procedural_interfaces must be a TOML table",
            ),
            (
                sharing + 'template_counterparts = ["missing"]\n',
                "procedural_interfaces.geometry.template_counterparts[0] must name a declared component",
            ),
            # z_copy is declared but no interface of the layer translates it.
            (
                sharing + 'template_counterparts = ["z_copy"]\n',
                "procedural_interfaces.geometry.template_counterparts[0] must name the "
                "underlying component of an interface component in layer geometry",
            ),
            (
                sharing + 'template_counterparts = ["point", "point"]\n',
                "procedural_interfaces.geometry.template_counterparts[1] must not name point again",
            ),
            (
                sharing + 'template_counterparts = "point"\n',
                "procedural_interfaces.geometry.template_counterparts must be an array of nonempty strings",
            ),
            (
                sharing + "template_counterparts = [1]\n",
                "procedural_interfaces.geometry.template_counterparts must be an array of nonempty strings",
            ),
        )
        for declaration, message in cases:
            with self.subTest(declaration=declaration):
                # A top-level value must precede the table headers of the TOML.
                sections = (
                    declaration + "[checks.procedural_interface]\n"
                    if declaration.startswith("procedural_interfaces =")
                    else "[checks.procedural_interface]\n" + declaration
                )
                project.config(sections + interface + point)
                report = project.check([], 2)
                (error,) = [
                    item
                    for item in report["diagnostics"]
                    if item["code"] == "run_error"
                ]
                self.assertIn(message, error["message"])

    def test_rule_scope_limits_the_interface_components_under_check(self):
        project = self.project
        self.write_point()
        self.write_segment()
        project.write(
            "main.c",
            '#include "z_point.h"\n#include "z_segment.h"\nint main(void) { return 0; }\n',
        )
        commands = self.commands(
            "src/point.cpp",
            "src/z_point.cpp",
            "src/segment.cpp",
            "src/z_segment.cpp",
            "main.c",
        )
        for selected, components, expected in (
            (["z_point"], [], 4),
            (["z_segment"], ["z_segment"], 4),
            # The scope names interface components; an underlying component alone
            # selects nothing.
            (["point"], [], 0),
        ):
            with self.subTest(selected=selected):
                self.config(
                    layer='components = { z_point = "point", z_segment = "segment" }',
                    rule=f"components = {selected!r}\n".replace("'", '"'),
                    components=(
                        '[components.z_point]\nheaders = ["include/z_point.h"]\n'
                        'sources = ["src/z_point.cpp"]\n[components.point]\n'
                        'headers = ["include/point.hpp"]\nsources = ["src/point.cpp"]\n'
                        + self.SEGMENT_COMPONENTS
                    ),
                )
                report = self.project.check(commands, 1 if components else 0)
                # The include sits in z_segment.h, so only that scope reports it.
                self.assertEqual(
                    [item["component"] for item in report["findings"]], components
                )
                coverage = report["checks"]["procedural_interface"]
                self.assertEqual(coverage["components"], selected)
                self.assertEqual(
                    (coverage["expected_files"], coverage["complete"]), (expected, True)
                )

    def test_header_relying_on_a_forced_preinclude_does_not_parse_as_c_on_its_own(self):
        project = self.project
        self.write_point()
        project.write("include/prelude.h", "typedef int z_coord;\n")
        project.write(
            "include/z_point.h",
            "#ifndef INCLUDED_Z_POINT\n#define INCLUDED_Z_POINT\n"
            "z_coord z_point_origin(void);\n#endif\n",
        )
        project.write(
            "src/z_point.cpp",
            '#include "prelude.h"\n#include "z_point.h"\n#include "point.hpp"\nz_coord z_point_origin() { return 0; }\n',
        )
        project.write(
            "main.c",
            '#include "z_point.h"\nint main(void) { return (int) z_point_origin(); }\n',
        )
        self.config()
        point, interface, _ = self.point_commands()
        # The C client force-includes the prelude, a plain C client cannot.
        client = project.command(
            "main.c", "-include", "prelude.h", driver="cc", text=True
        )
        report = self.project.check([point, interface, client], 1)
        self.assertEqual(report["status"], "violations")
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "z_point")
        self.assertEqual(finding["location"]["line"], 3)
        (evidence,) = finding["evidence"]
        self.assertEqual(evidence["kind"], "c_parse")
        self.assertEqual(evidence["withheld_preincludes"], ["prelude.h"])
        self.assertIn(
            "unknown type name 'z_coord'", evidence["diagnostics"][0]["message"]
        )
        self.assertEqual(evidence["compile_entries"], [2])

    def test_each_c_context_is_parsed_and_attributed_to_its_entries(self):
        project = self.project
        self.write_point()
        project.write(
            "include/z_point.h",
            "#ifndef INCLUDED_Z_POINT\n#define INCLUDED_Z_POINT\n"
            "#if Z_POINT_LIMIT < 2\n#error Z_POINT_LIMIT is too small for this header\n"
            "#endif\nint z_point_limit(void);\n#endif\n",
        )
        project.write(
            "src/z_point.cpp",
            '#include "z_point.h"\nint z_point_limit() { return Z_POINT_LIMIT; }\n',
        )
        project.write(
            "main.c",
            '#include "z_point.h"\nint main(void) { return z_point_limit(); }\n',
        )
        project.write(
            "legacy.c", '#include "z_point.h"\nint legacy(void) { return 1; }\n'
        )
        self.config()
        commands = self.commands("src/point.cpp", "src/z_point.cpp")
        commands[1] = project.command("src/z_point.cpp", "-DZ_POINT_LIMIT=4")
        report = self.project.check(
            commands
            + [
                project.command("main.c", "-DZ_POINT_LIMIT=4", driver="cc"),
                project.command("legacy.c", "-DZ_POINT_LIMIT=1", driver="cc"),
                project.command(
                    "legacy.c", "-DZ_POINT_LIMIT=1", driver="cc", text=True
                ),
            ],
            2,
        )
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "z_point")
        (evidence,) = finding["evidence"]
        self.assertEqual(evidence["compile_entries"], [3, 4])
        self.assertIn(
            "Z_POINT_LIMIT is too small", evidence["diagnostics"][0]["message"]
        )
        # The passing context of main.c needs no evidence; the gap is the failing client.
        self.assertEqual(
            [
                item["code"]
                for item in report["diagnostics"]
                if item["code"] != "clang_diagnostic"
            ],
            ["analysis_failed"],
        )
        self.assertEqual(
            report["checks"]["procedural_interface"]["covered_files"],
            report["checks"]["procedural_interface"]["expected_files"],
        )

    def test_c_client_failing_for_its_own_reasons_still_lends_its_context(self):
        project = self.project
        self.write_point()
        # The client breaks after the include; the header itself is fine as C.
        project.write(
            "main.c", '#include "z_point.h"\nint main(void) { return z_missing(); }\n'
        )
        self.config()
        report = self.project.check(self.point_commands(), 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        coverage = report["checks"]["procedural_interface"]
        self.assertEqual(coverage["covered_files"], coverage["expected_files"])
        self.assertFalse(
            any(
                item["code"] == "no_c_compile_context" for item in report["diagnostics"]
            )
        )

    def test_explicit_c_language_lends_a_c_context_regardless_of_the_suffix(self):
        project = self.project
        self.write_point()
        project.write(
            "client.cpp", '#include "z_point.h"\nint main() { return z_point_x(0); }\n'
        )
        self.config()
        point, interface, _ = self.point_commands()
        client = project.command("client.cpp", "-x", "c", driver="cc")
        report = self.project.check([point, interface, client], 0)
        self.assertEqual(report["status"], "passed")
        self.assertTrue(report["checks"]["procedural_interface"]["complete"])

    def test_fragment_headers_of_an_interface_component_are_not_parsed_alone(self):
        project = self.project
        self.write_point()
        # The fragment only serves C++ clients of the interface.
        project.write(
            "include/z_point.inl",
            "inline int z_point_twice(const z_point *p) { return 2 * p->x(); }\n",
        )
        project.write(
            "src/z_point.cpp",
            '#include "z_point.h"\n#include "point.hpp"\n#include "z_point.inl"\n'
            "z_point *z_point_create(int x) { return new geo::Point(x); }\n"
            "int z_point_x(const z_point *object) { return object->x(); }\n"
            "void z_point_destroy(z_point *object) { delete object; }\n",
        )
        self.config(
            components=(
                '[components.z_point]\nheaders = ["include/z_point.h", "include/z_point.inl"]\n'
                'sources = ["src/z_point.cpp"]\n[components.point]\n'
                'headers = ["include/point.hpp"]\nsources = ["src/point.cpp"]\n'
            )
        )
        report = self.project.check(self.point_commands(), 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["checks"]["procedural_interface"]["expected_files"], 5)

    def test_interface_layer_must_name_declared_components(self):
        project = self.project
        project.write("include/z_point.h", "#pragma once\n")
        project.write("include/point.hpp", "#pragma once\n")
        project.config(
            """
[checks.procedural_interface]
[procedural_interfaces.geometry]
components = { z_point = "point" }
[components.z_point]
headers = ["include/z_point.h"]
"""
        )
        report = project.check([], 2)
        (error,) = [
            item for item in report["diagnostics"] if item["code"] == "run_error"
        ]
        self.assertIn(
            "procedural_interfaces.geometry.components.z_point", error["message"]
        )
        self.assertIn("declared component", error["message"])


if __name__ == "__main__":
    unittest.main()
