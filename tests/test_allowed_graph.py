import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


class AllowedGraphTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def headers(self, *names):
        for name in names:
            self.project.write(f"include/{name}", "#pragma once\n")

    def header(self, name, *includes):
        self.project.write(
            f"include/{name}",
            "#pragma once\n" + "".join(f'#include "{target}"\n' for target in includes),
        )

    def source(self, name, *includes):
        self.project.write(
            name,
            "".join(f'#include "{target}"\n' for target in includes) + "int token;\n",
        )

    def graph(self, report, kind, level):
        return report["dependencies"][kind][level]

    # Figure 2-62: the allowed package dependencies form a cycle although no
    # component includes another.
    CYCLIC_PACKAGES = """
[checks.dependency_graph]
[components.c_w]
headers = ["include/c_w.h"]
package = "pkgc"
[components.c_z]
headers = ["include/c_z.h"]
package = "pkgc"
[components.b_x]
headers = ["include/b_x.h"]
package = "pkgb"
[components.a_y]
headers = ["include/a_y.h"]
package = "pkga"
[packages.pkgc]
group = "bal"
allow = ["pkgb"]
[packages.pkgb]
group = "bal"
allow = ["pkga"]
[packages.pkga]
group = "bal"
allow = ["pkgc"]
[package_groups.bal]
"""

    def test_declared_cycle_is_reported_without_actual_includes(self):
        self.project.config(self.CYCLIC_PACKAGES)
        self.headers("c_w.h", "c_z.h", "b_x.h", "a_y.h")
        self.project.write(
            "main.cpp",
            '#include "c_w.h"\n#include "c_z.h"\n#include "b_x.h"\n#include "a_y.h"\n',
        )
        report = self.project.check([self.project.command("main.cpp")], 1)
        self.assertEqual(report["status"], "violations")
        self.assertEqual(report["checks"]["dependency_graph"]["complete"], True)
        # The observed graph keeps its own evidence: nothing is included.
        observed = self.graph(report, "observed", "package")
        self.assertEqual(observed["edges"], [])
        self.assertEqual(observed["cycles"], [])
        allowed = self.graph(report, "allowed", "package")
        self.assertEqual(
            allowed["nodes"],
            {
                "pkga": {"group": "bal"},
                "pkgb": {"group": "bal"},
                "pkgc": {"group": "bal"},
            },
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"])
                for edge in allowed["edges"]
            ],
            [
                (
                    "pkga",
                    "pkgc",
                    {
                        "field": "packages.pkga.allow[0]",
                        "access": {"kind": "full"},
                    },
                ),
                (
                    "pkgb",
                    "pkga",
                    {
                        "field": "packages.pkgb.allow[0]",
                        "access": {"kind": "full"},
                    },
                ),
                (
                    "pkgc",
                    "pkgb",
                    {
                        "field": "packages.pkgc.allow[0]",
                        "access": {"kind": "full"},
                    },
                ),
            ],
        )
        self.assertEqual(
            allowed["cycles"],
            [
                {
                    "members": ["pkga", "pkgb", "pkgc"],
                    "cycle": ["pkga", "pkgc", "pkgb", "pkga"],
                }
            ],
        )
        self.assertEqual(
            allowed["levels"],
            {
                "basis": "declared",
                "values": {},
                "unlevelized": {
                    "cycle": ["pkga", "pkgb", "pkgc"],
                    "depends_on_cycle": [],
                    "undeclared": [],
                    "depends_on_undeclared": [],
                },
            },
        )
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], "dependency_graph")
        self.assertEqual(finding["sections"], ["1.10", "2.2.24", "2.8", "2.9", "2.16"])
        self.assertEqual(finding["component"], "a_y")
        self.assertEqual(
            finding["location"],
            {
                "file": str(self.project.root / "cpp-arch-check.toml"),
                "field": "packages.pkga.allow[0]",
            },
        )
        self.assertEqual(
            finding["message"],
            "Declared dependencies form a cycle between packages of a package group.",
        )
        (evidence,) = finding["evidence"]
        self.assertEqual(evidence["level"], "package")
        self.assertEqual(evidence["members"], ["pkga", "pkgb", "pkgc"])
        self.assertEqual(evidence["cycle"], ["pkga", "pkgc", "pkgb", "pkga"])
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"]["field"])
                for edge in evidence["edges"]
            ],
            [
                ("pkga", "pkgc", "packages.pkga.allow[0]"),
                ("pkgc", "pkgb", "packages.pkgc.allow[0]"),
                ("pkgb", "pkga", "packages.pkgb.allow[0]"),
            ],
        )
        self.assertEqual(evidence["compile_entries"], [])


    def test_acyclic_declarations_are_leveled_and_omissions_are_not(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.scanner]
