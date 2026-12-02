"""Pack the repaired platform wheel into a shiv zipapp (.pyz).

`tools/build_wheel.py` produces a platform-repaired wheel with libclang and
its dynamic dependencies bundled. That wheel is only an intermediate artifact:
this script packs it into `dist/cpp-arch-check-<version>-<platform>.pyz`, a
single self-contained zipapp that any Python 3 interpreter can run
(`python3 <pyz>`, or directly on POSIX thanks to the `#!/usr/bin/env python3`
shebang). The wheel is deleted afterwards, so dist/ only ever contains pyz.

The build interpreter must match the wheel's ABI tag (cp315); inside the Pixi
environment that is always the case.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_wheel import DIST, main as build_repaired_wheel  # noqa: E402

ENTRY_POINT = "cpp_arch_check.cli:main"


def _split_wheel_name(name: str) -> tuple[str, str]:
    # e.g. cpp_arch_check-0.3.1-cp315-cp315-macosx_11_0_arm64.whl
    parts = name.removesuffix(".whl").split("-")
    if len(parts) < 5:
        raise SystemExit(f"unexpected wheel file name: {name}")
    return parts[1], parts[-1]


def main() -> int:
    shiv = shutil.which("shiv")
    if shiv is None:
        raise SystemExit(
            "shiv is not installed; it is a pypi-dependency of the Pixi "
            "environment, run `pixi install` first"
        )

    build_repaired_wheel()
    wheels = sorted(DIST.glob("*.whl"))
    if not wheels:
        raise SystemExit("the wheel build produced nothing to pack")

    packed = []
    for wheel in wheels:
        version, platform = _split_wheel_name(wheel.name)
        target = DIST / f"cpp-arch-check-{version}-{platform}.pyz"
        subprocess.run(
            [
                shiv,
                "-c", "cpp-arch-check",
                "-e", ENTRY_POINT,
                "-o", str(target),
                str(wheel),
            ],
            cwd=ROOT,
            check=True,
        )
        wheel.unlink()
        packed.append(target)

    print("packed:")
    for pyz in packed:
        print(pyz)
    return 0


if __name__ == "__main__":
    sys.exit(main())
