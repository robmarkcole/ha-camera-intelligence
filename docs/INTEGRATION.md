# Native integration lab

[Camera Intelligence](../custom_components/camera_intelligence) is a Home Assistant custom integration for **disposable development Core only**. The setup form aborts outside an injected lab session. Do not copy it into a household installation. There is no remote HA option, published port, direct camera access, model download or persistent host service.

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

Each command starts a new isolated session. The worker stays warm through sampling and options reload. The second Pi command deliberately terminates its own SSH worker on request eight, verifies that connectivity goes offline and waits for a fresh verified session. Reconnection includes uploading and verifying the artifacts again. Keep these fault tests in an authorized lab only. The worker and temporary Core configuration disappear at the end.

## What the integration does

The launcher places the reviewed component in the container's temporary config and bootstraps Core. It drives HA's real config and options flows headlessly. No web interface is exposed. The setup form selects the one registered synthetic camera. The adapter verifies object identity before retrieval. Only the two approved textured 720p JPEGs pass the frame checks on the way to inference.

| Setting | Values | Default |
| --- | --- | --- |
| Baseline samples per second | 1 or 2 | 2 |
| Motion samples per second | Off, 2 or 4 | 4 |

An on transition of the synthetic motion sensor wakes sampling immediately when it increases the rate. An off transition restores baseline. The scheduler never lowers the configured baseline during motion. Only one inference runs at a time. Each new capture replaces an older pending frame. The two-second deadline starts before HA retrieval and includes queue time. A camera read has its own one-second timeout. Faults invalidate queued work, mark availability offline and back off from half a second to four seconds. A cancelled exchange drains its late reply without publishing it.

The supervisor launches the selected worker over fresh verified SSH, with forwarding disabled. The Pi remains in an isolated network namespace and receives only the pinned artifacts and generated frames. Requests are correlated across worker restarts. This lab pairing depends on the operator's existing verified SSH trust. Product enrollment and key revocation remain separate work.

The [annotated scene evaluation](SCENES.md) is a separate opt-in run. It uses its own pinned 720p fixtures and checks the same observation payload against annotations. It cannot be combined with scripted or disconnect modes.

## Automation and diagnostics

| Surface | Meaning |
| --- | --- |
| `camera_intelligence_observation` | One bus event per valid frame, including empty results. Contains `objects`, `counts`, `label`, `score`, `synthetic` and `latency_ms`. |
| `camera_intelligence_detection` | One bus event per newly present class. Contains that class’s `label`, best `score`, `count`, matching `objects`, `synthetic` and `latency_ms`. |
| `event.camera_intelligence_arrival` | Combined event entity. Shows the last arrival when both classes fire. |
| `event.camera_intelligence_person_arrival` | Person arrivals with count and best score. |
| `event.camera_intelligence_vehicle_arrival` | Vehicle arrivals with count and best score. |
| `binary_sensor.camera_intelligence_connected` | Online after a valid result. Off on failure. |
| `sensor.camera_intelligence_latency` | Milliseconds from snapshot request to validated result, including queue time. Unavailable on failure. |

Each object has a `label`, `score` and `box` in normalized [left, top, right, bottom] coordinates from the top left. The observation retains the highest scoring target in the original top-level fields for compatibility. Use `counts.person` and `counts.vehicle` or the full object list for simultaneous targets. An empty frame has label `none`, zero counts and an empty list. A malformed object invalidates the whole observation.

Two people and a car on the first frame produce one observation, one person arrival with count two and one vehicle arrival with count one. Arrival events fire in person then vehicle order. Each class rearms after two valid frames missing that class, even if the other remains present. A change in count or highest score alone produces no new arrival. Timeouts and disconnects do not advance the miss counters. This policy does not track individual identities or confirm visits.

The entry diagnostics and latency attributes contain counters, current target rate, queue delay, last inference time and total latency. They exclude pixels, addresses, IDs and credentials. A reload starts new counters.

The scenario checks camera setup, baseline sampling, motion overload, return to baseline, options reload to one sample per second with motion disabled, then unload and absence of further events. `--seconds` adds steady sampling after the motion burst. The scripted path also checks duplicate suppression and both event classes. Scripted timings say nothing about model speed.

## Verification

Before the multi-object change, a 30-second steady interval at two samples per second produced 59 observations, zero waiting-frame replacements and a median snapshot-to-result latency of 316.72 ms (p95 398.02 ms). The run used a single warm Nano INT8 worker. Four waiting frames were replaced during the surrounding scenario, including the four-per-second burst. No timeout or error occurred. These timings stop immediately before event publication. The [standalone benchmark](NANO_LAB.md) measures through the HA listener.

The updated integration recovered from a forced Pi worker disconnect with two worker starts and 27 valid observations. Before options reload, diagnostics showed three failed exchanges (including one timeout) during the fault and reconnect, two discarded frames and eight replacements. No positive detections occurred on the abstract Pi inputs. The updated scripted regression verified two people and a vehicle together, independent rearming, per-class event entities and disconnect recovery. See [the paired scene results](SCENES.md) for current snapshot-to-bus latency. Real-world accuracy is unmeasured.