headers = ["include/balpu/balpu_scanner.h"]
package = "balpu"
allow = []
[components.parser]
headers = ["include/balpu/balpu_parser.h"]
sources = ["balpu_parser.cpp"]
package = "balpu"
allow = ["scanner"]
[components.codec]
headers = ["include/baled/baled_codec.h"]
package = "baled"
[packages.balpu]
group = "bal"
allow = []
[packages.baled]
group = "bal"
allow = ["balpu"]
[package_groups.bal]
allow = ["zlib"]
[packages.zlib]
[release_units.zlib]
kind = "third_party"
[components.main]
sources = ["app/main.cpp"]
package = "app"
[packages.app]
allow = ["bal"]
"""
        )
        self.headers("balpu/balpu_scanner.h", "zlib/zlib.h")
        self.header("balpu/balpu_parser.h", "balpu_scanner.h")
        self.header("baled/baled_codec.h", "balpu/balpu_parser.h")
        self.source("balpu_parser.cpp", "balpu/balpu_parser.h")
        self.source("app/main.cpp", "baled/baled_codec.h")
        report = self.project.check(
            [
                self.project.command("balpu_parser.cpp"),
                self.project.command("app/main.cpp"),
            ],
            0,
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        # The observed graph is shown on its own with ticket 08's levels.
        self.assertEqual(
            self.graph(report, "observed", "component")["levels"]["values"],
            {"scanner": 1, "parser": 2, "codec": 3, "main": 4},
        )
        component = self.graph(report, "allowed", "component")
        self.assertEqual(
            component["nodes"],
            {
                "codec": {"package": "baled"},
                "main": {"package": "app"},
                "parser": {"package": "balpu"},
                "scanner": {"package": "balpu"},
            },
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"]["field"])
                for edge in component["edges"]
            ],
            [("parser", "scanner", "components.parser.allow[0]")],
        )
        # An explicit empty list makes scanner a leaf; the omitted policies of
        # codec and main leave them without a level.
        self.assertEqual(
            component["levels"],
            {
                "basis": "declared",
                "values": {"scanner": 1, "parser": 2},
                "unlevelized": {
                    "cycle": [],
                    "depends_on_cycle": [],
                    "undeclared": ["codec", "main"],
                    "depends_on_undeclared": [],
                },
            },
        )
        package = self.graph(report, "allowed", "package")
        self.assertEqual(
            package["nodes"],
            {"baled": {"group": "bal"}, "balpu": {"group": "bal"}},
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"])
                for edge in package["edges"]
            ],
            [
                (
                    "baled",
                    "balpu",
                    {
                        "field": "packages.baled.allow[0]",
                        "access": {"kind": "full"},
                    },
                )
            ],
        )
        self.assertEqual(
            package["levels"],
            {
                "basis": "declared",
                "values": {"balpu": 1, "baled": 2},
                "unlevelized": {
                    "cycle": [],
                    "depends_on_cycle": [],
                    "undeclared": [],
                    "depends_on_undeclared": [],
                },
            },
        )
        unit = self.graph(report, "allowed", "release_unit")
        self.assertEqual(
            unit["nodes"],
            {
                "app": {"kind": "library", "packages": ["app"]},
                "bal": {"kind": "library", "packages": ["baled", "balpu"]},
                "zlib": {"kind": "third_party", "packages": ["zlib"]},
            },
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"]["field"])
                for edge in unit["edges"]
            ],
            [
                ("app", "bal", "packages.app.allow[0]"),
                ("bal", "zlib", "package_groups.bal.allow[0]"),
            ],
        )
        # zlib is third-party: it counts as given even without a policy.
        self.assertEqual(
            unit["levels"],
            {
                "basis": "declared",
                "values": {"zlib": 0, "bal": 1, "app": 2},
                "unlevelized": {
                    "cycle": [],
                    "depends_on_cycle": [],
                    "undeclared": [],
                    "depends_on_undeclared": [],
                },
            },
        )


    def test_virtual_edge_keeps_the_hierarchy_without_granting_access(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.low]
headers = ["include/low.h"]
package = "plow"
[components.mid_api]
headers = ["include/mid_api.h"]
package = "pmid"
[package_groups.mid]
allow = [{ unit = "plow", virtual = true }]
[packages.pmid]
group = "mid"
[components.high]
headers = ["include/high.h"]
package = "phigh"
[packages.plow]
allow = []
[packages.phigh]
allow = ["mid"]
"""
        )
        self.headers("low.h", "mid_api.h", "high.h")
        self.project.write(
            "main.cpp",
            '#include "low.h"\n#include "mid_api.h"\n#include "high.h"\n',
        )
        report = self.project.check([self.project.command("main.cpp")], 0)
        self.assertEqual(report["findings"], [])
        unit = self.graph(report, "allowed", "release_unit")
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"])
                for edge in unit["edges"]
            ],
            [
                (
                    "mid",
                    "plow",
                    {
                        "field": "package_groups.mid.allow[0]",
                        "access": {"kind": "virtual"},
                    },
                ),
                (
                    "phigh",
                    "mid",
                    {
                        "field": "packages.phigh.allow[0]",
                        "access": {"kind": "full"},
                    },
                ),
            ],
        )
        # A virtual dependency is still an edge: mid sits above plow.
        self.assertEqual(unit["levels"]["values"], {"plow": 1, "mid": 2, "phigh": 3})
        self.assertEqual(
            unit["levels"]["unlevelized"],
            {
                "cycle": [],
                "depends_on_cycle": [],
                "undeclared": [],
                "depends_on_undeclared": [],
            },
        )

    def test_virtual_edge_closes_a_cycle_and_narrowed_grants_are_reported(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.low]
