import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


# One process keeps the suite fast; CPP_ARCH_CHECK_TEST_JOBS runs every check
# through the parallel path instead, to compare it with the serial one.
JOBS = os.environ.get("CPP_ARCH_CHECK_TEST_JOBS", "1")


class Project:
    """A small C++ project checked through the real CLI."""

    def __init__(self, case):
        self.case = case
        temporary = tempfile.TemporaryDirectory(prefix="cpp architecture ")
        case.addCleanup(temporary.cleanup)
        # Clang reports real paths, so the expected paths must not keep a
        # symlinked spelling such as /var on macOS.
        self.root = Path(temporary.name).resolve()

    def write(self, name, contents):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # Bytes, not text mode: fixtures keep LF on Windows, where Clang
        # offsets are compared against them.
        path.write_bytes(contents.encode("utf-8"))

    def path(self, name):
        return str(self.root / name)

    def config(self, sections):
        self.write(
            "cpp-arch-check.toml",
            'version = 1\ncompile_commands = "build/compile_commands.json"\n'
            'output = "build/report.json"\n' + sections,
        )

    def command(self, file, *flags, driver="c++", text=False, **extra):
        arguments = [
            driver,
            "-std=c++20" if driver == "c++" else "-std=c11",
            "-Iinclude",
            *flags,
            "-c",
            file,
            "-o",
            "build/file.o",
        ]
        if text:
            return {
                "directory": "..",
                "file": file,
                "command": " ".join(shlex.quote(argument) for argument in arguments),
                **extra,
            }
        return {"directory": "..", "file": file, "arguments": arguments, **extra}

    def check(self, commands, expected_status, *arguments):
        self.write("build/compile_commands.json", json.dumps(commands))
        # Every check parses for real; a test that exercises the cache says so.
        if not {"--cache", "--no-cache"} & set(arguments):
            arguments = ("--no-cache", *arguments)
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "cpp_arch_check.cli",
                "--config",
                str(self.root / "cpp-arch-check.toml"),
                "--jobs",
                JOBS,
                *arguments,
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        path = self.root / "build/report.json"
        contents = path.read_text() if path.exists() else ""
        self.case.assertEqual(
            run.returncode, expected_status, f"{run.stderr}\n{contents}"
        )
        self.case.assertFalse((self.root / "build/file.o").exists())
        return json.loads(contents) if contents else None
