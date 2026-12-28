"""One offline gate for contributors and CI. Run privacy checks first."""

import ast
import hashlib
import json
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
    worker = ROOT / "worker"
    base = (worker / "Dockerfile").read_text().splitlines()[0].removeprefix("FROM ")
    if not re.fullmatch(r"python:3[.]13-slim-trixie@sha256:[0-9a-f]{64}", base):
        sys.exit("Review the worker base")
    wheels = hashlib.sha256((worker / "requirements.txt").read_bytes()).hexdigest()
    for pin in actions + images + [base, wheels]:
        if pin not in ledger:
            sys.exit("Missing component review for pinned dependency")
    nano = (ROOT / "dev/nano.py").read_text()
    review = (ROOT / "docs/NANO_LICENSES.md").read_text()
    pins = set(re.findall(r'"([a-f0-9]{64})"', nano))
    small = (ROOT / "docs/SMALL.md").read_text()
    extra = {pin for pin in pins if pin not in review}
    if len(pins) != 6 or len(extra) != 1 or any(pin not in small for pin in extra):
        sys.exit("Missing RF-DETR or wheel license evidence")
    component = "custom_components/camera_intelligence"
    manifest = json.loads((ROOT / component / "manifest.json").read_text())
    if (
        manifest["requirements"] != []
        or manifest["dependencies"] != ["camera"]
        or manifest["domain"] != "camera_intelligence"
        or not manifest["config_flow"]
    ):
        sys.exit("Review the development integration manifest")
    json.loads((ROOT / component / "translations/en.json").read_text())
    for folder in ("tools", "dev", "tests", component):
        for path in (ROOT / folder).glob("*.py"):
            allowed = set(sys.stdlib_module_names)
            if folder == component:
                allowed.update({"homeassistant", "probatio"})
                if path.stem == "pairing":
                    allowed.add("aiohttp")
                if path.stem == "camera":
                    allowed.add("PIL")
            if folder == "tools":
                allowed.update({"privacy", "tools"})
            if folder == "tools" and path.name in (
                "pi_bench.py",
                "ha_lab.py",
                "export_scenes.py",
            ):
                allowed.add("dev")
            if folder == "dev" and path.stem == "https_worker":
                allowed.update({"dev", "onnxruntime", "numpy", "PIL"})
            if folder == "dev" and path.name == "nano.py":
                allowed.update({"onnxruntime", "packaging", "numpy", "PIL"})
            if folder == "tests":
                allowed.update({"tools", "dev"})
            if folder == "dev" and path.name in ("smoke.py", "benchmark.py"):
                allowed.update({"homeassistant", "PIL", "smoke", "worker"})
            if folder == "dev" and path.name == "scenes.py":
                allowed.add("PIL")
            if folder == "dev" and path.name == "scene_eval.py":
                allowed.update(
                    {
                        "homeassistant",
                        "metrics",
                        "visits",
                        "held_out",
                        "spatial_suite",
                        "scenes",
                        "scene_wire",
                        "worker",
                        "smoke",
                        "custom_components",
                    }
                )
            if folder == "dev" and path.name == "integration.py":
                allowed.add("probatio")
                allowed.update(
                    {
                        "homeassistant",
                        "benchmark",
                        "scene_wire",
                        "smoke",
                        "worker",
                        "custom_components",
                    }
                )
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Import):
                    modules = [item.name for item in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if (
                        folder == component
                        and node.level == 1
                        and node.module
                        and (path.parent / (node.module + ".py")).is_file()
                    ):
                        continue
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
