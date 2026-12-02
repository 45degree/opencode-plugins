import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


class IncludePolicyTest(unittest.TestCase):
    """Actual direct includes judged against the declared access policy."""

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

    def path(self, name):
        return str(self.project.root / name)

    def test_explicit_empty_list_forbids_cross_unit_includes(self):
        self.project.config(
            """
[checks.include_policy]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
allow = []
[components.app]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = []
"""
        )
        self.headers("util.h")
        self.source("app.cpp", "util.h")
        report = self.project.check([self.project.command("app.cpp")], 1)
        self.assertEqual(report["status"], "violations")
        self.assertEqual(
            report["checks"]["include_policy"],
            {
                "sections": ["2.8", "2.9", "2.16"],
                "components": ["app", "util"],
                "expected_files": 2,
                "covered_files": 2,
                "complete": True,
            },
        )
        (finding,) = report["findings"]
        self.assertEqual(
            sorted(finding),
            ["component", "evidence", "location", "message", "rule", "sections"],
        )
        self.assertEqual(finding["rule"], "include_policy")
        self.assertEqual(finding["sections"], ["2.8", "2.9", "2.16"])
        self.assertEqual(finding["component"], "app")
        self.assertEqual(
            finding["location"],
            {"file": self.path("app.cpp"), "line": 1, "column": 1, "offset": 0},
        )
        self.assertEqual(
            finding["message"],
            "app includes util across the release unit boundary without an allowed "
            "direct dependency: packages.papp.allow explicitly allows none.",
        )
        self.assertEqual(
            finding["evidence"],
            [
                {
                    "level": "release_unit",
                    "reason": "empty",
                    "source": {
                        "component": "app",
                        "package": "papp",
                        "release_unit": "papp",
                    },
                    "target": {
                        "component": "util",
                        "package": "pu",
                        "release_unit": "pu",
                        "file": self.path("include/util.h"),
                    },
                    "policy": {"field": "packages.papp.allow", "declaration": None},
                    "compile_entries": [0],
                }
            ],
        )
        self.assertEqual(report["diagnostics"], [])

    def test_declared_dependency_authorizes_includes_between_units(self):
        self.project.config(
            """
[checks.include_policy]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
allow = []
[components.app]
headers = ["include/app.h"]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = ["pu"]
"""
        )
        self.headers("util.h")
        # Both a header and a source of the app may include the util header.
        self.header("app.h", "util.h")
        self.source("app.cpp", "app.h", "util.h")
        report = self.project.check([self.project.command("app.cpp")], 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(
            report["checks"]["include_policy"],
            {
                "sections": ["2.8", "2.9", "2.16"],
                "components": ["app", "util"],
                "expected_files": 3,
                "covered_files": 3,
                "complete": True,
            },
        )

    def test_rule_is_opt_in_and_reports_nothing_when_disabled(self):
        self.project.config(
            """
[checks.dependency_graph]
[checks.include_policy]
enabled = false
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
allow = []
[components.app]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = []
"""
        )
        self.headers("util.h")
        self.source("app.cpp", "util.h")
        report = self.project.check([self.project.command("app.cpp")], 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        # The older rule keeps its graph report; the policy rule stays out.
        self.assertNotIn("include_policy", report["checks"])
        self.assertIn("dependencies", report)

    # Figure 2-57 style packages of one package group. balpu states no
    # access list for its components; baled depends on balpu.
    BAL = """
[checks.include_policy]
[components.scanner]
headers = ["include/balpu/balpu_scanner.h"]
package = "balpu"
[components.parser]
headers = ["include/balpu/balpu_parser.h"]
sources = ["balpu_parser.cpp"]
package = "balpu"
[packages.balpu]
group = "bal"
allow = []
[components.codec]
headers = ["include/baled/baled_codec.h"]
sources = ["baled_codec.cpp"]
package = "baled"
[packages.baled]
group = "bal"
allow = ["balpu"]
[package_groups.bal]
"""

    def bal(self, parser_includes=(), codec_includes=()):
        self.headers("balpu/balpu_scanner.h")
        self.header("balpu/balpu_parser.h", "balpu/balpu_scanner.h", *parser_includes)
        self.header("baled/baled_codec.h", *codec_includes)
        self.source("balpu_parser.cpp", "balpu/balpu_parser.h")
        self.source("baled_codec.cpp", "baled/baled_codec.h")

    def test_package_policy_judges_includes_across_packages_of_a_group(self):
        self.project.config(self.BAL)
        # baled may depend on balpu; balpu may depend on no other package.
        self.bal(
            parser_includes=["baled/baled_codec.h"],
            codec_includes=["balpu/balpu_parser.h"],
        )
        report = self.project.check(
            [
                self.project.command("balpu_parser.cpp"),
                self.project.command("baled_codec.cpp"),
            ],
            1,
        )
        self.assertEqual(report["status"], "violations")
        self.assertEqual(report["diagnostics"], [])
        (finding,) = report["findings"]
        self.assertEqual(finding["rule"], "include_policy")
        self.assertEqual(finding["component"], "parser")
        self.assertEqual(
            finding["location"],
            {
                "file": self.path("include/balpu/balpu_parser.h"),
                "line": 3,
                "column": 1,
                "offset": len('#pragma once\n#include "balpu/balpu_scanner.h"\n'),
            },
        )
        self.assertEqual(
            finding["message"],
            "parser includes codec across the package boundary without an "
            "allowed direct dependency: packages.balpu.allow explicitly "
            "allows none.",
        )
        # Both translation units enter the header: the finding keeps both entries.
        self.assertEqual(
            finding["evidence"],
            [
                {
                    "level": "package",
                    "reason": "empty",
                    "source": {
                        "component": "parser",
                        "package": "balpu",
                        "release_unit": "bal",
                    },
                    "target": {
                        "component": "codec",
                        "package": "baled",
                        "release_unit": "bal",
                        "file": self.path("include/baled/baled_codec.h"),
                    },
                    "policy": {"field": "packages.balpu.allow", "declaration": None},
                    "compile_entries": [0, 1],
                }
            ],
        )

    def test_same_package_includes_need_no_access_list_by_default(self):
        self.project.config(self.BAL)
        # parser -> scanner stays inside balpu: only actual cycles are checked
        # there, so no policy applies and nothing is reported. The package
        # group declares no envelope either, which matters only when an
        # include leaves the group.
        self.bal()
        report = self.project.check(
            [
                self.project.command("balpu_parser.cpp"),
                self.project.command("baled_codec.cpp"),
            ],
            0,
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(report["checks"]["include_policy"]["complete"], True)

    def test_narrowed_grant_admits_only_the_listed_parts_of_a_unit(self):
        # phigh depends on mid; the grant names what of mid may be used.
        base = """
[checks.include_policy]
[components.low]
headers = ["include/low.h"]
package = "plow"
[components.mid_api]
headers = ["include/mid_api.h"]
package = "pmid"
[components.other]
headers = ["include/other.h"]
package = "pother"
[package_groups.mid]
[packages.pmid]
group = "mid"
allow = []
[packages.pother]
group = "mid"
allow = []
[components.high]
headers = ["include/high.h"]
package = "phigh"
[packages.plow]
allow = []
[packages.phigh]
allow = [%s]
"""
        self.headers("low.h", "mid_api.h", "other.h")
        self.header("high.h", "mid_api.h", "other.h", "low.h")
        self.project.write("main.cpp", '#include "high.h"\n')
        high = {"component": "high", "package": "phigh", "release_unit": "phigh"}
        lead = (
            "high includes %s across the release unit boundary without an "
            "allowed direct dependency: "
        )

        # Every component of pmid and the listed component of pother are granted;
        # plow is not named at all.
        self.project.config(
            base % '{ unit = "mid", packages = ["pmid"], components = ["other"] }'
        )
        report = self.project.check([self.project.command("main.cpp")], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "high")
        self.assertEqual(
            (finding["location"]["line"], finding["location"]["column"]), (4, 1)
        )
        self.assertEqual(
            finding["message"],
            lead
            % "low"
            + "packages.phigh.allow does not name plow as an allowed direct "
            "dependency (authorization is not transitive).",
        )
        self.assertEqual(
            finding["evidence"],
            [
                {
                    "level": "release_unit",
                    "reason": "not_listed",
                    "source": high,
                    "target": {
                        "component": "low",
                        "package": "plow",
                        "release_unit": "plow",
                        "file": self.path("include/low.h"),
                    },
                    "policy": {"field": "packages.phigh.allow", "declaration": None},
                    "compile_entries": [0],
                }
            ],
        )

        # Narrowing to one component of mid keeps the other component out.
        self.project.config(base % '{ unit = "mid", components = ["other"] }')
        report = self.project.check([self.project.command("main.cpp")], 1)
        self.assertEqual(
            [
                (item["location"]["line"], item["evidence"][0]["reason"])
                for item in report["findings"]
            ],
            [(2, "narrowed"), (4, "not_listed")],
        )
        self.assertEqual(
            report["findings"][0]["message"],
            lead
            % "mid_api"
            + "packages.phigh.allow[0] grants access to only part of mid; "
            "component mid_api is outside that scope.",
        )
        self.assertEqual(
            report["findings"][0]["evidence"],
            [
                {
                    "level": "release_unit",
                    "reason": "narrowed",
                    "source": high,
                    "target": {
                        "component": "mid_api",
                        "package": "pmid",
                        "release_unit": "mid",
                        "file": self.path("include/mid_api.h"),
                    },
                    "policy": {
                        "field": "packages.phigh.allow",
                        "declaration": {
                            "field": "packages.phigh.allow[0]",
                            "access": {
                                "kind": "partial",
                                "packages": [],
                                "components": ["other"],
                            },
                        },
                    },
                    "compile_entries": [0],
                }
            ],
        )

    def test_package_grant_narrows_to_components(self):
        self.project.config(
            """
[checks.include_policy]
[components.api]
headers = ["include/api.h"]
package = "pmid"
[components.peer]
headers = ["include/peer.h"]
package = "pother"
[components.helper]
headers = ["include/helper.h"]
package = "pother"
[package_groups.mid]
allow = []
[packages.pmid]
group = "mid"
allow = [{ unit = "pother", components = ["helper"] }]
[packages.pother]
group = "mid"
allow = []
"""
        )
        self.headers("peer.h", "helper.h")
        self.header("api.h", "helper.h", "peer.h")
        self.project.write("main.cpp", '#include "api.h"\n')
        report = self.project.check([self.project.command("main.cpp")], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "api")
        self.assertEqual(finding["location"]["line"], 3)
        self.assertEqual(
            finding["message"],
            "api includes peer across the package boundary without an allowed "
            "direct dependency: packages.pmid.allow[0] grants access to only "
            "part of pother; component peer is outside that scope.",
        )
        self.assertEqual(
            finding["evidence"],
            [
                {
                    "level": "package",
                    "reason": "narrowed",
                    "source": {
                        "component": "api",
                        "package": "pmid",
                        "release_unit": "mid",
                    },
                    "target": {
                        "component": "peer",
                        "package": "pother",
                        "release_unit": "mid",
                        "file": self.path("include/peer.h"),
                    },
                    "policy": {
                        "field": "packages.pmid.allow",
                        "declaration": {
                            "field": "packages.pmid.allow[0]",
                            "access": {
                                "kind": "partial",
                                "packages": [],
                                "components": ["helper"],
                            },
                        },
                    },
                    "compile_entries": [0],
                }
            ],
        )

    def test_virtual_dependency_fixes_the_level_but_grants_no_include(self):
        self.project.config(
            """
[checks.include_policy]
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
allow = []
[packages.plow]
allow = []
"""
        )
        self.headers("low.h")
        self.header("mid_api.h", "low.h")
        self.project.write("main.cpp", '#include "mid_api.h"\n')
        report = self.project.check([self.project.command("main.cpp")], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "mid_api")
        self.assertEqual(
            finding["message"],
            "mid_api includes low across the release unit boundary without an "
            "allowed direct dependency: package_groups.mid.allow[0] declares "
            "plow as a virtual dependency, which grants no access to its code.",
        )
        self.assertEqual(
            finding["evidence"],
            [
                {
                    "level": "release_unit",
                    "reason": "virtual",
                    "source": {
                        "component": "mid_api",
                        "package": "pmid",
                        "release_unit": "mid",
                    },
                    "target": {
                        "component": "low",
                        "package": "plow",
                        "release_unit": "plow",
                        "file": self.path("include/low.h"),
                    },
                    "policy": {
                        "field": "package_groups.mid.allow",
                        "declaration": {
                            "field": "package_groups.mid.allow[0]",
                            "access": {"kind": "virtual"},
                        },
                    },
                    "compile_entries": [0],
                }
            ],
        )
        self.assertEqual(report["diagnostics"], [])

    def test_indirectly_reachable_unit_is_not_authorized(self):
        # Figure 2-70: tde may depend on odl, ta1 only on tde. Reaching odl
        # through tde does not let ta1 include it directly (2.9.1).
        self.project.config(
            """
[checks.include_policy]
[components.ta1_app]
headers = ["include/ta1_app.h"]
package = "pta1"
[packages.pta1]
group = "ta1"
allow = []
[package_groups.ta1]
allow = ["tde"]
[components.tde_core]
headers = ["include/tde_core.h"]
package = "ptde"
[packages.ptde]
group = "tde"
allow = []
[package_groups.tde]
allow = ["odl"]
[components.odl_util]
headers = ["include/odl_util.h"]
package = "podl"
[packages.podl]
group = "odl"
allow = []
[package_groups.odl]
allow = []
"""
        )
        self.headers("odl_util.h")
        self.header("tde_core.h", "odl_util.h")
        self.header("ta1_app.h", "tde_core.h", "odl_util.h")
        self.project.write("main.cpp", '#include "ta1_app.h"\n')
        report = self.project.check([self.project.command("main.cpp")], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "ta1_app")
        self.assertEqual(finding["location"]["line"], 3)
        self.assertEqual(
            finding["message"],
            "ta1_app includes odl_util across the release unit boundary without "
            "an allowed direct dependency: package_groups.ta1.allow does not "
            "name odl as an allowed direct dependency (authorization is not "
            "transitive).",
        )
        (evidence,) = finding["evidence"]
        self.assertEqual(evidence["reason"], "not_listed")
        self.assertEqual(evidence["source"]["release_unit"], "ta1")
        self.assertEqual(evidence["target"]["release_unit"], "odl")
        self.assertEqual(
            evidence["policy"],
            {"field": "package_groups.ta1.allow", "declaration": None},
        )
        self.assertEqual(report["diagnostics"], [])

    def test_only_active_conditional_branches_are_judged(self):
        self.project.config(
            """
[checks.include_policy]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
allow = []
[components.app]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = []
"""
        )
        self.headers("util.h")
        self.project.write(
            "app.cpp",
            '#if 0\n#include "util.h"\n#endif\n'
            "#ifdef USE_UTIL\n"
            '#include "util.h"\n#endif\nint token;\n',
        )
        plain = self.project.command("app.cpp")
        defined = self.project.command("app.cpp", "-DUSE_UTIL")
        # Without the macro the preprocessor skips the include: nothing is
        # violated, but the util header is never entered either.
        report = self.project.check([plain], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            [(item["code"], item["rule"]) for item in report["diagnostics"]],
            [("header_not_observed", "include_policy")],
        )
        # With it, the include is an edge of that compile entry alone.
        report = self.project.check([plain, defined, plain], 1)
        self.assertEqual(report["status"], "violations")
        (finding,) = report["findings"]
        self.assertEqual(finding["location"]["line"], 5)
        self.assertEqual(finding["evidence"][0]["compile_entries"], [1])
        self.assertEqual(report["diagnostics"], [])

    def test_undeclared_policy_is_a_coverage_gap_not_a_violation(self):
        self.project.config(
            """
[checks.include_policy]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
group = "g"
[package_groups.g]
[components.extra]
headers = ["include/extra.h"]
package = "pextra"
[packages.pextra]
allow = []
[components.app]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = ["g"]
"""
        )
        self.headers("extra.h")
        self.header("util.h", "extra.h")
        self.source("app.cpp", "util.h")
        report = self.project.check([self.project.command("app.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["findings"], [])
        # Every file was analyzed; the gap is the missing policy of the group.
        coverage = report["checks"]["include_policy"]
        self.assertEqual(
            (
                coverage["expected_files"],
                coverage["covered_files"],
                coverage["complete"],
            ),
            (3, 3, False),
        )
        self.assertEqual(
            report["diagnostics"],
            [
                {
                    "rule": "include_policy",
                    "code": "policy_undeclared",
                    "file": self.path("cpp-arch-check.toml"),
                    "field": "package_groups.g.allow",
                    "message": "The allow list is not declared: includes of "
                    "pextra from g cannot be judged. Declare "
                    "package_groups.g.allow to state the policy.",
                    "targets": ["pextra"],
                }
            ],
        )

    def test_incomplete_run_keeps_confirmed_violations_and_returns_two(self):
        self.project.config(
            """
[checks.include_policy]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
[components.extra]
headers = ["include/extra.h"]
package = "pextra"
[packages.pextra]
allow = []
[components.app]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = []
"""
        )
        self.headers("extra.h")
        self.header("util.h", "extra.h")
        self.source("app.cpp", "util.h")
        report = self.project.check([self.project.command("app.cpp")], 2)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            [(item["rule"], item["component"]) for item in report["findings"]],
            [("include_policy", "app")],
        )
        self.assertEqual(
            [
                (item["code"], item["field"], item["targets"])
                for item in report["diagnostics"]
            ],
            [("policy_undeclared", "packages.pu.allow", ["pextra"])],
        )
        self.assertEqual(report["checks"]["include_policy"]["complete"], False)

    def test_component_access_list_turns_on_the_component_level_check(self):
        base = """
[checks.include_policy]
[components.scanner]
headers = ["include/balpu/balpu_scanner.h"]
package = "balpu"
[components.parser]
headers = ["include/balpu/balpu_parser.h"]
sources = ["balpu_parser.cpp"]
package = "balpu"
%s
[packages.balpu]
group = "bal"
[package_groups.bal]
"""
        self.headers("balpu/balpu_scanner.h")
        self.header("balpu/balpu_parser.h", "balpu/balpu_scanner.h")
        self.source("balpu_parser.cpp", "balpu/balpu_parser.h")
        command = self.project.command("balpu_parser.cpp")
        scanner = {
            "component": "scanner",
            "package": "balpu",
            "release_unit": "bal",
            "file": self.path("include/balpu/balpu_scanner.h"),
        }
        parser = {"component": "parser", "package": "balpu", "release_unit": "bal"}
        lead = (
            "parser includes scanner across the component boundary without an "
            "allowed direct dependency: "
        )
        # Without an access list the include is not judged; a listed peer passes.
        for declaration in ("", 'allow = ["scanner"]'):
            with self.subTest(declaration=declaration):
                self.project.config(base % declaration)
                report = self.project.check([command], 0)
                self.assertEqual(
                    (report["status"], report["findings"], report["diagnostics"]),
                    ("passed", [], []),
                )
        # An access list opts the component in, even an empty one.
        self.project.config(base % "allow = []")
        report = self.project.check([command], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "parser")
        self.assertEqual(
            finding["message"], lead + "components.parser.allow explicitly allows none."
        )
        self.assertEqual(
            finding["evidence"],
            [
                {
                    "level": "component",
                    "reason": "empty",
                    "source": parser,
                    "target": scanner,
                    "policy": {"field": "components.parser.allow", "declaration": None},
                    "compile_entries": [0],
                }
            ],
        )
        # A virtual entry keeps the declared edge but grants no include.
        self.project.config(base % 'allow = [{ unit = "scanner", virtual = true }]')
        report = self.project.check([command], 1)
        (finding,) = report["findings"]
        self.assertEqual(
            finding["message"],
            lead + "components.parser.allow[0] declares scanner as a virtual "
            "dependency, which grants no access to its code.",
        )
        self.assertEqual(finding["evidence"][0]["reason"], "virtual")
        self.assertEqual(
            finding["evidence"][0]["policy"],
            {
                "field": "components.parser.allow",
                "declaration": {
                    "field": "components.parser.allow[0]",
                    "access": {"kind": "virtual"},
                },
            },
        )

    def test_components_without_packages_are_peers_at_the_component_level(self):
        self.project.config(
            """
[checks.include_policy]
[components.a]
headers = ["include/a.h"]
sources = ["a.cpp"]
allow = ["b", "c"]
[components.b]
headers = ["include/b.h"]
[components.c]
headers = ["include/c.h"]
[components.d]
headers = ["include/d.h"]
"""
        )
        self.headers("b.h", "c.h", "d.h")
        self.header("a.h", "b.h", "c.h", "d.h")
        self.source("a.cpp", "a.h")
        report = self.project.check([self.project.command("a.cpp")], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["location"]["line"], 4)
        self.assertEqual(
            finding["message"],
            "a includes d across the component boundary without an allowed "
            "direct dependency: components.a.allow does not name d as an "
            "allowed direct dependency (authorization is not transitive).",
        )
        self.assertEqual(
            finding["evidence"],
            [
                {
                    "level": "component",
                    "reason": "not_listed",
                    "source": {"component": "a", "package": None, "release_unit": None},
                    "target": {
                        "component": "d",
                        "package": None,
                        "release_unit": None,
                        "file": self.path("include/d.h"),
                    },
                    "policy": {"field": "components.a.allow", "declaration": None},
                    "compile_entries": [0],
                }
            ],
        )
        self.assertEqual(report["diagnostics"], [])

    def test_component_selection_limits_the_rule_to_their_includes(self):
        commands = [
            self.project.command("balpu_parser.cpp"),
            self.project.command("baled_codec.cpp"),
        ]
        # parser -> codec violates packages.balpu.allow; codec -> parser passes.
        self.bal(
            parser_includes=["baled/baled_codec.h"],
            codec_includes=["balpu/balpu_parser.h"],
        )
        for selected, status in (("codec", 0), ("parser", 1)):
            with self.subTest(selected=selected):
                self.project.config(
                    self.BAL.replace(
                        "[checks.include_policy]",
                        f'[checks.include_policy]\ncomponents = ["{selected}"]',
                    )
                )
                report = self.project.check(commands, status)
                self.assertEqual(
                    report["status"], {0: "passed", 1: "violations"}[status]
                )
                self.assertEqual(
                    [item["component"] for item in report["findings"]],
                    [] if status == 0 else ["parser"],
                )
                coverage = report["checks"]["include_policy"]
                self.assertEqual(coverage["components"], [selected])
                # Only the files of the selected component are expected.
                self.assertEqual(coverage["expected_files"], 2)
                self.assertEqual(coverage["complete"], True)
                self.assertEqual(report["diagnostics"], [])

    def test_excluded_and_unmanaged_files_are_parse_only_inputs(self):
        self.project.config(
            """
exclude_dirs = ["vendor"]
[checks.include_policy]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
allow = []
[components.app]
headers = ["include/app.h"]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = []
"""
        )
        self.headers("util.h")
        # An excluded header and an unregistered source both include util.h.
        self.project.write("vendor/api.h", '#pragma once\n#include "util.h"\n')
        self.project.write("vendor/vendor.cpp", '#include "api.h"\n')
        self.project.write("main.cpp", '#include "util.h"\n')
        self.header("app.h", "api.h")
        self.source("app.cpp", "app.h", "util.h", "api.h")
        report = self.project.check(
            [
                self.project.command("app.cpp", "-Ivendor"),
                self.project.command("main.cpp", "-Ivendor"),
                self.project.command("vendor/vendor.cpp", "-Ivendor"),
            ],
            1,
        )
        self.assertEqual(report["status"], "violations")
        self.assertEqual(report["compilation"]["entries"]["excluded"], 1)
        # Only the include written in the managed source is judged; reaching
        # util.h through the excluded header is not an include of app's own.
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "app")
        self.assertEqual(
            (finding["location"]["file"], finding["location"]["line"]),
            (self.path("app.cpp"), 2),
        )
        self.assertEqual(finding["evidence"][0]["compile_entries"], [0])
        self.assertEqual(report["diagnostics"], [])
        self.assertFalse(any("vendor" in str(item) for item in report["findings"]))

    def test_third_party_unit_is_given_as_source_and_declared_as_target(self):
        base = """
[checks.include_policy]
[components.util]
headers = ["include/util.h"]
package = "legacyutil"
[packages.legacyutil]
[release_units.legacyutil]
kind = "legacy"
[components.vendor_api]
headers = ["vendor/api.h"]
package = "vendor"
[packages.vendor]
[release_units.vendor]
kind = "third_party"
[components.app]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = [%s]
"""
        self.headers("util.h")
        self.project.write("vendor/api.h", '#pragma once\n#include "util.h"\n')
        self.source("app.cpp", "vendor/api.h")
        command = self.project.command("app.cpp")
        # The third-party code states no policy and is not asked for one; the
        # app must still declare the dependency on the third-party unit.
        self.project.config(base % "")
        report = self.project.check([command], 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "app")
        self.assertEqual(
            finding["message"],
            "app includes vendor_api across the release unit boundary without "
            "an allowed direct dependency: packages.papp.allow explicitly "
            "allows none.",
        )
        self.assertEqual(finding["evidence"][0]["target"]["release_unit"], "vendor")
        self.assertEqual(report["diagnostics"], [])
        self.project.config(base % '"vendor"')
        report = self.project.check([command], 0)
        self.assertEqual(report["status"], "passed")
        self.assertEqual((report["findings"], report["diagnostics"]), ([], []))

    def test_missing_package_provenance_is_a_coverage_gap(self):
        # The slot is the package of util.
        base = """
[checks.include_policy]
[components.util]
headers = ["include/util.h"]
sources = ["util.cpp"]
%s
[packages.pu]
allow = []
[components.app]
headers = ["include/app.h"]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = []
"""
        gap = {
            "rule": "include_policy",
            "code": "provenance_missing",
            "file": self.path("cpp-arch-check.toml"),
            "field": "components.util.package",
        }
        # No level names a component without a package: an include crossing to
        # it or from it cannot be judged at any level.
        for side in ("to", "from"):
            with self.subTest(side=side):
                self.project.config(base % "")
                self.headers("app.h")
                self.source("util.cpp", "util.h")
                if side == "to":
                    self.headers("util.h")
                    self.source("app.cpp", "app.h", "util.h")
                else:
                    self.header("util.h", "app.h")
                    self.source("app.cpp", "app.h")
                report = self.project.check(
                    [
                        self.project.command("util.cpp"),
                        self.project.command("app.cpp"),
                    ],
                    2,
                )
                self.assertEqual(report["status"], "incomplete")
                self.assertEqual(report["findings"], [])
                self.assertEqual(
                    report["diagnostics"],
                    [
                        {
                            **gap,
                            "message": "util belongs to no package; the boundary "
                            "crossed by includes "
                            f"{side} it cannot be determined. Declare "
                            "components.util.package.",
                        }
                    ],
                )
                self.assertEqual(report["checks"]["include_policy"]["complete"], False)
        # With the package declared, the same include is a confirmed violation.
        self.project.config(base % 'package = "pu"')
        self.headers("app.h")
        self.header("util.h", "app.h")
        self.source("util.cpp", "util.h")
        self.source("app.cpp", "app.h")
        report = self.project.check(
            [self.project.command("util.cpp"), self.project.command("app.cpp")], 1
        )
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "util")
        self.assertEqual(finding["evidence"][0]["level"], "release_unit")
        self.assertEqual(report["diagnostics"], [])

    def test_coverage_expects_the_files_of_selected_components_only(self):
        self.project.config(
            """
[checks.include_policy]
components = ["app", "util"]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
allow = []
[components.app]
sources = ["app.cpp", "missing.cpp"]
package = "papp"
[packages.papp]
allow = []
[components.other]
sources = ["other.cpp"]
package = "pother"
[packages.pother]
allow = []
"""
        )
        self.headers("util.h")
        self.source("app.cpp", "util.h")
        # other is not selected: its violating include is not this rule's.
        self.source("other.cpp", "util.h")
        report = self.project.check(
            [
                self.project.command("app.cpp"),
                self.project.command("other.cpp"),
            ],
            2,
        )
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            [(item["rule"], item["component"]) for item in report["findings"]],
            [("include_policy", "app")],
        )
        coverage = report["checks"]["include_policy"]
        # app.cpp, missing.cpp and util.h; other.cpp is outside the selection.
        self.assertEqual(
            (
                coverage["expected_files"],
                coverage["covered_files"],
                coverage["complete"],
            ),
            (3, 2, False),
        )
        self.assertEqual(
            [
                (item["code"], item["file"].rsplit("/", 1)[1])
                for item in report["diagnostics"]
            ],
            [("source_not_analyzed", "missing.cpp")],
        )

    def test_policy_verdict_leaves_the_observed_graph_as_recorded(self):
        self.project.config(
            """
[checks.dependency_graph]
[checks.include_policy]
[components.util]
headers = ["include/util.h"]
package = "pu"
[packages.pu]
allow = []
[components.app]
sources = ["app.cpp"]
package = "papp"
[packages.papp]
allow = []
"""
        )
        self.headers("util.h")
        self.source("app.cpp", "util.h")
        report = self.project.check([self.project.command("app.cpp")], 1)
        self.assertEqual(
            [item["rule"] for item in report["findings"]], ["include_policy"]
        )
        # Section 2.8: the allowed dependencies specify; they do not alter
        # what the code actually includes.
        observed = report["dependencies"]["observed"]
        self.assertEqual(
            [
                (edge["source"], edge["target"])
                for edge in observed["component"]["edges"]
            ],
            [("app", "util")],
        )
        self.assertEqual(
            [
                (edge["source"], edge["target"])
                for edge in observed["release_unit"]["edges"]
            ],
            [("papp", "pu")],
        )
        self.assertEqual(
            report["checks"]["include_policy"]["complete"],
            report["checks"]["dependency_graph"]["complete"],
        )


if __name__ == "__main__":
    unittest.main()