headers = ["include/low.h"]
package = "plow"
[components.mid_api]
headers = ["include/mid_api.h"]
package = "pmid"
[components.mid_impl]
headers = ["include/mid_impl.h"]
package = "pmid"
[components.other]
headers = ["include/other.h"]
package = "pother"
[package_groups.mid]
allow = [{ unit = "plow", virtual = true }]
[packages.pmid]
group = "mid"
allow = [{ unit = "pother", components = ["other"] }]
[packages.pother]
group = "mid"
allow = []
[components.high]
headers = ["include/high.h"]
package = "phigh"
[packages.plow]
allow = ["mid"]
[packages.phigh]
allow = [{ unit = "mid", packages = ["pmid"], components = ["other"] }]
"""
        )
        self.headers("low.h", "mid_api.h", "mid_impl.h", "other.h", "high.h")
        self.project.write(
            "main.cpp",
            '#include "low.h"\n#include "mid_api.h"\n#include "mid_impl.h"\n'
            '#include "other.h"\n#include "high.h"\n',
        )
        report = self.project.check([self.project.command("main.cpp")], 1)
        self.assertEqual(report["status"], "violations")
        unit = self.graph(report, "allowed", "release_unit")
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"])
                for edge in unit["edges"]
            ],
            [
                (
                    "mid",
                    "plow",
                    {
                        "field": "package_groups.mid.allow[0]",
                        "access": {"kind": "virtual"},
                    },
                ),
                (
                    "phigh",
                    "mid",
                    {
                        "field": "packages.phigh.allow[0]",
                        "access": {
                            "kind": "partial",
                            "packages": ["pmid"],
                            "components": ["other"],
                        },
                    },
                ),
                (
                    "plow",
                    "mid",
                    {
                        "field": "packages.plow.allow[0]",
                        "access": {"kind": "full"},
                    },
                ),
            ],
        )
        self.assertEqual(
            unit["cycles"],
            [{"members": ["mid", "plow"], "cycle": ["mid", "plow", "mid"]}],
        )
        self.assertEqual(
            unit["levels"],
            {
                "basis": "declared",
                "values": {},
                "unlevelized": {
                    "cycle": ["mid", "plow"],
                    "depends_on_cycle": ["phigh"],
                    "undeclared": [],
                    "depends_on_undeclared": [],
                },
            },
        )
        # Packages narrow to components only.
        package = self.graph(report, "allowed", "package")
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"])
                for edge in package["edges"]
            ],
            [
                (
                    "pmid",
                    "pother",
                    {
                        "field": "packages.pmid.allow[0]",
                        "access": {
                            "kind": "partial",
                            "packages": [],
                            "components": ["other"],
                        },
                    },
                )
            ],
        )
        self.assertEqual(package["levels"]["values"], {"pother": 1, "pmid": 2})
        self.assertEqual(
            self.graph(report, "allowed", "component")["levels"]["unlevelized"],
            {
                "cycle": [],
                "depends_on_cycle": [],
                "undeclared": ["high", "low", "mid_api", "mid_impl", "other"],
                "depends_on_undeclared": [],
            },
        )
        (finding,) = report["findings"]
        self.assertEqual(
            finding["message"],
            "Declared dependencies form a cycle between release units.",
        )
        self.assertEqual(finding["component"], "mid_api")
        self.assertEqual(
            finding["location"],
            {
                "file": str(self.project.root / "cpp-arch-check.toml"),
                "field": "package_groups.mid.allow[0]",
            },
        )
        (evidence,) = finding["evidence"]
        self.assertEqual(evidence["level"], "release_unit")
        self.assertEqual(
            [
                (
                    edge["source"],
                    edge["target"],
                    edge["declaration"]["access"]["kind"],
                )
                for edge in evidence["edges"]
            ],
            [("mid", "plow", "virtual"), ("plow", "mid", "full")],
        )


    def test_invalid_dependency_references_are_configuration_errors(self):
        # Slots: util's, pu's, g's and extra's allow.
        base = """
