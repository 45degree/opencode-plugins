"""Build a platform wheel and repair its native dependencies.

setuptools builds the wheel in ``dist-raw`` with libclang, the Clang resource
headers and the Python clang bindings already inside the package.  What
happens next depends on the platform:

* macOS: delocate copies the dylibs libclang links against into the wheel.
* Linux: auditwheel does the same for shared objects and sets the manylinux
  tag.
* Windows: nothing is left to repair.  build_support has copied every DLL
  dependency next to libclang, because the wheel has no extension module for
  delvewheel to start from.

``dist`` only ever contains the final wheels.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "dist-raw"
DIST = ROOT / "dist"

def _run(command, env=None):
    print("+", " ".join(str(item) for item in command), flush=True)
    subprocess.run(command, cwd=ROOT, env=env, check=True)


def _tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise SystemExit(
            f"{name} is not installed; install the platform repair tool in the "
            "Pixi environment before building a distributable wheel"
        )
    return path


def _with_path(variable: str, directory: Path) -> dict:
    env = os.environ.copy()
    current = env.get(variable)
    env[variable] = os.pathsep.join(
        [str(directory), current] if current else [str(directory)]
    )
    return env


def _repair(wheel: Path) -> None:
    if sys.platform == "darwin":
        # delocate-wheel is normally a /bin/sh wrapper; macOS strips
        # DYLD_LIBRARY_PATH when launching it.  Set the variable inside Python.
        library = str(Path(sys.prefix) / "lib")
        delocate = (
            "import os\n"
            f"os.environ['DYLD_LIBRARY_PATH'] = {library!r}\n"
            "from delocate.cmd.delocate_wheel import main\n"
            "raise SystemExit(main())\n"
        )
        _run([sys.executable, "-c", delocate, "-w", str(DIST), str(wheel)])
    elif sys.platform.startswith("linux"):
        env = _with_path("LD_LIBRARY_PATH", Path(sys.prefix) / "lib")
        _run([_tool("auditwheel"), "repair", "-w", str(DIST), str(wheel)], env=env)
    elif sys.platform == "win32":
        shutil.copy2(wheel, DIST / wheel.name)
    else:
        raise SystemExit(f"unsupported platform: {sys.platform}")


def main() -> int:
    for directory in (RAW, DIST):
        shutil.rmtree(directory, ignore_errors=True)
    RAW.mkdir()
    DIST.mkdir()

    _run(
        [
            sys.executable,
            "-m",
            "build",
            "--wheel",
            "--no-isolation",
            "--outdir",
            str(RAW),
        ]
    )
    wheels = sorted(RAW.glob("*.whl"))
    if len(wheels) != 1:
        raise SystemExit(f"expected one wheel from the build, found {len(wheels)}")

    _repair(wheels[0])

    repaired = sorted(DIST.glob("*.whl"))
    if len(repaired) != 1:
        raise SystemExit(f"expected one repaired wheel, found {len(repaired)}")
    shutil.rmtree(RAW, ignore_errors=True)
    for wheel in repaired:
        print(wheel)
    return 0


if __name__ == "__main__":
    sys.exit(main())
