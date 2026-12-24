"""Use an explicitly selected package or rebuild the local offline test executable."""
import os
import subprocess
from pathlib import Path


def core_path():
    if "TRACE_TEST_CORE" in os.environ:
        binary = Path(os.environ["TRACE_TEST_CORE"]).resolve()
    else:
        root = Path(__file__).resolve().parents[2]
        target = root / "target"
        subprocess.run(
            ["cargo", "build", "--offline", "--locked", "--release", "-p", "trace-core",
             "--bin", "trace-core", "--target-dir", str(target)],
            cwd=root, check=True,
        )
        binary = target / "release" / "trace-core"
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise FileNotFoundError(f"Expected trace-core executable at {binary}")
    return binary