[checks.dependency_graph]
[components.util]
headers = ["include/util.h"]
package = "pu"
%s
[components.peer]
headers = ["include/peer.h"]
package = "pu"
[components.other]
headers = ["include/other.h"]
package = "pv"
[packages.pu]
group = "g"
%s
[packages.pv]
group = "g"
[package_groups.g]
%s
[packages.extra]
%s
"""
        component = "components.util.allow"
        package = "packages.pu.allow"
        group = "package_groups.g.allow"
        # Slots: util (0), pu (1), g (2) and extra (3).
        cases = [
            (f"{component} must be an array", 0, 'allow = "peer"'),
            (f"{component}[0] must be a nonempty unit name", 0, 'allow = [""]'),
            (f"{component}[0] must be a TOML table", 0, "allow = [1]"),
            (
                f"{component}[0].unit must be a nonempty string",
                0,
                "allow = [{ virtual = true }]",
            ),
            (
                f"{component}[0].virtual must be a boolean",
                0,
                'allow = [{ unit = "peer", virtual = "yes" }]',
            ),
            (
                f"{component}[0] has unknown fields: scope",
                0,
                'allow = [{ unit = "peer", scope = ["x"] }]',
            ),
            (
                f"{component}[0] must name a component of the same package",
                0,
                'allow = ["nosuch"]',
            ),
            (
                f"{component}[0] must name a component of the same package",
                0,
                'allow = ["other"]',
            ),
            (f"{component}[0] must not name util itself", 0, 'allow = ["util"]'),
            (
                f"{component}[1] must not name peer again",
                0,
                'allow = ["peer", "peer"]',
            ),
            (
                f"{component}[0] cannot narrow access to packages",
                0,
                'allow = [{ unit = "peer", packages = ["pu"] }]',
            ),
            (
                f"{component}[0] cannot narrow access to a component",
                0,
                'allow = [{ unit = "peer", components = ["peer"] }]',
            ),
            (
                f"{component}[0] cannot be virtual and narrow access",
                0,
                'allow = [{ unit = "peer", virtual = true, components = ["peer"] }]',
            ),
            (
                f"{package}[0] must name a package of the same package group",
                1,
                'allow = ["nosuch"]',
            ),
            (
                f"{package}[0] must name a package of the same package group",
                1,
                'allow = ["g"]',
            ),
            (f"{package}[0] must not name pu itself", 1, 'allow = ["pu"]'),
            (
                f"{package}[0] cannot narrow access to packages",
                1,
                'allow = [{ unit = "pv", packages = ["pv"] }]',
            ),
            (
                f"{package}[0].components must name a component of pv",
                1,
                'allow = [{ unit = "pv", components = ["util"] }]',
            ),
            (f"{group}[0] must name a release unit", 2, 'allow = ["pu"]'),
            (f"{group}[0] must not name g itself", 2, 'allow = ["g"]'),
            (
                f"{group}[0].packages must name a package of extra",
                2,
                'allow = [{ unit = "extra", packages = ["pu"] }]',
            ),
            (
                f"{group}[0].components must name a component of extra",
                2,
                'allow = [{ unit = "extra", components = ["util"] }]',
            ),
            (
                f"{group}[0].packages must be an array of nonempty strings",
                2,
                'allow = [{ unit = "extra", packages = [1] }]',
            ),
            (
                "packages.extra.allow[0] must name a release unit",
                3,
                'allow = ["pu"]',
            ),
        ]
        for message, slot, declaration in cases:
            with self.subTest(message=message):
                sections = [""] * 4
                sections[slot] = declaration
                self.project.config(base % tuple(sections))
                report = self.project.check([], 2)
                self.assertEqual(report["status"], "error")
                self.assertEqual(
                    [(item["code"], item["message"]) for item in report["diagnostics"]],
                    [("run_error", message)],
                )

    def test_component_cycle_is_anchored_to_a_selected_component(self):
        self.project.config(
            """
