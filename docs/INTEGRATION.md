# Native integration lab

[Camera Intelligence](../custom_components/camera_intelligence) is a Home Assistant custom integration tested in **disposable development Core**. See the [prerelease guide](PILOT.md) for Marketplace installation. Standalone installs run a scripted demonstration. A paired development session enables verified model inference. Keep this manual test installation isolated. There is no remote HA option, published port, direct camera access, model download or persistent host service.

## Manual installation

1. From a trusted checkout run `python3 -I tools/check.py`, then
   `python3 -B -m tools.package_component ../camera-intelligence-dev.zip`.
   Use a new destination. The deterministic archive includes only tracked
   component files from the working tree.
2. Extract at the root of a disposable development HA configuration.
   Check that `custom_components/camera_intelligence/manifest.json` is
   directly under that root. Restart Core.
3. Under **Settings → Devices & services → Add integration**, search for
   **Camera Intelligence**. Choose **Synthetic street** or **Synthetic footpath**,
   **Scripted demo (no inference)**, an alert zone and a sampling rate.
   Leave the full zone selected to see every arrival. Motion is off in the demo.
4. The camera alternates every five seconds between an empty view and a
   vehicle or person. The connected, latency and arrival entities use the
   same scheduler as the lab. Open **Configure** to change settings.
   Saving reloads the entry. Removing the entry stops sampling and removes
   its entities. Delete only the component directory and restart to uninstall.

The ZIP includes no weights. To use the real models, enable **Pair an HTTPS worker** in setup and follow the [Docker lab](WORKER.md). The initial demo settings are ignored for pairing. The default worker accepts only generated fixtures. The injected session below remains available for benchmarking.

## Camera evaluation

Use a disposable, isolated Core instance with a generated JPEG camera. Keep
Recorder, external access and automations disabled. This is a development
preview. Household deployment and real-world accuracy remain unvalidated.

