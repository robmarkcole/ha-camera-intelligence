# Home Assistant Camera Intelligence

Local person and vehicle alerts for Home Assistant, with inference on a separate machine. Home Assistant will own cameras, credentials and automations. A paired worker will process selected snapshots and return observations.

**Development lab only.** Run a scripted smoke test or real RF-DETR Nano inference through a disposable Raspberry Pi 5 worker. See [720p measurements and stage timings](docs/NANO_LAB.md) and [the model and dependency decision](docs/NANO_LICENSES.md). The repository contains no weights, installable integration or persistent service.

## Start here

Use a full clone, Git and Python 3.11 or newer. Review [the local hooks](.githooks/) before enabling them. Setup changes only this clone's Git identity, signing and hooks. Check [contribution rules](CONTRIBUTING.md) before creating a branch.

```sh
python3 tools/setup.py
python3 -I tools/check.py
```

The check runs offline without Docker. It inspects Git history, staged and working files, component pins and imports, then runs the tests. No camera, HA account, model or key is needed.

## Try the dev HA loop

With a local Docker daemon, pull the pinned upstream Home Assistant image once. This can be a large download.

```sh
docker pull "$(python3 tools/dev_ha.py --image)"
python3 tools/dev_ha.py
```

A disposable Core instance creates a synthetic camera. The test retrieves a generated JPEG, checks a marker in a scripted worker and waits for the corresponding event. It reports median and p95 elapsed time over 100 samples after a warm-up. This measures local plumbing only. It excludes network transfer, real inference, arrival delay and phone delivery.

The container has no network, host mounts, published ports or persistent HA config. There is no target selector. **Dev HA only.** Never supply a household instance, camera feed, real configuration, identifiers or private data. See [privacy and incident handling](SECURITY.md).

## Measure the Pi round trip

See [the Pi lab protocol and measured results](docs/PI_LAB.md). The optional lab runs the worker in a separate network namespace over a fresh, verified SSH connection. HA stays offline. Both sides accept only the six generated JPEGs. The benchmark measures snapshot request to matching HA event, including the full image transfer.

## Project guide

- [Roadmap and acceptance criteria](ROADMAP.md) · [architecture and timing](docs/ARCHITECTURE.md)
- [Agent instructions](AGENTS.md) · [operator skill](skills/dev-ha/SKILL.md)
- [Component review](docs/COMPONENTS.md) · [Apache-2.0](LICENSE)
