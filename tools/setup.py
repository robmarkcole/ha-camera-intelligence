"""Opt in to this checkout's local identity and reviewed hooks."""

import subprocess

from privacy import EMAIL, NAME, ROOT

for key, value in {
    "user.name": NAME,
    "user.email": EMAIL,
    "user.useConfigOnly": "true",
    "commit.gpgSign": "false",
    "core.hooksPath": ".githooks",
}.items():
    subprocess.run(["git", "config", "--local", key, value], cwd=ROOT, check=True)
print("Project identity and local privacy hooks configured.")