1. Follow the [worker instructions](WORKER.md#evaluation-mode) with a new
   evaluation pairing. Choose **Pair an HTTPS worker** during setup.
2. Choose the source camera, model and rate. Small defaults to one sample per
   second when available. Submitting without checking consent keeps processing
   paused. Check the box and submit to start. Consent persists across restarts.
3. Separately enable the preview if access is appropriate. Add **Camera intelligence detections** to a separate picture entity card
   with live view. Keep the source card for comparison. The server returns
   the latest annotated snapshot, up to 1280 by 720, or a waiting image on
   failure or after four seconds without a fresh result. Client refresh and
   buffering can vary. Cyan indicates vehicles and amber indicates people.
4. Open **Configure** and submit with both options unchecked to pause and clear
   the preview. Every options submission requires fresh consent to run.
   Pause before changing the source behind an existing entity ID. Revoke
   the worker grant separately when retiring the test.

Treat the second camera as a separate permission boundary. Anyone with access
to that entity may see the source pixels. Restrict access to both cameras.
The integration keeps the current preview in memory and publishes no arrival
or observation events in evaluation mode. HA can retain diagnostic history
if Recorder is enabled. Client caches and independent camera recordings
are outside the integration's control.

The latency sensor measures snapshot request through overlay generation,
excluding camera exposure delay and dashboard delivery. Compare counter
differences within one uninterrupted session. Completed samples can include
duplicate source frames. Total boxes count accepted observations across
frames, including repeat sightings. They cannot measure unique visitors,
precision or recall. Counters reset on reload.

In disposable Core, a generated camera and paired Small worker exercised
setup with consent off, enabling through options, receiving results without
arrival events and pausing again. The scripted lab remains a separate test.

## Switch paired models

Place the verified Nano INT8 and [Small 448 INT8](SMALL.md) graphs beside
the approved runtime wheels. In the dedicated lab run
`python3 -B -m tools.ha_lab --pi --model both`. The setup flow starts
with Nano and the alternating generated camera. The options flow selects
Small and the fixed generated camera. Single-model runs expose just their
selected worker. The scored replays keep one camera and one model throughout.

Only the dual-model session accepts a control header on the Core-to-relay
pipe. Sequence zero and choice 1 or 2 select Nano or Small. The relay verifies
the requested payload, closes the old worker, starts the selected one and
acknowledges readiness before the next frame. The Pi protocol is unchanged.
No URL, path, credentials or arbitrary command is accepted by the form.

## Development checks

Core 2026.12.2 loaded the archive in a fresh isolated instance with no
preconfigured cameras. Config and options flow tests covered invalid choices,
duplicate setup, camera changes, reload, removal and scripted disconnect
recovery. A separate local subprocess run on Apple silicon used both pinned
graphs, observed two worker starts and delivered 25 observations across the
model change. Small reproduced 55 matches and zero false positives on the
64 generated scenes. These tests exercised the form handlers headlessly.
Browser rendering, Pi model switching, production pairing and upgrades
remain unverified.

## Run

Use a trusted checkout, the [pinned local Docker image](../README.md#try-the-dev-ha-loop) and Python 3.11 or newer. The first command checks the repository offline. The next uses generated images and scripted observations without a Pi.

```sh
python3 -I tools/check.py
python3 -B -m tools.ha_lab --scripted --disconnect
```

For real inference, prepare the [reviewed Pi environment and external artifact directory](NANO_LAB.md#reproduce). Only the INT8 graph and three pinned wheels are needed. The session uses the same SSH host verification and Bubblewrap sandbox as the benchmark. Enter the verified Pi destination at the private prompt. Never include an address in the project or a report.

```sh
python3 -B -m tools.ha_lab --pi --seconds 30
python3 -B -m tools.ha_lab --pi --disconnect
```

Each command starts a new isolated session. The worker stays warm through sampling and same-model options reload. The second Pi command deliberately terminates its own SSH worker on request eight, verifies that connectivity goes offline and waits for a fresh verified session. Reconnection includes uploading and verifying the artifacts again. Keep these fault tests in an authorized lab only. The worker and temporary Core configuration disappear at the end.

## What the integration does

The launcher places the reviewed component in the container's temporary config and bootstraps Core. It drives HA's real config and options flows headlessly. No web interface is exposed. The native lab offers alternating and fixed synthetic cameras. Scored replay restricts selection to its registered input. The adapter verifies object identity before retrieval. Only the two approved textured 720p JPEGs pass the frame checks on the way to inference.

| Setting | Values | Default |
| --- | --- | --- |
| Alert zone | Full, left, center or right | Full |
| Baseline samples per second | 1 or 2 | 2 |
| Motion samples per second | Off, 2 or 4 | 4 |
| Samples per second after an uncertain detection | Off or 3 | Off |

An on transition of the synthetic motion sensor wakes sampling immediately when it increases the rate. An off transition restores baseline. The scheduler never lowers the configured baseline during motion. Only one inference runs at a time. Each new capture replaces an older pending frame. The two-second deadline starts before HA retrieval and includes queue time. A camera read has its own one-second timeout. Faults invalidate queued work, mark availability offline and back off from half a second to four seconds. A cancelled exchange drains its late reply without publishing it.

Enable [adaptive sampling](ADAPTIVE.md) to request three follow-up captures at 3 Hz when a candidate needs confirmation. A two-second cooldown limits repeated bursts. The higher of the motion and adaptive rates wins. The latency sensor exposes `adaptive`, `bursts` and `burst_captures` alongside `target_hz`. The latter is the target for the next request. An outage cancels the burst and retry backoff still applies.

The supervisor launches the selected worker over fresh verified SSH, with forwarding disabled. The Pi remains in an isolated network namespace and receives only the pinned artifacts and generated frames. Requests are correlated across worker restarts. This lab pairing depends on the operator's existing verified SSH trust. Product enrollment and key revocation remain separate work.

The optional `--regions` launcher flag lets the paired Pi [recheck small person candidates](REGIONS.md) using the original JPEG. This is a worker startup choice. HA receives the same normalized detection format. The standard native lab uses abstract textures for integration checks. Use the v3 replay to measure person visits.

The [annotated scene evaluation](SCENES.md) is a separate opt-in run. It uses its own pinned 720p fixtures and checks the same observation payload against annotations. It cannot be combined with scripted or disconnect modes.

## Alert zones

Select one full-height strip in the setup or options form. Membership uses the horizontal midpoint of each normalized box. Left covers x below 0.5, right starts at 0.5 and center includes x from 0.25 up to but excluding 0.75. A box overlapping the edge counts only if its midpoint is inside. This first version has no polygon editor or simultaneous zones.

The multi-object worker sends candidates scoring at least 0.25 in the native lab and [v3 replay](CONFIDENCE.md). HA accepts scores of 0.50 or higher immediately. Lower scores need a spatial match of the same class and zone membership on the preceding capture, at most 1.25 seconds earlier. This applies in full-frame mode too. The standalone scene and earlier visit benchmarks keep their original 0.50 cutoff for reproducibility.

An observation contains only accepted objects. If confirmation removes the strongest candidate, HA reports the best remaining object. If it removes them all, HA reports an empty observation with score zero. Each has an `in_zone` flag. Both bus events include the selected `zone`. The detection event and HA arrival entities use only in-zone objects for count and best score. An outside object can therefore enter and trigger an alert even if it was visible earlier.

For left, center and right zones, the first accepted in-zone detection triggers an eligible arrival. The [spatial tracker](SPATIAL.md) uses short-lived box positions to distinguish a visible exit from a disappearance. It rearms the class when the last tracked occupant crosses out. If the evidence is ambiguous, valid misses must span two seconds. An outage discards the geometry and restarts the absence timer while preserving active classes.

The minimum interval between triggering snapshot requests is two seconds per class. If a class returns during cooldown and stays visible, the next eligible in-zone observation triggers the alert. A visit entirely inside cooldown can be missed. Reloading resets the state. The default full-frame mode retains its original two-miss rule.

## Automation and diagnostics

| Surface | Meaning |
| --- | --- |
| `camera_intelligence_observation` | One bus event per valid frame, including empty results. Contains `objects`, `counts`, `label`, `score`, `synthetic` and `latency_ms`. |
| `camera_intelligence_detection` | One bus event per eligible class arrival in the selected zone. Contains that class’s `label`, best `score`, `count`, matching `objects`, `synthetic` and `latency_ms`. |
| `event.camera_intelligence_arrival` | Combined event entity. Shows the last arrival when both classes fire. |
| `event.camera_intelligence_person_arrival` | Person arrivals with count and best score. |
| `event.camera_intelligence_vehicle_arrival` | Vehicle arrivals with count and best score. |
| `binary_sensor.camera_intelligence_connected` | Online after a valid result. Off on failure. |
| `sensor.camera_intelligence_latency` | Milliseconds from snapshot request to validated result, including queue time. Unavailable on failure. |

Each object has a `label`, `score` and `box` in normalized [left, top, right, bottom] coordinates from the top left. The observation retains the highest scoring target in the original top-level fields for compatibility. Use `counts.person` and `counts.vehicle` or the full object list for simultaneous targets. An empty frame has label `none`, zero counts and an empty list. A malformed object invalidates the whole observation.

In the default full-frame mode, two people and a car on the first frame produce one observation, one person arrival with count two and one vehicle arrival with count one. Arrival events fire in person then vehicle order. In this mode each class rearms after two valid frames missing that class, with no cooldown. A change in count or highest score alone produces no new arrival. Timeouts and disconnects do not advance the miss counters. A visit is class presence in a zone. The integration does not track individual identities.

The entry diagnostics and latency attributes contain counters, current target rate, queue delay, last inference time and total latency. They exclude pixels, addresses, IDs and credentials. A reload starts new counters.

The scenario checks camera setup, baseline sampling, motion overload, return to baseline, options reload to one sample per second with motion disabled, then unload and absence of further events. `--seconds` adds steady sampling after the motion burst. The scripted path also checks duplicate suppression and both event classes. Scripted timings say nothing about model speed.

## Verification

Before the multi-object change, a 30-second steady interval at two samples per second produced 59 observations, zero waiting-frame replacements and a median snapshot-to-result latency of 316.72 ms (p95 398.02 ms). The run used a single warm Nano INT8 worker. Four waiting frames were replaced during the surrounding scenario, including the four-per-second burst. No timeout or error occurred. These timings stop immediately before event publication. The [standalone benchmark](NANO_LAB.md) measures through the HA listener.

The updated integration recovered from a forced Pi worker disconnect with two worker starts and 27 valid observations. Before options reload, diagnostics showed three failed exchanges (including one timeout) during the fault and reconnect, two discarded frames and eight replacements. No positive detections occurred on the abstract Pi inputs. The updated scripted regression verified two people and a vehicle together, independent rearming, per-class event entities and disconnect recovery. See [the paired scene results](SCENES.md) for current snapshot-to-bus latency. Real-world accuracy is unmeasured.
