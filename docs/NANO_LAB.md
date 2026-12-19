# Real Nano inference in disposable development HA

## Reproduce

Run the [scripted control](PI_LAB.md) first. The inference modes add a real model in the same isolated worker, using only the two 720p JPEGs. No inference output is fabricated to force a positive detection.

1. Use a Pi 5 running the [reviewed ARM64 OS packages](NANO_LICENSES.md), CPython 3.13, SSH and Bubblewrap. Use the same pinned HA container as the scripted control.
2. Obtain the three exact PyPI wheels named in [the manifest](../dev/nano.py) and either or both ONNX files from [the reviewed revisions](NANO_LICENSES.md). Place the five files, or four for one mode, directly in a private directory outside every checkout. Set `NANO_ARTIFACTS` to its absolute path in the local environment only. Do not unpack, rename, commit or publish the files. No training libraries, model hub login or installer are used.
3. Run each mode from the root of a trusted clone. Enter the verified Pi SSH destination only at the hidden prompt.

```sh
python3 -I tools/check.py
python3 -B -m tools.pi_bench --nano int8
python3 -B -m tools.pi_bench --nano fp32
```

Both endpoints check the model and wheel hashes. A fresh SSH channel carries the verified artifacts before sampling. The worker expands wheels in private temporary memory, pins the CPU execution provider, disables telemetry before importing the runtime and has no external network. It needs read-only access to the CPU topology for instruction selection. No file is installed on the Pi. Host artifacts remain under operator control.

## Measurement

The HA monotonic clock starts immediately before snapshot retrieval and stops inside the matching event callback. The same two pre-encoded 1280 × 720 JPEGs (229,886 and 230,347 bytes) alternate. HA checks and frames each image, then transmits the entire JPEG. Pi durations come from a separate monotonic clock. The residual includes both directions, SSH, pipes, Docker, scheduling and reply validation. One-way network latency is unknown.

Pillow decodes RGB and resizes to 384 × 384 with bilinear interpolation. The export's own preprocessor specifies rescaling by 1/255 without extra mean subtraction. Input is contiguous float32 NCHW. Both graphs use a single warm ONNX Runtime session with four intra-op threads, one inter-op thread and fixed runtime input dimensions. The INT8 graph contains dynamic quantization operators. It is not a static calibration experiment.

The worker runs both prediction heads, checks shapes and finite values, and applies sigmoid to the strongest person or road-vehicle logit. A target score below 0.5 produces an explicit empty observation. HA validates the correlated result and emits a test event even for empty observations. This measurement excludes scene generation, camera hardware, real camera fetch or staleness, trigger delay, visit confirmation and phone delivery.

## Results

Two sessions per mode, each with a separate first request and 100 warm requests. Four hundred warm samples and four first requests completed without errors or timeouts. All warm samples exceeded the 200 ms budget. Single-flight scheduling slowed down instead of queuing work. No throttling flags were observed at the sampled boundaries. This short run cannot establish long-term thermal stability.

Detailed timings from the final pair, in milliseconds. p95 is nearest rank. The worker subtotal includes its stage rows. Quantiles are calculated per stage and do not add.

| Stage | INT8 median | INT8 p95 | FP32 median | FP32 p95 |
| --- | ---: | ---: | ---: | ---: |
| HA snapshot retrieval | 0.049 | 0.155 | 0.043 | 0.099 |
| HA frame validation and framing | 0.443 | 0.717 | 0.457 | 1.442 |
| Round-trip transport and scheduling residual | 31.268 | 89.254 | 33.296 | 112.065 |
| Pi frame validation | 0.177 | 0.183 | 0.177 | 0.179 |
| JPEG decode to RGB | 7.472 | 7.618 | 7.446 | 7.607 |
| Resize and tensor preparation | 7.193 | 7.291 | 7.171 | 7.239 |
| ONNX inference | 261.403 | 262.500 | 421.088 | 422.327 |
| Output validation and classification | 0.181 | 0.191 | 0.204 | 0.216 |
| Pi worker subtotal | 276.534 | 277.583 | 436.193 | 437.449 |
| HA event dispatch | 0.099 | 0.265 | 0.100 | 0.508 |
| **Snapshot request to matching event** | 308.348 | 367.053 | 470.509 | 548.455 |

| Additional measure | INT8 | FP32 |
| --- | ---: | ---: |
| First run warm median / p95 (ms) | 317.2 / 399.3 | 491.8 / 568.0 |
| Repeat warm maximum (ms) | 412.4 | 574.4 |
| Repeat sustained observations/s | 3.16 | 2.10 |
| Repeat median worker CPU time, summed across threads (ms) | 1053.9 | 1692.5 |
| Repeat peak worker RSS including startup (MiB) | 221.1 | 404.5 |
| Repeat SSH, artifact upload and worker readiness (s) | 7.01 | 9.69 |
| Repeat ONNX session creation within readiness (ms) | 468.4 | 512.1 |
| Repeat first request after readiness and HA startup (ms) | 380.4 | 679.0 |

Worker CPU time overlaps elapsed time. Peak RSS includes loading the model. Repeat startup includes a fresh transfer of every artifact, which a persistent worker could avoid. The first runs preceded a small change to score calculation for extreme logits and a bounded artifact uploader. Both used the same graph hashes, frames and provider settings.

## Decision

INT8 reduced repeat median end-to-end latency by about 34% and inference time by about 38%. Its median inference alone exceeds a five-frame-per-second budget. The p95 residual is much larger than the median while model time stays comparatively stable. Investigate transport and scheduling separately before attributing that variation to the Pi.

All 400 warm observations were empty on two abstract textures. There is no evidence here for detection recall, false-alarm rates or INT8 accuracy on people or vehicles. Keep FP32 as the reference. Next, implement a bounded HA scheduler with a two-sample-per-second starting cadence, one active request and one replaceable latest frame. Exercise overload, timeout, stale-reply rejection and recovery. Measure frame age and drop counts before adding cameras.
