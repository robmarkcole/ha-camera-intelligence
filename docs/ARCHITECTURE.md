# System boundary and measurement

## Today

`tools/dev_ha.py` streams one script to a digest-pinned container over stdin. Core starts with an empty temporary configuration and only synthetic camera input. The frame exists in memory. A scripted executor job checks a white marker and emits a fixed observation through the dev bus. The test event is internal and disposable. It is not a public automation contract.

The [optional Pi lab](PI_LAB.md) reuses the same disposable Core startup but swaps in an in-memory replay camera and a separate scripted worker. The harness connects two isolated processes over standard streams. Its fixed binary messages and SSH lifecycle are private to the benchmark. They do not define a product pairing protocol.

The [Nano experiment](NANO_LAB.md) adds a real CPU inference path for the same 720p fixtures. It emits one test observation per request, including an explicit empty result. Empty results, worker failures and visit transitions are distinct.

The [native HA integration](INTEGRATION.md) owns sampling and detection events. Its config entry receives an ephemeral session bound to the synthetic camera and the lab worker. The host supervises a warm SSH peer for the run, verifies frame hashes, checks replies and resets the worker sequence after reconnect. The HA request sequence continues across worker restarts. The integration has no network or SSH credentials.

## Scope and remaining work

1. **Integration** under `custom_components/camera_intelligence`. Use a UI config flow to select an HA camera and an optional motion trigger. HA obtains the image using its camera API and keeps all HA and camera credentials. Do no blocking work on the HA event loop.
2. **Transport** with authenticated pairing and encryption, explicit peer verification and revocation. Start with a scripted worker in an isolated test network with no route to the household LAN or internet. The current no-network smoke test stays independent. Any Pi lab must be isolated and use dev HA with generated frames only.
3. **Worker** accepts an ephemeral request ID, deadline and bounded JPEG. Validate payload size and decoded dimensions before costly work. Return the ID, bounded detections with allowlisted labels, scores and normalized boxes, and stage durations. Reject malformed fields, non-finite values, stale responses and mismatched IDs. No source URL, filesystem path, camera credentials or durable frame storage.
4. **Policy** in HA turns observations into visits. Selected strips use [short-lived box associations](SPATIAL.md) with immediate entry, exit evidence and a timed fallback. Full-frame alerts retain the two-miss rule. A configurable confirmation window is future work. Deduplicate before notification and apply cooldown per visit. Expose separate availability. A failed inference or timeout must never imply absence.
5. **Lifecycle**. Bound work to one request in flight and one replaceable latest frame per camera. Drop superseded work, expire late replies, cap retries with backoff and cancel tasks, listeners and timers on unload. Test reconnect, worker restart and duplicate deliveries.

Keep testing scripted arrivals separately from model performance. The native lab validates up to 300 detections per frame. The [HA adapter](INTEGRATION.md#automation-and-diagnostics) publishes all boxes and handles person and vehicle arrivals independently. The standalone timing experiment retains its compact reply. Keep decision logic independently testable with a fake clock.

## Timing protocol

Use a monotonic HA clock for both endpoints. Correlate one ephemeral request with its result. Measure worker durations on its own monotonic clock. Never subtract timestamps across machines.

| Quantity | Start | Stop |
| --- | --- | --- |
| Retrieval to event, primary benchmark | Immediately before requesting the HA snapshot | Matching HA bus listener receives the event |
| Retrieval | Same start | JPEG available in HA |
| Worker service | Worker accepts request | Response ready after decode, preprocess, inference and postprocess |
| Arrival to event | Scripted scene transition in dev HA | [First matching zone alert on the HA bus](SPATIAL.md) |

Report frame age if known. Do not assume a camera returns a fresh frame. Separate retrieval, queue wait, worker stages and HA event handling. Label any unattributed residual as such. Include cold start separately, then warm p50, p95, sample count, input size, cadence, drop rate, errors, timeouts, CPU, peak memory and throttling. Report misses even when no latency sample exists. Compare the same generated sequence and settings on each platform. Store only reviewed aggregate results, never raw traces or device identifiers.

For visit recall, divide distinct expected visits with a matching alert by all expected visits. Count spurious and repeated alerts separately over known simulated camera-days. Test motion misses, lighting changes, occlusion, overlapping targets, inactivity and outages. Keep simulated time distinct from wall time.
