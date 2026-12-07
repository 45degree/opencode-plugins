"""The parallel check writes the report of the serial one."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

try:
    from project import Project
except ImportError:  # discovered from the repository root
    from tests.project import Project

from cpp_arch_check import cli
from cpp_arch_check.analysis import worker
from cpp_arch_check.analysis.pipeline import Pipeline


TESTS = Path(__file__).resolve().parent


def _crash(task):
    """A worker that dies the way a crashing libclang does."""
    os._exit(1)


def crashing_main(config, jobs):
    """Run a check whose workers die; the crash test runs this in a child."""
    worker.analyze = _crash
    return cli.main(["--config", config, "--jobs", jobs])


def _process(task):
    """The process that runs a task; the wait lets a second worker take one."""
    time.sleep(0.2)
    return os.getpid()


class PipelineTest(unittest.TestCase):
    def test_more_than_one_job_runs_the_analyses_in_other_processes(self):
        with Pipeline(1) as pipeline:
            results = [result for _, result in pipeline.run(_process, range(2))]
        self.assertEqual(results, [os.getpid()] * 2)
        with Pipeline(2) as pipeline:
            results = {result for _, result in pipeline.run(_process, range(4))}
        self.assertNotIn(os.getpid(), results)
        self.assertEqual(len(results), 2)


class ParallelCheckTest(unittest.TestCase):
    def setUp(self):
        self.project = Project(self)

    def write_project(self):
        """Findings that a worker decides or that virtual parses show.

        The interface header fails as C for its C client, a definition is
        reported for two compile commands of one source, a friend crosses
        components, and two headers parse only with a forced preinclude.
        """
        project = self.project
        project.config(
            """
[checks.external_definition_declared]
[checks.cross_component_friends]
[checks.transitive_include]
[checks.header_isolation]
[checks.procedural_interface]
[procedural_interfaces.geometry]
components = { z_point = "point" }
[components.point]
headers = ["include/point.hpp"]
sources = ["src/point.cpp"]
[components.z_point]
headers = ["include/z_point.h"]
sources = ["src/z_point.cpp"]
[components.widget]
headers = ["include/widget.hpp"]
sources = ["widget.cpp"]
[components.canvas]
headers = ["include/canvas.hpp"]
sources = ["canvas.cpp"]
[components.graph]
headers = ["include/graph.hpp"]
sources = ["graph.cpp"]
[components.core]
headers = ["include/a.hpp", "include/b.hpp"]
sources = ["forced.cpp"]
"""
        )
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
        # Spelled in C++ only: no plain C client can include it.
        project.write(
            "include/z_point.h",
            "#ifndef INCLUDED_Z_POINT\n#define INCLUDED_Z_POINT\nnamespace geo {\n"
            'class Point;\n}\nextern "C" {\ntypedef geo::Point z_point;\n'
            "z_point *z_point_create(int x);\nvoid z_point_destroy(z_point *object);\n}\n"
            "#endif\n",
        )
        project.write(
            "src/z_point.cpp",
            '#include "z_point.h"\n#include "point.hpp"\n'
            "z_point *z_point_create(int x) { return new geo::Point(x); }\n"
            "void z_point_destroy(z_point *object) { delete object; }\n",
        )
        project.write("main.c", '#include "z_point.h"\nint main(void) { return 0; }\n')
        project.write("include/widget.hpp", "#pragma once\nvoid published();\n")
        project.write(
            "widget.cpp",
            '#include "widget.hpp"\nvoid published() {}\nvoid helper() {}\n',
        )
        project.write(
            "include/canvas.hpp",
            "#pragma once\nclass Canvas {\npublic:\n  void paint();\n"
            "  friend class RenderGraph;\n};\n",
        )
        project.write(
            "include/graph.hpp",
            "#pragma once\nclass Canvas;\n"
            "class RenderGraph { public: void visit(Canvas &c); };\n",
        )
        project.write("canvas.cpp", '#include "canvas.hpp"\nvoid Canvas::paint() {}\n')
        project.write(
            "graph.cpp",
            '#include "graph.hpp"\n#include "canvas.hpp"\n'
            "void RenderGraph::visit(Canvas &c) { c.paint(); }\n",
        )
        project.write("include/provider.hpp", "#pragma once\nstruct Provider {};\n")
        # Both headers use what only the forced preinclude provides.
        project.write(
            "include/a.hpp",
            "#pragma once\ninline int read(const Provider &) { return 0; }\n",
        )
        project.write("include/b.hpp", '#pragma once\n#include "a.hpp"\n')
        project.write("forced.cpp", '#include "a.hpp"\n#include "b.hpp"\n')
        command = project.command
        return [
            command("src/point.cpp"),
            command("src/z_point.cpp"),
            command("main.c", driver="cc"),
            command("widget.cpp"),
            command("widget.cpp", "-DEXTRA=1"),
            command("canvas.cpp"),
            command("graph.cpp"),
            command("forced.cpp", "-include", "provider.hpp"),
        ]

    def check(self, commands, *arguments):
        """Run the CLI; return its exit code, the report text and stderr."""
        self.project.write("build/compile_commands.json", json.dumps(commands))
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "cpp_arch_check.cli",
                "--config",
                str(self.project.root / "cpp-arch-check.toml"),
                # The cache would hand the same bytes to every run.
                "--no-cache",
                *arguments,
            ],
            cwd=self.project.root,
            capture_output=True,
            text=True,
        )
        path = self.project.root / "build/report.json"
        return run.returncode, path.read_text() if path.exists() else None, run.stderr

    def test_parallel_reports_are_the_serial_report(self):
        commands = self.write_project()
        status, serial, error = self.check(commands, "--jobs", "1")
        self.assertEqual((status, error), (2, ""), error)
        report = json.loads(serial)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(
            {item["rule"] for item in report["findings"]},
            {
                "external_definition_declared",
                "cross_component_friends",
                "header_isolation",
                "procedural_interface",
            },
        )
        # The C client cannot parse the interface header.
        failed = [
            item for item in report["diagnostics"] if item["code"] == "analysis_failed"
        ]
        self.assertEqual([Path(item["file"]).name for item in failed], ["main.c"])
        kinds = {
            item["rule"]: item["evidence"][0]["kind"]
            for item in report["findings"]
            if item["rule"] in {"header_isolation", "procedural_interface"}
        }
        self.assertEqual(
            kinds,
            {"header_isolation": "forced_include", "procedural_interface": "c_parse"},
        )
        isolated = [
            Path(item["evidence"][0]["header"]).name
            for item in report["findings"]
            if item["rule"] == "header_isolation"
        ]
        self.assertEqual(isolated, ["a.hpp", "b.hpp"])
        # Decided in two workers, the definition keeps one merged evidence.
        (declared,) = [
            item
            for item in report["findings"]
            if item["rule"] == "external_definition_declared"
        ]
        self.assertEqual(len(declared["evidence"]), 1)
        self.assertEqual(declared["evidence"][0]["compile_entries"], [3, 4])
        for jobs in ("2", "3"):
            with self.subTest(jobs=jobs):
                status, parallel, error = self.check(commands, "--jobs", jobs)
                self.assertEqual((status, error), (2, ""), error)
                self.assertEqual(parallel, serial)

    def test_a_dead_worker_ends_the_run_with_a_report(self):
        project = self.project
        project.config(
            """
