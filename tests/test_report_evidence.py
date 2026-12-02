import unittest

from project import Project


class ReportEvidenceTest(unittest.TestCase):
    def test_unresolved_reference_keeps_all_observing_entries_at_one_site(self):
        project = Project(self)
        project.config(
            """
[checks.transitive_include]

[components.core]
headers = ["include/core.hpp"]
sources = ["first.cpp", "second.cpp"]
"""
        )
        project.write(
            "include/core.hpp",
            """#pragma once
template <class T> void run(T& value) {
    value.first();
    value.second();
}
""",
        )
        for source in ("first.cpp", "second.cpp"):
            project.write(source, '#include "core.hpp"\n')

        report = project.check(
            [project.command("first.cpp"), project.command("second.cpp")], 2
        )
        gaps = [
            item
            for item in report["diagnostics"]
            if item["code"] == "unresolved_reference"
        ]
        self.assertEqual(
            [(item["file"], item["line"], item["compile_entries"]) for item in gaps],
            [(project.path("include/core.hpp"), line, [0, 1]) for line in (3, 4)],
        )
