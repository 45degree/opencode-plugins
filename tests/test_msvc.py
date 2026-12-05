"""MSVC command lines become libclang arguments."""

import os
import unittest
from unittest import mock

from cpp_arch_check.inputs.msvc import msvc_arguments


class MsvcArgumentsTest(unittest.TestCase):
    def test_a_typical_command_line_is_translated(self):
        argv = msvc_arguments(
            [
                "cl.exe",
                "/nologo",
                "/DWIN32",
                "/D",
                "_WINDOWS",
                "/EHsc",
                "/MD",
                "/O2",
                "/std:c++20",
                "/Iinclude",
                "/c",
                "core.cpp",
                "/Fobuild\\core.obj",
            ],
            None,
        )
        self.assertIn("-DWIN32", argv)
        self.assertIn("-D_WINDOWS", argv)
        self.assertIn("-Iinclude", argv)
        self.assertIn("-std=c++20", argv)
        self.assertIn("core.cpp", argv)
        self.assertNotIn("/nologo", argv)
        self.assertNotIn("/O2", argv)
        self.assertNotIn("/Fobuild\\core.obj", argv)
        self.assertEqual(argv[argv.index("-target") + 1], "x86_64-pc-windows-msvc")

    def test_include_directories_come_from_the_environment(self):
        with mock.patch.dict(
            os.environ, {"INCLUDE": os.pathsep.join(["/msvc", "/sdk"])}
        ):
            argv = msvc_arguments(["cl", "/c", "core.cpp"], None)
        self.assertEqual(
            [argv[index + 1] for index, item in enumerate(argv) if item == "-isystem"],
            ["/msvc", "/sdk"],
        )

    def test_the_target_follows_the_developer_prompt(self):
        with mock.patch.dict(os.environ, {"VSCMD_ARG_TGT_ARCH": "x86"}):
            argv = msvc_arguments(["cl", "/c", "core.cpp"], None)
        self.assertEqual(argv[argv.index("-target") + 1], "i686-pc-windows-msvc")

    def test_linker_arguments_are_ignored(self):
        argv = msvc_arguments(
            ["cl", "/c", "core.cpp", "/link", "/SUBSYSTEM:CONSOLE"], None
        )
        self.assertIn("core.cpp", argv)
        self.assertNotIn("/SUBSYSTEM:CONSOLE", argv)

    def test_language_and_character_options_are_translated(self):
        argv = msvc_arguments(
            ["cl", "/TP", "/utf-8", "/GR-", "/MTd", "/c", "core.cpp"], None
        )
        self.assertEqual(argv[argv.index("-x") + 1], "c++")
        self.assertIn("-finput-charset=UTF-8", argv)
        self.assertIn("-fexec-charset=UTF-8", argv)
        self.assertIn("-fno-rtti", argv)
        self.assertIn("-fms-runtime-lib=static_dbg", argv)

    def test_precompiled_headers_are_refused(self):
        with self.assertRaisesRegex(ValueError, "unsupported compiler argument"):
            msvc_arguments(["cl", "/Yu:core.h", "/c", "core.cpp"], None)

    def test_unknown_options_are_refused(self):
        with self.assertRaisesRegex(ValueError, "unsupported compiler argument"):
            msvc_arguments(["cl", "/frobnicate", "/c", "core.cpp"], None)

    def test_a_missing_option_value_is_reported(self):
        with self.assertRaisesRegex(ValueError, "missing /I value"):
            msvc_arguments(["cl", "/I"], None)


if __name__ == "__main__":
    unittest.main()
