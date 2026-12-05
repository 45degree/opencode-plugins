from pathlib import Path
import unittest

from cpp_arch_check.evidence.entity_index import context_of, context_order
from cpp_arch_check.inputs.compilation import Command

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project


RULE = "cross_component_definition"


def sites(item):
    """Return (file, component, line, compile entries) of the declaration and definition."""
    return tuple(
        (
            Path(part["location"]["file"]).name,
            part["component"],
            part["location"]["line"],
            part["compile_entries"],
        )
        for part in (item["declaration"], item["definition"])
    )


class CompileContextTest(unittest.TestCase):
    """The configuration summary that decides which units can be linked."""

    def command(self, *arguments, driver="c++"):
        """A command whose input is its last argument, relative to the build directory."""
        directory = Path("/project/build")
        source = (directory / arguments[-1]).resolve()
        return Command(
            source, directory, (driver, "--no-default-config", *arguments), [0]
        )

    def test_macros_targets_and_language_are_summarized(self):
        context = context_of(
            self.command(
                "-std=c++20",
                "-DFEATURE",
                "-DNAME=value",
                "-DOTHER=1",
                "-UGONE",
                "-Iinclude",
                "--target=x86_64-pc-linux-gnu",
                "-m64",
                "../src/unit.cpp",
            )
        )
        self.assertEqual(
            context.macros,
            (("FEATURE", "1"), ("GONE", None), ("NAME", "value"), ("OTHER", "1")),
        )
        self.assertEqual(context.target, (("-m", "64"), ("-target", "x86_64-pc-linux-gnu")))
        self.assertEqual(context.language, "C++")
        self.assertEqual(
            context.flags(),
            [
                "-DFEATURE=1",
                "-DNAME=value",
                "-DOTHER=1",
                "-UGONE",
                "-m64",
            ],
        )
        # The target triple is toolchain metadata; conflicts still compare it.
        # The language is the one the driver infers (compilation.input_language):
        # the last -x before the input, else the suffix under the driver.
        for arguments, driver, language in (
            (("-x", "c", "src/unit.cpp", "-Iinclude", "src/unit.cpp"), "c++", "C"),
            (("-D", "-x", "src/unit.cpp"), "c++", "C++"),
            (("src/unit.c", "src/unit.c"), "cc", "C"),
            (("src/unit.c", "src/unit.c"), "c++", "C++"),
            (("-xc++", "src/unit.c", "src/unit.c"), "cc", "C++"),
        ):
            with self.subTest(arguments=arguments, driver=driver):
                self.assertEqual(
                    context_of(self.command(*arguments, driver=driver)).language, language
                )

    def test_contexts_with_defined_and_undefined_macros_sort(self):
        defined = context_of(self.command("-DFEATURE=1", "src/unit.cpp"))
        undefined = context_of(self.command("-UFEATURE", "src/unit.cpp"))
        self.assertEqual(sorted([defined, undefined]), [undefined, defined])
        self.assertEqual(
            sorted([defined, undefined], key=context_order), [undefined, defined]
        )
        self.assertEqual(
            sorted([undefined, defined], reverse=True), [defined, undefined]
        )

    def test_conflicting_settings_exclude_each_other(self):
        base = context_of(self.command("-DVARIANT=1", "-DFEATURE", "-m64", "src/unit.cpp"))
        same = context_of(self.command("-DVARIANT=1", "-DFEATURE=1", "-m64", "src/unit.cpp"))
        self.assertEqual(base.conflicts(same), [])
        # A macro spelled out in one unit only, or a shared setting, does not exclude.
        subset = context_of(self.command("-DVARIANT=1", "src/unit.cpp"))
        self.assertEqual(base.conflicts(subset), [])
        self.assertEqual(subset.conflicts(base), [])
        variant = context_of(self.command("-DVARIANT=2", "-UFEATURE", "-m32", "src/unit.cpp"))
        self.assertEqual(
            base.conflicts(variant),
            [
                "-DFEATURE=1 against -UFEATURE",
                "-DVARIANT=1 against -DVARIANT=2",
                "-m64 against -m32",
            ],
        )


class CrossComponentDefinitionTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def test_definition_in_another_component_reports_both_sites_and_entries(self):
        project = self.project
        project.config(
            """
[checks.cross_component_definition]
[components.api]
headers = ["include/api.hpp"]
sources = ["client.cpp"]
[components.impl]
sources = ["impl.cpp"]
"""
        )
        project.write(
            "include/api.hpp",
            "#pragma once\nnamespace api { int compute(int); }\nextern int counter;\n",
        )
        project.write(
            "client.cpp", '#include "api.hpp"\nint use = api::compute(1) + counter;\n'
        )
        project.write(
            "impl.cpp",
            "namespace api { int compute(int) { return 1; } }\nint counter = 0;\n",
        )
        report = project.check(
            [project.command("client.cpp"), project.command("impl.cpp")], 1
        )
        findings = {item["evidence"][0]["symbol"]: item for item in report["findings"]}
        self.assertEqual(set(findings), {"api::compute", "counter"})
        compute = findings["api::compute"]
        self.assertEqual(compute["rule"], RULE)
        self.assertEqual(compute["sections"], ["1.6.3"])
        self.assertEqual(compute["component"], "api")
        self.assertEqual(
            (Path(compute["location"]["file"]).name, compute["location"]["line"]),
            ("api.hpp", 2),
        )
        self.assertIn("component 'impl'", compute["message"])
        self.assertIn("component 'api'", compute["message"])
        evidence = compute["evidence"][0]
        self.assertEqual(
            sites(evidence), (("api.hpp", "api", 2, [0]), ("impl.cpp", "impl", 1, [1]))
        )
        self.assertEqual(evidence["entity"], "c:@N@api@F@compute#I#")
        self.assertEqual(evidence["kind"], "FUNCTION_DECL")
        self.assertEqual(evidence["type"], "int (int)")
        self.assertEqual(evidence["language"], "C++")
        self.assertEqual(evidence["compile_entries"], [0, 1])
        self.assertEqual(
            sites(findings["counter"]["evidence"][0]),
            (("api.hpp", "api", 3, [0]), ("impl.cpp", "impl", 2, [1])),
        )
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["1.6.3"],
                "components": ["api", "impl"],
                "expected_files": 3,
                "covered_files": 3,
                "complete": True,
            },
        )
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(report["status"], "violations")

    def test_definitions_inside_the_same_multi_file_component_pass(self):
        project = self.project
        components = """
[checks.cross_component_definition]
[components.core]
headers = ["include/alpha.hpp", "include/beta.hpp"]
sources = ["alpha.cpp", "beta.cpp", "gamma.cpp"]
[components.app]
headers = ["include/app.hpp"]
sources = ["main.cpp"]
"""
        project.config(components)
        project.write("include/alpha.hpp", "#pragma once\nint alpha_run();\n")
        project.write(
            "include/beta.hpp",
            "#pragma once\nnamespace beta { double beta_run(); extern const int limit; }\n",
        )
        project.write("include/app.hpp", "#pragma once\nint app_main(int argc);\n")
        # beta.cpp never enters alpha.hpp and alpha.cpp never enters alpha.hpp either:
        # the declaration and the definition only meet across translation units.
        project.write(
            "alpha.cpp",
            '#include "beta.hpp"\nnamespace beta { double beta_run() { return 1.0; } }\n'
            "const int beta::limit = 7;\n",
        )
        project.write(
            "beta.cpp",
            '#include "beta.hpp"\nint alpha_run() { return 0; }\nint helper() { return alpha_run(); }\n',
        )
        project.write("gamma.cpp", "int unused() { return 2; }\n")
        project.write(
            "main.cpp",
            '#include "app.hpp"\n#include "alpha.hpp"\nint main() { return alpha_run(); }\n',
        )
        commands = [
            project.command(name)
            for name in ("alpha.cpp", "beta.cpp", "gamma.cpp", "main.cpp")
        ]
        report = project.check(commands, 0)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["diagnostics"], [])
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["1.6.3"],
                "components": ["app", "core"],
                "expected_files": 7,
                "covered_files": 7,
                "complete": True,
            },
        )
        self.assertEqual(report["status"], "passed")
        # The same files pass only because they form one component: moving the
        # defining source to another component is reported for the declaration.
        project.config(
            components.replace(
                'sources = ["alpha.cpp", "beta.cpp", "gamma.cpp"]\n',
                'sources = ["alpha.cpp", "gamma.cpp"]\n[components.other]\nsources = ["beta.cpp"]\n',
            )
        )
        report = project.check(commands, 1)
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "core")
        self.assertEqual(
            sites(finding["evidence"][0]),
            (("alpha.hpp", "core", 2, [3]), ("beta.cpp", "other", 2, [1])),
        )
        self.assertEqual(report["checks"][RULE]["components"], ["app", "core", "other"])

    def test_overloads_types_and_linkage_languages_are_told_apart(self):
        project = self.project
        project.config(
            """
[checks.cross_component_definition]
[components.api]
headers = ["include/api.hpp"]
sources = ["client.cpp"]
[components.impl]
sources = ["overload.cpp", "typed.cpp", "language.cpp"]
[components.clib]
headers = ["include/clib.h"]
sources = ["clib.c", "native.c"]
"""
        )
        project.write(
            "include/api.hpp", "#pragma once\nvoid convert(int);\nextern int counter;\nvoid hook();\n"
        )
        project.write("client.cpp", '#include "api.hpp"\nint use = (convert(1), hook(), counter);\n')
        # Another overload and another type are other entities, whatever the name.
        project.write("overload.cpp", "void convert(double) {}\n")
        project.write("typed.cpp", "double counter = 0.0;\n")
        project.write(
            "include/clib.h",
            "#pragma once\n"
            "#ifdef __cplusplus\nextern \"C\" {\n#endif\n"
            "void native_init(int);\nint native_value(void);\nextern int native_counter;\n"
            "#ifdef __cplusplus\n}\n#endif\n",
        )
        # A C function and a C++ function with the same name are different entities.
        project.write(
            "native.c",
            '#include "clib.h"\nvoid hook() {}\nvoid native_init(int x) { (void)x; }\n'
            "int native_value(void) { return 0; }\n",
        )
        project.write(
            "language.cpp",
            'extern "C" void native_init(int x) { (void)x; }\n'
            'extern "C" int native_value() { return 0; }\n'
            "int native_counter = 1;\n",
        )
        project.write("clib.c", '#include "clib.h"\nint other(void) { return native_value(); }\n')
        report = project.check(
            [
                project.command("client.cpp"),
                project.command("overload.cpp"),
                project.command("typed.cpp"),
                project.command("language.cpp"),
                project.command("clib.c", driver="cc"),
                project.command("native.c", driver="cc"),
            ],
            1,
        )
        findings = {item["evidence"][0]["symbol"]: item for item in report["findings"]}
        # native.c defines clib's own declarations: same component, nothing to report.
        self.assertEqual(set(findings), {"native_init", "native_value", "native_counter"})
        self.assertEqual({item["component"] for item in findings.values()}, {"clib"})
        self.assertEqual(
            sites(findings["native_value"]["evidence"][0]),
            (("clib.h", "clib", 6, [4, 5]), ("language.cpp", "impl", 2, [3])),
        )
        self.assertEqual(findings["native_value"]["evidence"][0]["language"], "C")
        # A variable keeps its identity across languages; only functions are told apart.
        self.assertEqual(
            sites(findings["native_counter"]["evidence"][0])[1],
            ("language.cpp", "impl", 3, [3]),
        )
        self.assertEqual(
            report["checks"][RULE]["covered_files"], report["checks"][RULE]["expected_files"]
        )
        self.assertEqual(report["diagnostics"], [])

    def test_forward_and_friend_declarations_do_not_claim_ownership(self):
        project = self.project
        project.config(
            """
[checks.cross_component_definition]
[components.client]
headers = ["include/client.hpp"]
sources = ["client.cpp"]
[components.owner]
headers = ["include/owner.hpp"]
sources = ["owner.cpp"]
"""
        )
        # The client header only names the types it uses and grants access; the
        # owner component defines those types and the friend functions.
        project.write(
            "include/client.hpp",
            "#pragma once\n"
            "class Widget;\n"
            "struct Settings;\n"
            "enum class Mode;\n"
            "Widget *attach(Widget *widget);\n"
            "class Handle {\n"
            "public:\n"
            "  void touch();\n"
            "  friend void inspect(Handle handle);\n"
            "  friend class HandleAccess;\n"
            "};\n",
        )
        project.write(
            "include/owner.hpp",
            "#pragma once\n"
            "class Widget { public: int size(); };\n"
            "struct Settings { int limit; };\n"
            "enum class Mode { On, Off };\n"
            "class HandleAccess {};\n",
        )
        project.write("client.cpp", '#include "client.hpp"\nWidget *attach(Widget *widget) { return widget; }\n')
        project.write(
            "owner.cpp",
            '#include "owner.hpp"\n#include "client.hpp"\n'
            "int Widget::size() { return 0; }\n"
            "void inspect(Handle handle) {}\n"
            "void Handle::touch() {}\n",
        )
        report = project.check(
            [project.command("client.cpp"), project.command("owner.cpp")], 1
        )
        # The forward declarations name types and the friends only grant access, so
        # the client owns none of them; the member declared in its class it does.
        (finding,) = report["findings"]
        self.assertEqual(finding["component"], "client")
        self.assertEqual(finding["evidence"][0]["symbol"], "Handle::touch")
        self.assertEqual((Path(finding["location"]["file"]).name, finding["location"]["line"]), ("client.hpp", 8))
        self.assertEqual(
            sites(finding["evidence"][0]),
            (("client.hpp", "client", 8, [0, 1]), ("owner.cpp", "owner", 5, [1])),
        )
        self.assertEqual(
            report["checks"][RULE]["covered_files"], report["checks"][RULE]["expected_files"]
        )

    def test_mutually_exclusive_configurations_are_a_coverage_gap(self):
        project = self.project
        project.config(
            """
[checks.cross_component_definition]
[components.api]
headers = ["include/api.hpp"]
sources = ["client.cpp"]
[components.impl]
sources = ["impl.cpp"]
"""
        )
        # The declaration exists in the sphere build only and the definition in the
        # cube build only, so no program has both.
        project.write(
            "include/api.hpp",
            "#pragma once\n#if SHAPE == 1\ndouble volume(double size);\n#endif\n",
        )
        project.write("client.cpp", '#include "api.hpp"\n#if SHAPE == 1\ndouble use = volume(1.0);\n#endif\n')
        project.write("impl.cpp", "#if SHAPE == 2\ndouble volume(double size) { return 1.0; }\n#endif\n")
        report = project.check(
            [project.command("client.cpp", "-DSHAPE=1"), project.command("impl.cpp", "-DSHAPE=2")],
            2,
        )
        self.assertEqual(report["findings"], [])
        (gap,) = [item for item in report["diagnostics"] if item["rule"] == RULE]
        self.assertEqual(gap["code"], "exclusive_configuration")
        self.assertEqual(gap["subject"], "volume")
        self.assertEqual((Path(gap["file"]).name, gap["line"]), ("api.hpp", 3))
        self.assertEqual(gap["compile_entries"], [0, 1])
        self.assertEqual(gap["conflicts"], ["-DSHAPE=1 against -DSHAPE=2"])
        self.assertEqual(gap["declaration"]["configurations"], [["-DSHAPE=1"]])
        self.assertEqual(gap["definition"]["configurations"], [["-DSHAPE=2"]])
        self.assertIn("exclude each other", gap["message"])
        self.assertFalse(report["checks"][RULE]["complete"])
        self.assertEqual(report["status"], "incomplete")
        # Once both units belong to one build the definition is reported, whether or
        # not the defining unit spells out the macro the declaration needs.
        project.write("impl.cpp", "double volume(double size) { return 1.0; }\n")
        for flags in (("-DSHAPE=1",), ()):
            # -DSHAPE=0 would be a third variant and exclude the declaration.
            with self.subTest(flags=flags):
                report = project.check(
                    [project.command("client.cpp", "-DSHAPE=1"), project.command("impl.cpp", *flags)],
                    1,
                )
                (finding,) = report["findings"]
                self.assertEqual(finding["evidence"][0]["symbol"], "volume")
                self.assertEqual(report["diagnostics"], [])
                self.assertTrue(report["checks"][RULE]["complete"])

    def test_entity_declared_by_several_components_is_a_coverage_gap(self):
        project = self.project
        project.config(
            """
[checks.cross_component_definition]
[components.api]
headers = ["include/api.hpp"]
[components.bridge]
headers = ["include/bridge.hpp"]
sources = ["bridge.cpp"]
[components.app]
sources = ["main.cpp"]
"""
        )
        # Both headers declare locate(); whether api or bridge owns it cannot be
        # decided from the sources.  only_api() is declared and never defined.
        project.write("include/api.hpp", "#pragma once\nint locate(int);\nint only_api();\n")
        project.write("include/bridge.hpp", "#pragma once\nint locate(int);\n")
        project.write("bridge.cpp", '#include "bridge.hpp"\nint locate(int x) { return x; }\n')
        project.write("main.cpp", '#include "api.hpp"\nint use = only_api() + locate(1);\n')
        commands = [project.command("main.cpp"), project.command("bridge.cpp")]
        report = project.check(commands, 2)
        self.assertEqual(report["findings"], [])
        (gap,) = [item for item in report["diagnostics"] if item["rule"] == RULE]
        self.assertEqual(gap["code"], "ambiguous_owner")
        self.assertEqual(gap["subject"], "locate")
        self.assertEqual((Path(gap["file"]).name, gap["line"]), ("api.hpp", 2))
        self.assertIn("'api'", gap["message"])
        self.assertIn("'bridge'", gap["message"])
        self.assertEqual(
            [(Path(item["location"]["file"]).name, item["component"]) for item in gap["declarations"]],
            [("api.hpp", "api"), ("bridge.hpp", "bridge")],
        )
        self.assertEqual(
            [(Path(item["location"]["file"]).name, item["component"]) for item in gap["definitions"]],
            [("bridge.cpp", "bridge")],
        )
        self.assertEqual(gap["compile_entries"], [0, 1])
        self.assertFalse(report["checks"][RULE]["complete"])
        self.assertEqual(report["status"], "incomplete")
        # Without the second declaration the owner is clear and the definition is a violation.
        project.write("include/bridge.hpp", "#pragma once\n")
        report = project.check(commands, 1)
        (finding,) = report["findings"]
        self.assertEqual((finding["component"], finding["evidence"][0]["symbol"]), ("api", "locate"))
        self.assertEqual(report["diagnostics"], [])
        self.assertTrue(report["checks"][RULE]["complete"])
        # With both declarations present and the definition in a build that
        # excludes them, the exclusive configuration is the only reportable state.
        project.write("include/bridge.hpp", "#pragma once\nint locate(int);\n")
        project.write(
            "main.cpp", '#include "api.hpp"\n#include "bridge.hpp"\nint use = only_api() + locate(1);\n'
        )
        project.write("bridge.cpp", "#if SHAPE == 2\nint locate(int x) { return x; }\n#endif\n")
        commands = [
            project.command("main.cpp", "-DSHAPE=1"),
            project.command("bridge.cpp", "-DSHAPE=2"),
        ]
        report = project.check(commands, 2)
        self.assertEqual(report["findings"], [])
        self.assertEqual(
            [(item.get("rule"), item["code"]) for item in report["diagnostics"]],
            [(RULE, "exclusive_configuration")],
        )
        self.assertEqual(report["status"], "incomplete")

    def test_unanalyzed_files_leave_coverage_incomplete_and_keep_findings(self):
        project = self.project
        project.config(
            """
[checks.cross_component_definition]
components = ["api"]
[components.api]
headers = ["include/api.hpp"]
sources = ["client.cpp"]
[components.impl]
sources = ["impl.cpp"]
[components.extra]
headers = ["include/extra.hpp", "include/orphan.hpp"]
sources = ["extra.cpp"]
"""
        )
        project.write("include/api.hpp", "#pragma once\nint published();\n")
        project.write("include/extra.hpp", "#pragma once\nint extra_run();\n")
        project.write("include/orphan.hpp", "#pragma once\nint orphan();\n")
        project.write("client.cpp", '#include "api.hpp"\n#include "extra.hpp"\nint use = published() + extra_run();\n')
        # impl defines declarations of api and of extra; extra.cpp is not compiled and
        # orphan.hpp is entered by no unit, so definitions could hide in both.
        project.write("impl.cpp", "int published() { return 0; }\nint extra_run() { return 0; }\n")
        project.write("extra.cpp", '#include "extra.hpp"\nint extra_local() { return extra_run(); }\n')
        report = project.check(
            [project.command("client.cpp"), project.command("impl.cpp")], 2
        )
        # Only the declarations of api are judged, so extra_run is not reported.
        (finding,) = report["findings"]
        self.assertEqual((finding["component"], finding["evidence"][0]["symbol"]), ("api", "published"))
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            report["checks"][RULE],
            {
                "sections": ["1.6.3"],
                "components": ["api"],
                "expected_files": 6,
                "covered_files": 4,
                "complete": False,
            },
        )
        self.assertEqual(
            [(item["code"], Path(item["file"]).name) for item in report["diagnostics"] if item["rule"] == RULE],
            [("source_not_analyzed", "extra.cpp"), ("header_not_observed", "orphan.hpp")],
        )

    def test_rule_runs_alongside_the_external_definition_rule_and_only_when_enabled(self):
        project = self.project
        sections = """
[checks.external_definition_declared]
[checks.cross_component_definition]
[components.api]
headers = ["include/api.hpp"]
[components.impl]
sources = ["impl.cpp"]
"""
        project.config(sections)
        project.write("include/api.hpp", "#pragma once\nint published();\n")
        project.write("impl.cpp", "#include \"api.hpp\"\nint published() { return 0; }\nvoid helper() {}\n")
        commands = [project.command("impl.cpp")]
        # Property 2 judges the definitions against impl's own headers (it has
        # none) and property 3 against api's declaration; each rule reports its own.
        report = project.check(commands, 1)
        self.assertEqual(
            [(item["rule"], item["component"]) for item in report["findings"]],
            [
                ("cross_component_definition", "api"),
                ("external_definition_declared", "impl"),
                ("external_definition_declared", "impl"),
            ],
        )
        cross = report["findings"][0]
        self.assertEqual(sites(cross["evidence"][0]), (("api.hpp", "api", 2, [0]), ("impl.cpp", "impl", 2, [0])))
        self.assertEqual(
            report["checks"]["external_definition_declared"],
            {
                "sections": ["1.6.2"],
                "components": ["api", "impl"],
                "expected_files": 1,
                "covered_files": 1,
                "complete": True,
            },
        )
        self.assertTrue(report["checks"][RULE]["complete"])
        self.assertEqual(report["diagnostics"], [])
        project.config(
            sections.replace(
                "[checks.cross_component_definition]\n", "[checks.cross_component_definition]\nenabled = false\n"
            )
        )
        report = project.check(commands, 1)
        self.assertNotIn(RULE, report["checks"])
        self.assertEqual(
            [item["rule"] for item in report["findings"]],
            ["external_definition_declared"] * 2,
        )
        project.config(sections.replace("[checks.external_definition_declared]\n", ""))
        report = project.check(commands, 1)
        self.assertNotIn("external_definition_declared", report["checks"])
        self.assertEqual([item["rule"] for item in report["findings"]], [RULE])
        self.assertEqual(report["diagnostics"], [])

    def test_template_definitions_follow_their_declarations(self):
        project = self.project
        project.config(
            """
[checks.cross_component_definition]
[components.api]
headers = ["include/api.hpp"]
sources = ["client.cpp"]
[components.impl]
sources = ["impl.cpp"]
"""
        )
        project.write(
            "include/api.hpp",
            "#pragma once\n"
            "namespace api {\n"
            "template <class T> T select(T value);\n"
            "template <class T> struct Box { T value; T get(); };\n"
            "template <class T> struct Declared;\n"
            "template <> struct Declared<bool> { static int ready(); };\n"
            "template <class T> extern T shared;\n"
            "}\n",
        )
        project.write("client.cpp", '#include "api.hpp"\nlong local = api::select(1L);\napi::Box<double> box;\n')
        project.write(
            "impl.cpp",
            '#include "api.hpp"\n'
            "template <class U> U api::select(U value) { return value; }\n"
            "template <class U> U api::Box<U>::get() { return value; }\n"
            "int api::Declared<bool>::ready() { return 1; }\n"
            "template struct api::Box<int>;\n",
        )
        report = project.check(
            [project.command("client.cpp"), project.command("impl.cpp")], 1
        )
        found = {
            item["evidence"][0]["symbol"]: sites(item["evidence"][0])
            for item in report["findings"]
        }
        # The implicit instantiations in the client and the explicit one in impl are
        # no definitions of entities the header declares.
        self.assertEqual(set(found), {"api::select", "api::Box::get", "api::Declared::ready"})
        self.assertEqual(found["api::select"], (("api.hpp", "api", 3, [0, 1]), ("impl.cpp", "impl", 2, [1])))
        self.assertEqual(found["api::Box::get"][0][:3], ("api.hpp", "api", 4))
        self.assertEqual(found["api::Declared::ready"][0][:3], ("api.hpp", "api", 6))
        self.assertEqual(report["diagnostics"], [])

    def test_defined_and_undefined_macros_are_ordered_deterministically(self):
        project = self.project
        project.config(
            """
[checks.cross_component_definition]
[components.api]
headers = ["include/api.hpp"]
sources = ["client.cpp"]
[components.impl]
sources = ["impl.cpp"]
"""
        )
        # The same definition is observed in two configurations that differ by an
        # explicit -D and -U of one macro; ordering them must not compare a value
        # with its absence.
        project.write("include/api.hpp", "#pragma once\nint probe();\n")
        project.write("client.cpp", '#include "api.hpp"\nint use = probe();\n')
        project.write("impl.cpp", "int probe() { return 0; }\n")
        commands = [
            project.command("client.cpp"),
            project.command("impl.cpp", "-DFEATURE=1"),
            project.command("impl.cpp", "-UFEATURE"),
        ]
        report = project.check(commands, 1)
        (finding,) = report["findings"]
        evidence = finding["evidence"][0]
        self.assertEqual(evidence["declaration"]["compile_entries"], [0])
        self.assertEqual(evidence["definition"]["compile_entries"], [1, 2])
        self.assertEqual(evidence["compile_entries"], [0, 1, 2])
        self.assertEqual(report["status"], "violations")
        self.assertEqual(report["diagnostics"], [])
        # A declaration observed under both flags and a definition that excludes
        # both still reports its evidence with every configuration in order.
        project.write(
            "client.cpp",
            '#include "api.hpp"\n#if FEATURE == 1\nint use = probe();\n#endif\n',
        )
        commands = [
            project.command("client.cpp", "-DFEATURE=1"),
            project.command("client.cpp", "-UFEATURE"),
            project.command("impl.cpp", "-DFEATURE=2"),
        ]
        report = project.check(commands, 2)
        (gap,) = [item for item in report["diagnostics"] if item["rule"] == RULE]
        self.assertEqual(gap["code"], "exclusive_configuration")
        self.assertEqual(
            gap["declaration"]["configurations"], [["-UFEATURE"], ["-DFEATURE=1"]]
        )
        self.assertEqual(gap["definition"]["configurations"], [["-DFEATURE=2"]])
        self.assertEqual(gap["declaration"]["compile_entries"], [0, 1])
        self.assertEqual(gap["compile_entries"], [0, 1, 2])
        self.assertEqual(
            gap["conflicts"],
            ["-DFEATURE=1 against -DFEATURE=2", "-UFEATURE against -DFEATURE=2"],
        )
        self.assertEqual(report["status"], "incomplete")


if __name__ == "__main__":
    unittest.main()
