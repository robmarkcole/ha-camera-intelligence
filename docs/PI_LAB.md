# Dev HA to Raspberry Pi 5 scripted latency

For actual inference with the same 720p inputs, see [the Nano benchmark](NANO_LAB.md).

**A warm 720p request took 32.7 ms at the median and 44.3 ms at p95** in the repeat run. This covers a generated JPEG retrieved through HA, transfer to a separate Pi, a scripted classification, the reply and delivery to the matching HA event listener. No real camera, network camera fetch, JPEG decode, ML inference, arrival detection or notification is included.

## Reproduce

Use a trusted full checkout, a local Docker daemon with the [pinned dev image](../README.md#try-the-dev-ha-loop) and a dedicated authorized Pi 5 lab target. The Pi needs a verified SSH host key, noninteractive authentication, Python 3.11+ and Bubblewrap with unprivileged namespaces. No remote install, writable host directory or published port is required.

```sh
python3 -I tools/check.py
python3 tools/dev_ha.py
python3 -B -m tools.pi_bench
```

Enter only the verified Pi SSH destination at the hidden prompt. The launcher accepts no arguments and ignores personal SSH configuration. Do not put addresses or credentials in source, shell history, issues or reports. It does not accept an HA target, file, arbitrary command or camera URL. Never disable host verification or sandboxing to work around a failure.

The host launches a fresh SSH session with forwarding disabled and checks for a Pi 5 before starting the worker. The worker runs inside a disposable Bubblewrap namespace without external networking, with a read-only system tree and no home directory. Docker runs dev Core with networking and container logging disabled. Two pipes link Docker standard streams to SSH. Neither process gets the other machine's credentials. Closing the session ends the worker.

## Method

- The pinned HA environment creates two different deterministic textured JPEGs per resolution at quality 80. Both endpoints compare the actual bytes against the six reviewed synthetic SHA-256 digests. A different encoder may fail this check. Investigate reproducibility before changing any digest.
- Generation and encoding happen before measurement. The replay camera returns an in-memory JPEG via `camera.async_get_image`. The full image crosses SSH on every request. The Pi looks up the received fixture and returns a scripted person or vehicle label, sequence, fixture index, durations and peak resident memory. HA checks correlation before firing its test event.
- The same HA monotonic clock starts immediately before retrieval and stops inside the matching event callback. The worker uses its own elapsed and CPU durations. Residual time includes the sender check, scheduling, pipes, Docker, SSH, network transit, buffering and reply validation. It cannot isolate network latency.
- One request at a time, target five per second. Run sizes in ascending order, alternating two images. Separate the first request of each size, then collect 100 warm samples per size. p95 uses nearest rank. Only the first size has a fresh session. Worker readiness is timed separately and excludes HA startup.
- The run aborts on a malformed packet, stale sequence, unexpected fixture, disconnect or three-second sample timeout. No partial aggregate is reported. Restart with a new session for recovery. This harness does not exercise continuous-stream queueing or automatic reconnect.

## Measured results

Two fresh sessions each completed 303 requests with zero failures, timeouts, dropped requests or warm samples exceeding the 200 ms target interval. These were single-camera runs on one lab setup. The initial run used the returned fixture index as the label code. The repeat used an explicit label byte with consistency checks and disabled Docker logging. Values below are milliseconds, rounded independently.

| JPEG dimensions | Approximate bytes | Initial warm p50 / p95 | Repeat warm p50 / p95 | Repeat warm max |
| --- | ---: | ---: | ---: | ---: |
| 320 × 240 | 20,000 | 16.4 / 22.8 | 14.3 / 22.9 | 47.6 |
| 1280 × 720 | 230,000 | 36.7 / 46.5 | 32.7 / 44.3 | 52.4 |
| 1920 × 1080 | 517,000 | 61.2 / 72.0 | 60.0 / 74.3 | 84.1 |

SSH plus worker readiness took 251.2 and 472.7 ms. After Core started, the first 320 × 240 request took 162.0 and 200.4 ms. The repeat's first requests after switching to 720p and 1080p took 29.4 and 54.4 ms. These transitions reused the same worker.

| Repeat median in ms | HA retrieval | Pi service | Pi CPU within service | Residual | HA dispatch |
| --- | ---: | ---: | ---: | ---: | ---: |
| 320 × 240 | 0.040 | 0.032 | 0.030 | 14.149 | 0.072 |
| 1280 × 720 | 0.017 | 0.253 | 0.251 | 32.301 | 0.035 |
| 1920 × 1080 | 0.085 | 0.553 | 0.551 | 58.970 | 0.121 |

Peak Pi worker RSS reached 14,672 KiB in the repeat. The Pi reported no throttling flags at the sampled boundaries. Stage medians need not sum to the median total. CPU time overlaps service time. SSH and system CPU are excluded from the service measure.

Separately, a stalled response, incorrect sequence and disconnected pipe were injected into disposable Core. All three runs aborted without a success report. The offline suite also checks framing, replay, bounds, fixture rejection, fresh-session recovery and isolation options.

## Interpretation

Keep the worker warm and use 720p as a starting point for the next controlled comparison. The subsequent Nano benchmark measures actual decode and inference separately. Compare accuracy against 1080p on identical synthetic scenes before selecting a default. Camera freshness, motion-trigger delay and model cost remain unknown. No production deployment or latency guarantee follows from this lab.
