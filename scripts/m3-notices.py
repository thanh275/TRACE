"""Include local license texts from the locked Rust workspace in the pilot."""
import json
import subprocess
import sys
from pathlib import Path

report = json.loads(subprocess.check_output(
    ["cargo", "metadata", "--offline", "--locked", "--format-version", "1",
     "--filter-platform", "aarch64-apple-darwin"]))
texts = {}
with Path(sys.argv[1]).open("w") as out:
    print("TRACE M3 · macOS arm64 · Rust workspace dependencies including build tools", file=out)
    for pkg in report["packages"]:
        if not pkg["source"]:
            continue
        name = pkg["name"] + " " + pkg["version"]
        print(name, pkg["license"], file=out)
        files = sorted(x for x in Path(pkg["manifest_path"]).parent.iterdir()
                       if x.is_file() and x.name.upper().startswith(("LICENSE", "LICENCE", "NOTICE", "COPYING")))
        if not files:
            raise ValueError("Missing notice " + name)
        for f in files:
            texts.setdefault(f.read_text(), []).append(name)
    for body, names in texts.items():
        print("\n" + ", ".join(names) + "\n" + body, file=out)
