from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*arguments: str) -> None:
    print(f"\n==> {' '.join(arguments)}", flush=True)
    env = os.environ.copy()
    source = str(ROOT / "src")
    env["PYTHONPATH"] = (
        source if not env.get("PYTHONPATH") else source + os.pathsep + env["PYTHONPATH"]
    )
    env.setdefault("UV_CACHE_DIR", "/tmp/evogen-uv-cache")
    subprocess.run(arguments, cwd=ROOT, env=env, check=True)


def verify_wheel_entry_point(directory: Path) -> None:
    wheels = sorted(directory.glob("*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"Expected one wheel in {directory}, found {wheels}")
    with zipfile.ZipFile(wheels[0]) as archive:
        retired_paths = [
            name
            for name in archive.namelist()
            if name.startswith("evogen/integrations/kenshi/")
        ]
        if retired_paths:
            raise RuntimeError(
                "Wheel contains the retired production KAE normalizer: "
                f"{retired_paths}"
            )
        metadata_paths = [
            name for name in archive.namelist() if name.endswith(".dist-info/entry_points.txt")
        ]
        if len(metadata_paths) != 1:
            raise RuntimeError(
                f"Expected one entry_points.txt in {wheels[0]}, found {metadata_paths}"
            )
        metadata = archive.read(metadata_paths[0]).decode("utf-8")
    expected = (
        "[evogen.subjects]\n"
        "microworld = evogen.demo.microworld.plugin:build_subject_plugin"
    )
    if expected not in metadata:
        raise RuntimeError(
            "Wheel entry-point metadata does not contain the exact bundled microworld "
            f"registration:\n{metadata}"
        )


def main() -> None:
    run(sys.executable, "-m", "compileall", "-q", "src", "tests")
    run("ruff", "check", ".")
    run("mypy", "src")
    build_directory = ROOT / "build"
    if build_directory.is_symlink():
        raise RuntimeError(f"Refusing to clean symlinked build directory: {build_directory}")
    shutil.rmtree(build_directory, ignore_errors=True)
    with tempfile.TemporaryDirectory(prefix="evogen-wheel-verify-") as directory:
        wheel_directory = Path(directory)
        run("uv", "build", "--wheel", "--out-dir", str(wheel_directory))
        verify_wheel_entry_point(wheel_directory)
    run(sys.executable, "-m", "pytest", "-q")
    with tempfile.TemporaryDirectory(prefix="evogen-verify-") as directory:
        workspace = Path(directory) / "workspace"
        run(
            sys.executable,
            "-m",
            "evogen",
            "demo",
            "--workspace",
            str(workspace),
            "--clean",
        )
        audited = subprocess.run(
            [sys.executable, "-m", "evogen.demo.microworld.audit", "-w", str(workspace)],
            cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True,
        )
        print(audited.stdout, end="")
        rows = json.loads(audited.stdout)
    run("git", "diff", "--check")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as out:
            print("### Deterministic microworld evidence", file=out)
            print("|Arm|Successes / trials|Blocked|Total steps|", file=out)
            print("|---|---:|---:|---:|", file=out)
            for name in ("baseline", "candidate"):
                row = rows[name]
                print(f"|{name}|{row['successes']} / {row['trials']}|"
                      f"{row['blocked']}|{row['steps']}|", file=out)


if __name__ == "__main__":
    main()
