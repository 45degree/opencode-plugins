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
            argv = msvc_arguments(["cl", "/Iinclude", "/c", "core.cpp"], None)
        self.assertEqual(
            [argv[index + 1] for index, item in enumerate(argv) if item == "-isystem"],
            ["/msvc", "/sdk"],
        )
        # The project's own /I entries come first, then the environment.
        self.assertLess(argv.index("-Iinclude"), argv.index("-isystem"))

    def test_the_target_follows_the_developer_prompt(self):
        with mock.patch.dict(os.environ, {"VSCMD_ARG_TGT_ARCH": "x86"}):
            argv = msvc_arguments(["cl", "/Iinclude", "/c", "core.cpp"], None)
        self.assertEqual(argv[argv.index("-target") + 1], "i686-pc-windows-msvc")

    def test_the_translated_line_starts_with_a_clang_program_name(self):
        from cpp_arch_check.inputs.compilation import analysis_arguments

        argv = analysis_arguments(["cl.exe", "/c", "core.cpp"], None)
        self.assertEqual(argv[0], "clang")
        self.assertIn("-target", argv)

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

    def test_common_cmake_options_are_ignored(self):
        argv = msvc_arguments(
            [
                "cl",
                "/W3",
                "/WX",
                "/Ob2",
                "/GS-",
                "/MP",
                "/EHsc",
                "/RTC1",
                "/c",
                "core.cpp",
            ],
            None,
        )
        self.assertIn("core.cpp", argv)
        self.assertFalse(
            [item for item in argv if item.startswith(("/w", "/ob", "/gs", "/mp"))]
        )

    def test_external_include_directories_become_system_headers(self):
        with mock.patch.dict(os.environ, {"INCLUDE": ""}):
            argv = msvc_arguments(
                ["cl", "/external:Ivendor", "/external:W0", "/c", "core.cpp"], None
            )
        self.assertEqual(
            [argv[index + 1] for index, item in enumerate(argv) if item == "-isystem"],
            ["vendor"],
        )

    def test_typed_input_files_keep_the_file(self):
        argv = msvc_arguments(["cl", "/Tpfoo.cpp", "/c"], None)
        self.assertEqual(argv[argv.index("-x") + 1], "c++")
        self.assertIn("foo.cpp", argv)

    def test_rtti_and_c_standards_are_translated(self):
        argv = msvc_arguments(["cl", "/GR", "/std:c11", "/c", "core.c"], None)
        self.assertIn("-frtti", argv)
        self.assertIn("-std=c11", argv)

    def test_float_model_is_dropped_but_a_pch_file_is_refused(self):
        argv = msvc_arguments(["cl", "/fp:strict", "/c", "core.cpp"], None)
        self.assertNotIn("/fp:strict", argv)
        with self.assertRaisesRegex(ValueError, "unsupported compiler argument"):
            msvc_arguments(["cl", "/Fpcore.pch", "/c", "core.cpp"], None)

    def test_unknown_architectures_are_refused(self):
        with self.assertRaisesRegex(ValueError, "unsupported compiler argument"):
            msvc_arguments(["cl", "/arch:nonsense", "/c", "core.cpp"], None)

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
