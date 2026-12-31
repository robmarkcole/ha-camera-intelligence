# Roadmap

Aim for useful local notifications on hardware people already own. One camera, one worker and one accurate alert come first. Status changes require repeatable evidence in the same change.

| Stage | Status | Exit criteria |
| --- | --- | --- |
| 0. Safe foundation | Complete | Offline checks pass. An isolated dev Core retrieves a synthetic JPEG and receives the scripted event. |
| 1. HA to worker round trip | [Native dev HA and recovery tested](docs/INTEGRATION.md) | An integration in dev Core selects a synthetic camera through a config flow. A separately isolated scripted worker returns a correlated observation. Record cold and warm latency, dropped work, timeout and recovery. |
| 2. Local inference | [Pi 720p measured](docs/NANO_LAB.md), [local evaluation reviewed](docs/NANO_LICENSES.md) | Approve the full artifact chain. Benchmark RF-DETR Nano on a dedicated Raspberry Pi 5 (4 GB, CPU) and existing x86-64 Linux hardware. Verify a reproducible offline build. |
| 3. Useful alerts | [Temporal confirmation](docs/CONFIDENCE.md#pi-5-results), [adaptive sampling](docs/ADAPTIVE.md#pi-5-results) and [selective region inference](docs/REGIONS.md#pi-5-results) evaluated on 96 synthetic visits. Long-duration false alert and outage coverage pending | Show people and vehicles in selected zones as HA events and availability-aware entities. Replays prove one alert per visit, cooldown and outage recovery. HA automations own notifications. |
| 4. Installation | [Marketplace pilot prepared and checked in isolated Core](docs/PILOT.md). Publication, online install and update pending. [Docker pairing and restart tested in development](docs/WORKER.md). [Lifecycle commands tested in local Docker](docs/WORKER.md#lifecycle). Product pairing, upgrade and rollback pending | Validate an HA-native integration onboarding path, pairing, diagnostics, upgrade, removal and rollback entirely on dev HA. Publish only after separate release review. |
| 5. Corrections and training | Research | Evaluate an opt-in correction loop and reversible per-camera model updates against held-out visits. |
| 6. Assisted configuration | Research | Demonstrate a redacted read-only interface through HA. Require preview, explicit approval and rollback for later mutations. |

## First design decisions

- Start with a native Home Assistant integration and UI setup. Determine the supported distribution channel before making store claims. An optional same-host HA app can package a worker later if measured spare capacity allows it. HA hardware never has to run inference.
- Use a separate paired worker. Start with a Python prototype and a native inference runtime, subject to component review. Profile decode, resizing, inference and queueing before deciding whether any service needs Rust.
- A [dev camera preview](docs/INTEGRATION.md#camera-evaluation) supports explicit opt-in with aggregate diagnostics. Evaluate source freshness, entity permissions and failure recovery before considering deployment.
- Keep RF-DETR Nano as the default. Compare [Small 448 INT8](docs/SMALL.md) on generated inputs in dev HA. The first benchmark compares dynamic INT8 and FP32 with runtime dimensions fixed. Compare a separately reviewed static-shape ONNX INT8 candidate with a reference on the same synthetic scenes. Record accuracy loss, thermal behavior, CPU and peak memory. Keep one warm model. No implicit fallbacks to unreviewed artifacts.
- Use motion or an HA trigger to prioritize work, plus bounded sampling to catch missed motion. Start with one camera. Add fair scheduling across cameras only after one stream is reliable.
- No MQTT broker, NVR, continuous video, plate recognition, direct camera credentials, hosted inference, general chat model calls or required third-party accounts.

## How to decide whether it works

Provisional product targets are p95 under two seconds from arrival to HA event, at least 95% visit recall and fewer than one false alert per camera-day. Report denominators, missed visits and test duration. The [timing protocol](docs/ARCHITECTURE.md) separates retrieval latency from arrival latency. A scripted result cannot validate detection quality. Synthetic evidence alone cannot establish real-world accuracy.

## Personalization without a cloud dependency

First try thresholds, zones, schedule and cooldown changes using replay. Compare those with targeted fine-tuning using hard negatives, missed visits and confirmed positives. Keep a generic validation set to detect regressions. Split by visit and date before augmentation to avoid leakage between adjacent frames. Promote only if the held-out improvement justifies latency, memory and false-alert costs. Retain a known-good model for one-step rollback.

Explore an optional, separately pinned environment for training, export and model evaluation. Keep its packages out of HA, the Pi worker and the offline checks. Review the training stack independently, including [Supervision if required](docs/COMPONENTS.md#supervision-and-trackers). Before testing a candidate ONNX export on the worker, verify its provenance, rights, hash and compatibility with the existing runtime. Lab approvals cover only the listed [Nano and runtime artifacts](docs/NANO_LICENSES.md) and [Small export](docs/SMALL.md).

The default remains memory-only processing. Any future collection requires a separate consent, retention and deletion design. Consider local training and an optional interactive Colab notebook with manual transfer of a minimal, reviewed synthetic archive. Optional Drive transfer would be user-initiated and limited to that archive. No background sync, project-held credentials or automatic uploads. No datasets, outputs or trained weights in Git. Development and demonstrations always use generated data.

## Agent interface

Start with typed local operations for capabilities, health and synthetic replay. Evaluate exposing only redacted operations through Home Assistant's MCP support. Later changes must use the same validated operations as the UI, show their effect on replay and require an informed user decision. Never expose raw images, tokens, arbitrary network targets or shell access.
