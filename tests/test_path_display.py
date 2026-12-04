"""Relative paths are shown with forward slashes on every platform.

Findings and ownership drafts quote paths below the project root. Windows
spells them with backslashes, which TOML files and readers do not expect.
"""

from pathlib import PureWindowsPath
import unittest

from cpp_arch_check.inputs.ownership import _display
from cpp_arch_check.rules.conventions.layout import _relative


class PathDisplayTest(unittest.TestCase):
    ROOT = PureWindowsPath("C:/work/project")

    def test_paths_below_the_root_use_forward_slashes(self):
        inside = self.ROOT / "include" / "parser.h"
        self.assertEqual(_display(inside, self.ROOT), "include/parser.h")
        self.assertEqual(_relative(inside, self.ROOT), "include/parser.h")

    def test_paths_outside_the_root_keep_the_platform_spelling(self):
        outside = PureWindowsPath("D:/vendor/api.hpp")
        self.assertEqual(_display(outside, self.ROOT), "D:\\vendor\\api.hpp")
        self.assertEqual(_relative(outside, self.ROOT), "D:\\vendor\\api.hpp")


if __name__ == "__main__":
    unittest.main()