[checks.dependency_graph]
components = ["b"]
[components.a]
headers = ["include/a.h"]
package = "p"
allow = ["b"]
[components.b]
headers = ["include/b.h"]
package = "p"
allow = ["a"]
[packages.p]
"""
        )
        self.headers("a.h", "b.h")
        self.project.write("main.cpp", '#include "a.h"\n#include "b.h"\n')
        report = self.project.check([self.project.command("main.cpp")], 1)
        component = self.graph(report, "allowed", "component")
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"]["field"])
                for edge in component["edges"]
            ],
            [
                ("a", "b", "components.a.allow[0]"),
                ("b", "a", "components.b.allow[0]"),
            ],
        )
        self.assertEqual(
            component["cycles"], [{"members": ["a", "b"], "cycle": ["a", "b", "a"]}]
        )
        self.assertEqual(
            component["levels"]["unlevelized"],
            {
                "cycle": ["a", "b"],
                "depends_on_cycle": [],
                "undeclared": [],
                "depends_on_undeclared": [],
            },
        )
        # The observed component graph has no cycle and no other rule fires.
        self.assertEqual(self.graph(report, "observed", "component")["cycles"], [])
        (finding,) = report["findings"]
        self.assertEqual(
            finding["message"],
            "Declared dependencies form a cycle between components of a package.",
        )
        self.assertEqual(finding["component"], "b")
        self.assertEqual(
            finding["location"],
            {
                "file": str(self.project.root / "cpp-arch-check.toml"),
                "field": "components.b.allow[0]",
            },
        )
        self.assertEqual(finding["evidence"][0]["cycle"], ["b", "a", "b"])

    def test_cycle_among_units_without_components_is_a_violation(self):
        self.project.config(
            """