[checks.own_header_first]
[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp", "more.cpp"]
"""
        )
        project.write("include/core.hpp", "#pragma once\n")
        for name in ("core.cpp", "more.cpp"):
            project.write(name, '#include "core.hpp"\nint x;\n')
        project.write(
            "build/compile_commands.json",
            json.dumps([project.command(name) for name in ("core.cpp", "more.cpp")]),
        )
        config = str(project.root / "cpp-arch-check.toml")
        # The timeout guards the suite: a pool that waited for the dead worker
        # would never return.
        run = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys, test_parallel; sys.exit(test_parallel.crashing_main("
                "sys.argv[1], sys.argv[2]))",
                config,
                "2",
            ],
            cwd=project.root,
            env={
                **os.environ,
                # The package may be importable from PYTHONPATH only, as where
                # the tests run against the pyz.
                "PYTHONPATH": os.pathsep.join(
                    [str(TESTS)]
                    + [
                        item
                        for item in os.environ.get("PYTHONPATH", "").split(os.pathsep)
                        if item
                    ]
                ),
            },
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(run.returncode, 2, run.stderr)
        report = json.loads((project.root / "build/report.json").read_text())
        self.assertEqual(report["status"], "error")
        self.assertEqual(
            [item["code"] for item in report["diagnostics"]], ["run_error"]
        )
        self.assertIn("--jobs 1", report["diagnostics"][0]["message"])

    def test_jobs_must_be_at_least_one(self):
        project = self.project
        project.config(
            """
[checks.own_header_first]
[components.core]
headers = ["include/core.hpp"]
sources = ["core.cpp"]
"""
        )
        project.write("include/core.hpp", "#pragma once\n")
        project.write("core.cpp", '#include "core.hpp"\nint x;\n')
        # A usage error writes nothing: the message goes to stderr alone.
        status, report, error = self.check([project.command("core.cpp")], "--jobs", "0")
        self.assertEqual((status, report), (2, None))
        self.assertIn("--jobs must be at least 1", error)


if __name__ == "__main__":
    unittest.main()
