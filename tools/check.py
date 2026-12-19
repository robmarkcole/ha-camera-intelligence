"""One offline gate for contributors and CI. Run privacy checks first."""

import ast
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def check_components():
    ledger = (ROOT / "docs/COMPONENTS.md").read_text()
    workflow = (ROOT / ".github/workflows/check.yml").read_text()
    actions = re.findall(r"uses:\s*(\S+)", workflow)
    if len(actions) != 1 or not re.fullmatch(
        r"actions/checkout@[0-9a-f]{40}", actions[0]
    ):
        sys.exit("Review the workflow dependencies")
    images = re.findall(r'IMAGE = "([^"]+)"', (ROOT / "tools/dev_ha.py").read_text())
    if len(images) != 1 or not re.fullmatch(
        r"ghcr.io/home-assistant/home-assistant@sha256:[0-9a-f]{64}", images[0]
    ):
        sys.exit("Review the dev image")
    for pin in actions + images:
        if pin not in ledger:
            sys.exit("Missing component review for pinned dependency")
    nano = (ROOT / "dev/nano.py").read_text()
    review = (ROOT / "docs/NANO_LICENSES.md").read_text()
    pins = set(re.findall(r'"([a-f0-9]{64})"', nano))
    if len(pins) != 5 or any(pin not in review for pin in pins):
        sys.exit("Missing Nano or wheel license evidence")
    for folder in ("tools", "dev", "tests"):
        for path in (ROOT / folder).glob("*.py"):
            allowed = set(sys.stdlib_module_names)
            if folder == "tools":
                allowed.update({"privacy", "tools"})
            if folder == "tools" and path.name == "pi_bench.py":
                allowed.add("dev")
            if folder == "dev" and path.name == "nano.py":
                allowed.update({"onnxruntime", "packaging", "numpy", "PIL"})
            if folder == "tests":
                allowed.update({"tools", "dev"})
            if folder == "dev" and path.name in ("smoke.py", "benchmark.py"):
                allowed.update({"homeassistant", "PIL", "smoke", "worker"})
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Import):
                    modules = [item.name for item in node.names]
                elif isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                else:
                    continue
                if any(module.split(".")[0] not in allowed for module in modules):
                    sys.exit("Unexpected import. Review component before use.")


if __name__ == "__main__":
    try:
        run(sys.executable, "-I", "tools/privacy.py")
        run("git", "diff", "--check", "HEAD", "--")
        check_components()
        run(sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests")
    except subprocess.CalledProcessError:
        sys.exit(1)
    print("Offline checks passed.")