[checks.component_cycles]
[checks.dependency_graph]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
allow = ["extra"]
[packages.extra]
allow = ["extra2"]
[packages.extra2]
allow = ["extra"]
[components.left]
headers = ["include/l.h"]
package = "pq"
[components.right]
headers = ["include/r.h"]
package = "pq"
[packages.pq]
"""
        )
        self.headers("util.h")
        self.header("l.h", "r.h")
        self.header("r.h", "l.h")
        self.project.write("main.cpp", '#include "util.h"\n#include "l.h"\n')
        report = self.project.check([self.project.command("main.cpp")], 1)
        self.assertEqual(report["status"], "violations")
        self.assertEqual(report["checks"]["dependency_graph"]["complete"], True)
        # The cycle is in the graph data ...
        unit = self.graph(report, "allowed", "release_unit")
        self.assertEqual(
            unit["nodes"],
            {
                "extra": {"kind": "library", "packages": ["extra"]},
                "extra2": {"kind": "library", "packages": ["extra2"]},
                "pq": {"kind": "library", "packages": ["pq"]},
                "pu": {"kind": "library", "packages": ["pu"]},
            },
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"]["field"])
                for edge in unit["edges"]
            ],
            [
                ("extra", "extra2", "packages.extra.allow[0]"),
                ("extra2", "extra", "packages.extra2.allow[0]"),
                ("pu", "extra", "packages.pu.allow[0]"),
            ],
        )
        self.assertEqual(
            unit["cycles"],
            [
                {
                    "members": ["extra", "extra2"],
                    "cycle": ["extra", "extra2", "extra"],
                }
            ],
        )
        # ... and, with the rule enabled for every component, a confirmed
        # finding: sections 2.8.2 and 2.9.1 forbid the declared cycle itself.
        self.assertEqual(
            [item["rule"] for item in report["findings"]],
            ["component_cycles", "dependency_graph"],
        )
        metadata = report["findings"][1]
        self.assertIsNone(metadata["component"])
        self.assertEqual(
            sorted(metadata),
            ["component", "evidence", "location", "message", "rule", "sections"],
        )
        self.assertEqual(
            metadata["location"],
            {
                "file": str(self.project.root / "cpp-arch-check.toml"),
                "field": "packages.extra.allow[0]",
            },
        )
        self.assertEqual(
            metadata["message"],
            "Declared dependencies form a cycle between release units.",
        )
        (evidence,) = metadata["evidence"]
        self.assertEqual(
            (evidence["level"], evidence["members"], evidence["cycle"]),
            ("release_unit", ["extra", "extra2"], ["extra", "extra2", "extra"]),
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"], edge["declaration"]["field"])
                for edge in evidence["edges"]
            ],
            [
                ("extra", "extra2", "packages.extra.allow[0]"),
                ("extra2", "extra", "packages.extra2.allow[0]"),
            ],
        )
        self.assertEqual(evidence["compile_entries"], [])
        # Source findings keep their keys and sort next to metadata-only ones.
        source = report["findings"][0]
        self.assertEqual(source["component"], "left")
        self.assertEqual(
            sorted(source), sorted(metadata)
        )

    def test_explicit_component_filter_limits_metadata_findings(self):
        base = """
[checks.dependency_graph]
components = ["util"]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
allow = ["extra"]
[packages.extra]
allow = [%s]
[packages.extra2]
allow = ["extra"]
[components.other]
headers = ["include/o.h"]
package = "pq"
[packages.pq]
"""
        self.headers("util.h", "o.h")
        self.project.write("main.cpp", '#include "util.h"\n#include "o.h"\n')
        # No selected component sits on the extra/extra2 cycle: the filter
        # keeps it out of the findings, as for observed aggregate cycles.
        self.project.config(base % '"extra2"')
        report = self.project.check([self.project.command("main.cpp")], 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            [
                item["members"]
                for item in self.graph(report, "allowed", "release_unit")["cycles"]
            ],
            [["extra", "extra2"]],
        )
        # A cycle through pu holds the selected component and is anchored to
        # it even though the other unit owns no component.
        self.project.config(base % '"pu"')
        report = self.project.check([self.project.command("main.cpp")], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "util")
        self.assertEqual(
            finding["location"],
            {
                "file": str(self.project.root / "cpp-arch-check.toml"),
                "field": "packages.pu.allow[0]",
            },
        )
        self.assertEqual(finding["evidence"][0]["cycle"], ["pu", "extra", "pu"])

    def test_configuration_without_declarations_reports_an_empty_allowed_graph(self):
        self.project.config(
            """
[checks.dependency_graph]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
group = "g"
[package_groups.g]
[components.app]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
"""
        )
        self.headers("util.h")
        self.source("app.cpp", "util.h")
        report = self.project.check([self.project.command("app.cpp")], 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(
            self.graph(report, "observed", "release_unit")["levels"]["values"],
            {"g": 1, "papp": 2},
        )
        for level, undeclared in (
            ("component", ["app", "util"]),
            ("package", ["pu"]),
            ("release_unit", ["g", "papp"]),
        ):
            with self.subTest(level=level):
                allowed = self.graph(report, "allowed", level)
                self.assertEqual(allowed["edges"], [])
                self.assertEqual(allowed["cycles"], [])
                self.assertEqual(
                    allowed["levels"],
                    {
                        "basis": "declared",
                        "values": {},
                        "unlevelized": {
                            "cycle": [],
                            "depends_on_cycle": [],
                            "undeclared": undeclared,
                            "depends_on_undeclared": [],
                        },
                    },
                )


if __name__ == "__main__":
    unittest.main()
