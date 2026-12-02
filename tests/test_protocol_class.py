import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


class ProtocolClassTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def write_shape(
        self,
        declaration="virtual ~Shape();",
        members="",
        extra="",
        source='#include "shape.hpp"\nnamespace geo {\nShape::~Shape() {}\n}\n',
    ):
        project = self.project
        project.write(
            "include/shape.hpp",
            "#pragma once\nnamespace geo {\nclass Point;\nclass Shape {\npublic:\n"
            f"    {declaration}\n    virtual Point origin() const = 0;\n"
            f"{members}}};\n{extra}}}\n",
        )
        project.write("src/shape.cpp", source)

    def config(self, protocols, components=None, selected=None):
        if components is None:
            components = (
                '[components.shapes]\nheaders = ["include/shape.hpp"]\n'
                'sources = ["src/shape.cpp"]\n'
            )
        enabled = "" if selected is None else f'components = ["{selected}"]\n'
        self.project.config(
            "[checks.protocol_class]\n" + enabled + protocols + components
        )

    def shape_command(self):
        return [self.project.command("src/shape.cpp")]

    def findings(self, report, kind):
        return [
            finding
            for finding in report["findings"]
            if finding["evidence"][0]["kind"] == kind
        ]

    def test_valid_protocol_class_passes(self):
        self.write_shape()
        self.config('[protocols]\nshapes = ["geo::Shape"]\n')
        report = self.project.check(self.shape_command(), 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(
            report["checks"]["protocol_class"],
            {
                "sections": ["1.7.5", "3.11.7"],
                "components": ["shapes"],
                "expected_files": 2,
                "covered_files": 2,
                "complete": True,
            },
        )

    def test_valid_inheritance_chain_passes(self):
        project = self.project
        project.write(
            "include/base.hpp",
            "#pragma once\nnamespace geo {\nclass Base {\npublic:\n"
            "    virtual ~Base();\n    virtual int id() const = 0;\n};\n}\n",
        )
        project.write(
            "src/base.cpp",
            '#include "base.hpp"\nnamespace geo { Base::~Base() {} }\n',
        )
        project.write(
            "include/derived.hpp",
            '#pragma once\n#include "base.hpp"\nnamespace geo {\n'
            "class Derived : public Base {\npublic:\n    virtual ~Derived();\n"
            "    virtual int size() const = 0;\n};\n}\n",
        )
        project.write(
            "src/derived.cpp",
            '#include "derived.hpp"\nnamespace geo { Derived::~Derived() {} }\n',
        )
        self.config(
            '[protocols]\nbase = ["geo::Base"]\nderived = ["geo::Derived"]\n',
            components='[components.base]\nheaders = ["include/base.hpp"]\n'
            'sources = ["src/base.cpp"]\n[components.derived]\n'
            'headers = ["include/derived.hpp"]\nsources = ["src/derived.cpp"]\n',
        )
        report = self.project.check(
            [
                project.command("src/base.cpp"),
                project.command("src/derived.cpp"),
            ],
            0,
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])

    def test_unmarked_abstract_class_is_not_checked(self):
        self.write_shape(declaration="virtual ~Shape();", members="    int d_value;\n")
        self.config("")
        report = self.project.check(self.shape_command(), 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])

    def test_data_member_is_reported(self):
        self.write_shape(members="    int d_value;\n")
        self.config('[protocols]\nshapes = ["geo::Shape"]\n')
        report = self.project.check(self.shape_command(), 1)
        findings = self.findings(report, "data_member")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["component"], "shapes")
        self.assertEqual(findings[0]["evidence"][0]["member"]["name"], "d_value")
        self.assertEqual(
            findings[0]["location"]["file"], self.project.path("include/shape.hpp")
        )
        self.assertEqual(findings[0]["location"]["line"], 8)

    def test_non_pure_member_function_is_reported(self):
        self.write_shape(members="    int size() const { return 0; }\n")
        self.config('[protocols]\nshapes = ["geo::Shape"]\n')
        report = self.project.check(self.shape_command(), 1)
        findings = self.findings(report, "non_pure_function")
        self.assertEqual(len(findings), 1)
        self.assertEqual(
            findings[0]["evidence"][0]["function"]["spelling"], "geo::Shape::size"
        )
        self.assertEqual(findings[0]["location"]["line"], 8)

    def test_inline_destructor_is_reported(self):
        self.write_shape(
            declaration="virtual ~Shape() {}",
            source='#include "shape.hpp"\n',
        )
        self.config('[protocols]\nshapes = ["geo::Shape"]\n')
        report = self.project.check(self.shape_command(), 1)
        findings = self.findings(report, "destructor_inline")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["component"], "shapes")

    def test_defaulted_destructor_in_the_header_is_reported(self):
        self.write_shape(
            declaration="virtual ~Shape() = default;",
            source='#include "shape.hpp"\n',
        )
        self.config('[protocols]\nshapes = ["geo::Shape"]\n')
        report = self.project.check(self.shape_command(), 1)
        findings = self.findings(report, "destructor_inline")
        self.assertEqual(len(findings), 1)

    def test_non_virtual_destructor_is_reported(self):
        self.write_shape(declaration="~Shape();")
        self.config('[protocols]\nshapes = ["geo::Shape"]\n')
        report = self.project.check(self.shape_command(), 1)
        findings = self.findings(report, "destructor_not_virtual")
        self.assertEqual(len(findings), 1)

    def test_missing_destructor_is_reported(self):
        self.write_shape(declaration="", source='#include "shape.hpp"\n')
        self.config('[protocols]\nshapes = ["geo::Shape"]\n')
        report = self.project.check(self.shape_command(), 1)
        findings = self.findings(report, "missing_destructor")
        self.assertEqual(len(findings), 1)

    def test_destructor_defined_in_another_component_is_reported(self):
        project = self.project
        project.write(
            "include/shape.hpp",
            "#pragma once\nnamespace geo {\nclass Shape {\npublic:\n"
            "    virtual ~Shape();\n    virtual int size() const = 0;\n};\n}\n",
        )
        project.write(
            "src/other.cpp",
            '#include "shape.hpp"\nnamespace geo { Shape::~Shape() {} }\n',
        )
        self.config(
            '[protocols]\nshapes = ["geo::Shape"]\n',
            components='[components.shapes]\nheaders = ["include/shape.hpp"]\n'
            '[components.other]\nsources = ["src/other.cpp"]\n',
            selected="shapes",
        )
        report = self.project.check([project.command("src/other.cpp")], 1)
        findings = self.findings(report, "destructor_wrong_component")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["evidence"][0]["definition"]["component"], "other")

    def test_unresolved_destructor_is_a_gap(self):
        self.write_shape()
        self.config('[protocols]\nshapes = ["geo::Shape"]\n')
        # The header is observed, but no translation unit defines the destructor.
        client = self.project.command("include/shape.hpp")
        report = self.project.check([client], 2)
        self.assertEqual(report["findings"], [])
        gaps = [
            diagnostic
            for diagnostic in report["diagnostics"]
            if diagnostic["code"] == "destructor_unresolved"
        ]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["rule"], "protocol_class")
        self.assertFalse(report["checks"]["protocol_class"]["complete"])

    def test_base_with_data_member_makes_derived_not_a_protocol(self):
        project = self.project
        project.write(
            "include/base.hpp",
            "#pragma once\nnamespace geo {\nclass Base {\npublic:\n"
            "    virtual ~Base();\n    virtual int id() const = 0;\n    int d_value;\n};\n}\n",
        )
        project.write(
            "src/base.cpp",
            '#include "base.hpp"\nnamespace geo { Base::~Base() {} }\n',
        )
        project.write(
            "include/shape.hpp",
            '#pragma once\n#include "base.hpp"\nnamespace geo {\n'
            "class Shape : public Base {\npublic:\n    virtual ~Shape();\n"
            "    virtual int size() const = 0;\n};\n}\n",
        )
        project.write(
            "src/shape.cpp",
            '#include "shape.hpp"\nnamespace geo { Shape::~Shape() {} }\n',
        )
        self.config(
            '[protocols]\nshapes = ["geo::Shape"]\n',
            components='[components.shapes]\nheaders = ["include/shape.hpp"]\n'
            'sources = ["src/shape.cpp"]\n[components.base]\n'
            'headers = ["include/base.hpp"]\nsources = ["src/base.cpp"]\n',
            selected="shapes",
        )
        report = self.project.check(
            [
                project.command("src/base.cpp"),
                project.command("src/shape.cpp"),
            ],
            1,
        )
        findings = self.findings(report, "base_not_protocol")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["component"], "shapes")
        self.assertEqual(findings[0]["evidence"][0]["base"]["name"], "Base")
        problem = findings[0]["evidence"][0]["problems"][0]
        self.assertEqual(problem["kind"], "data_member")
        self.assertEqual(
            problem["location"]["file"], self.project.path("include/base.hpp")
        )

    def test_transitive_non_protocol_base_is_reported(self):
        project = self.project
        project.write(
            "include/bad.hpp",
            "#pragma once\nnamespace geo {\nclass Bad {\npublic:\n"
            "    virtual ~Bad();\n    virtual int id() const = 0;\n    int d_value;\n};\n}\n",
        )
        project.write(
            "src/bad.cpp",
            '#include "bad.hpp"\nnamespace geo { Bad::~Bad() {} }\n',
        )
        project.write(
            "include/mid.hpp",
            '#pragma once\n#include "bad.hpp"\nnamespace geo {\n'
            "class Mid : public Bad {\npublic:\n    virtual ~Mid();\n"
            "    virtual int size() const = 0;\n};\n}\n",
        )
        project.write(
            "src/mid.cpp",
            '#include "mid.hpp"\nnamespace geo { Mid::~Mid() {} }\n',
        )
        project.write(
            "include/shape.hpp",
            '#pragma once\n#include "mid.hpp"\nnamespace geo {\n'
            "class Shape : public Mid {\npublic:\n    virtual ~Shape();\n"
            "    virtual int area() const = 0;\n};\n}\n",
        )
        project.write(
            "src/shape.cpp",
            '#include "shape.hpp"\nnamespace geo { Shape::~Shape() {} }\n',
        )
        self.config(
            '[protocols]\nshapes = ["geo::Shape"]\n',
            components='[components.shapes]\nheaders = ["include/shape.hpp"]\n'
            'sources = ["src/shape.cpp"]\n[components.lib]\n'
            'headers = ["include/bad.hpp", "include/mid.hpp"]\n'
            'sources = ["src/bad.cpp", "src/mid.cpp"]\n',
            selected="shapes",
        )
        report = self.project.check(
            [
                project.command("src/bad.cpp"),
                project.command("src/mid.cpp"),
                project.command("src/shape.cpp"),
            ],
            1,
        )
        findings = self.findings(report, "base_not_protocol")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["evidence"][0]["base"]["name"], "Mid")
        self.assertEqual(
            findings[0]["evidence"][0]["problems"][0]["kind"], "base_not_protocol"
        )

    def test_unresolved_base_is_a_gap(self):
        project = self.project
        project.write(
            "include/external.hpp",
            "#pragma once\nnamespace geo {\nclass External {\npublic:\n"
            "    virtual ~External();\n    virtual int id() const = 0;\n};\n}\n",
        )
        project.write(
            "include/shape.hpp",
            '#pragma once\n#include "external.hpp"\nnamespace geo {\n'
            "class Shape : public External {\npublic:\n    virtual ~Shape();\n"
            "    virtual int size() const = 0;\n};\n}\n",
        )
        project.write(
            "src/shape.cpp",
            '#include "shape.hpp"\nnamespace geo { Shape::~Shape() {} }\n',
        )
        self.config('[protocols]\nshapes = ["geo::Shape"]\n')
        report = self.project.check(self.shape_command(), 2)
        self.assertEqual(report["findings"], [])
        gaps = [
            diagnostic
            for diagnostic in report["diagnostics"]
            if diagnostic["code"] == "base_unresolved"
        ]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["subject"], "External")

    def test_marked_protocol_not_observed_is_a_gap(self):
        self.write_shape()
        self.config('[protocols]\nshapes = ["geo::Missing"]\n')
        report = self.project.check(self.shape_command(), 2)
        gaps = [
            diagnostic
            for diagnostic in report["diagnostics"]
            if diagnostic["code"] == "protocol_unobserved"
        ]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["field"], "protocols.shapes")


if __name__ == "__main__":
    unittest.main()
