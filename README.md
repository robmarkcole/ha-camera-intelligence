# Home Assistant Camera Intelligence

Local person and vehicle alerts for Home Assistant, with inference on a separate machine. Home Assistant will own cameras, credentials and automations. A paired worker will process selected snapshots and return observations.

**Marketplace pilot 0.5.0b1** · [Install and pair](docs/PILOT.md) after the
maintainer publishes the prerelease. This custom integration requires HA
Core 2026.12.2 or later and a separate worker for camera evaluation. It can
display an annotated camera. It does not send alerts in evaluation mode.
Only isolated development Core has been tested.

**Generated development lab.** Run a scripted smoke test or real RF-DETR Nano or [Small 448 INT8](docs/SMALL.md) inference through a disposable Raspberry Pi 5 worker. See the [persistent HTTPS worker lab](docs/WORKER.md), [720p measurements and stage timings](docs/NANO_LAB.md) and [the model and dependency decision](docs/NANO_LICENSES.md). Use disposable Core for repository testing. The repository contains no weights or production service.

For the [Docker installation and lifecycle commands](docs/WORKER.md#install-on-linux),
use `tools/workerctl.py`. It can build the verified ARM64 image, install a
worker with a persistent pairing volume and manage automatic startup.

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

## Install in development HA

Build a [development ZIP](docs/INTEGRATION.md#manual-installation) with
`python3 -B -m tools.package_component ../camera-intelligence-dev.zip`.
Extract it in the disposable HA configuration directory and restart Core.
Choose **Settings → Devices & services → Add integration → Camera Intelligence**.
Select a generated street or footpath camera. Standalone installations use
scripted detections. Real RF-DETR choices require the isolated lab worker.

For a separate opt-in test, the [evaluation workflow](docs/INTEGRATION.md#camera-evaluation)
can add a second camera displaying the latest snapshot with person and vehicle
boxes. It requires both worker opt-in and explicit consent in dev HA. Use
generated inputs for repository tests.

## Exercise the native integration

The [integration lab](docs/INTEGRATION.md) runs the actual HA config and options flows, camera API, event and sensor platforms, and bounded scheduler. Start with the scripted lab after pulling the pinned image.

```sh
python3 -B -m tools.ha_lab --scripted --disconnect
```

For a verified lab Pi with [the reviewed artifact directory](docs/NANO_LAB.md#reproduce), use `python3 -B -m tools.ha_lab --pi --seconds 30`. This keeps Nano INT8 warm across requests. Add `--model small` for the [optional three-thread worker](docs/SMALL.md). Both commands run headlessly, publish no web port and end by unloading the entry.

## Evaluate annotated synthetic scenes

Run `python3 -B -m tools.ha_lab --pi --scenes` in the [reviewed Pi lab](docs/NANO_LAB.md#reproduce). The [64-scene evaluation](docs/SCENES.md) measures object precision, recall and latency through the native HA event bus. It verifies every box delivered to HA and checks person and vehicle arrivals independently. Multi-object observations raised class recall in HA from 68.8% to 85.9% on these generated scenes. The scenes and COCO annotations can be regenerated locally without a Pi.

## Measure zone alerts

Run `python3 -B -m tools.ha_lab --pi --visits` to replay 20 annotated person and vehicle visits in disposable Core. The [visit benchmark](docs/VISITS.md) measures from the synthetic zone crossing through sampling and inference to the HA alert callback. It reports missed visits, duplicate alerts and false alerts separately.

For a separate [72-visit evaluation](docs/HELD_OUT.md), run `python3 -B -m tools.ha_lab --pi --held-out`. This fixes sampling at 2 Hz and includes short returns, longer occlusions, two pedestrians in the same zone and extended negative controls. The replay lasts just over five minutes.

Run `python3 -B -m tools.ha_lab --pi --held-out v2` for the [96-visit spatial tracking benchmark](docs/SPATIAL.md). It compares the previous time-based rule and the new tracker on the same samples. The original suite remains available as `--held-out v1`.

Run `python3 -B -m tools.ha_lab --pi --held-out v3` for the [confidence and temporal confirmation benchmark](docs/CONFIDENCE.md). It compares two confidence policies on identical Pi observations at 2 Hz using 192 new synthetic images. The earlier replays retain their original 0.50 detector cutoff.

Add `--adaptive` to the v3 command to test [3 Hz bursts after uncertain detections](docs/ADAPTIVE.md). Run v3 once without the flag and once with it to compare actual HA callbacks on the same timeline. The fixed 2 Hz policy remains the default.

Use `python3 -B -m tools.ha_lab --pi --held-out v3 --regions` to [recheck small person candidates at higher resolution](docs/REGIONS.md). This uses the same Nano INT8 worker at fixed 2 Hz. Omit `--regions` for the full-frame control.

## Measure the Pi round trip

See [the Pi lab protocol and measured results](docs/PI_LAB.md). The optional lab runs the worker in a separate network namespace over a fresh, verified SSH connection. HA stays offline. Both sides accept only the six generated JPEGs. The benchmark measures snapshot request to matching HA event, including the full image transfer.

## Project guide

- [Roadmap and acceptance criteria](ROADMAP.md) · [architecture and timing](docs/ARCHITECTURE.md)
- [Agent instructions](AGENTS.md) · [operator skill](skills/dev-ha/SKILL.md)
- [Component review](docs/COMPONENTS.md) · [Apache-2.0](LICENSE)
