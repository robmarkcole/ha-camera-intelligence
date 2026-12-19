# Spatial visit tracking and the second held-out evaluation

## How the policy works

The [scheduler](../custom_components/camera_intelligence/scheduler.py) handles people and vehicles separately. Left, center and right strips still trigger on the first qualifying observation. An additional person joining a group does not start another person visit. The full-frame policy and HA event fields are unchanged.

1. Associate each class's previous and current boxes in order of increasing squared center distance. A box participates in at most one match. Reject zero-area boxes, width or height changes beyond a factor of two, horizontal shifts over 14% of the image or vertical shifts over 10%. Outside boxes compete for matches, so a stationary bystander can match its own prior box.
2. Treat a matched midpoint reaching at least 0.6% of image width beyond the zone edge as evidence of exit. Hold the last inside position for smaller movements and unmatched inside boxes. This limits the effect of jitter. A confirmed crossing can rearm the class when no other occupant remains. If another occupant is missing, wait for that track to reappear, cross or expire.
3. Retain missing positions for up to two seconds. Without exit evidence, consecutive successful misses spanning two seconds rearm the class. An outage discards all positional evidence and restarts this timer without clearing occupancy. The cooldown between triggering snapshot requests remains two seconds per class.

At most 24 boxes per class participate in association, limiting the number of candidate pairs to 576 per class. A crowded or overflowing history discards the geometry and uses the absence rule. All valid detections still contribute to observations and class presence. Tracking state lives in memory. There are no identity embeddings, persistent identifiers or added packages. Nearest matches can swap when similar targets cross.

## Reproduce

Use the [reviewed Nano INT8 Pi 5 lab](NANO_LAB.md#reproduce) with the existing pinned development Core image. Enter the verified Pi destination at the private prompt.

```sh
python3 -I tools/check.py
python3 -B -m tools.ha_lab --pi --held-out v2
```

This replay runs for 311.52 seconds plus preparation. It fixes 2 Hz sampling, the center strip, motion acceleration off and the existing 0.50 confidence cutoff. Only generated 1280 × 720 JPEGs are accepted. The isolated Pi receives no annotations or timeline. Core, the relay and the Pi validate the new allowlist. `--held-out` without a version selects the original v1 suite.

## What changed in the test

The earlier [72 visits](HELD_OUT.md) informed development. The [v2 timeline](../dev/spatial_suite.py), labels, duration and 192 ordered frame hashes were [frozen](../tests/test_spatial_suite.py) before running inference. All 244 earlier JPEG hashes were checked against the renderer and none occur in v2. Both suites share actor designs and rendering code.

- Sixteen new street backgrounds cover four scales and four conditions. Each has six class visits. Vehicles enter first, another person joins, and both classes later return together after a gap of 0.72, 1.06, 1.46 or 1.83 seconds. Separate brief passes last 0.36 to 1.45 seconds.
- During a visit, the vehicle or in-zone person disappears for 0.84, 1.34, 1.78 or 2.06 seconds. An outside person remains visible during the in-zone person's disappearance. The renderer checks class counts and zone membership for both actors.
- The replay starts with 16 seconds of empty streets and ends with 16 seconds of activity outside the zone. In total, neither class has a visit underway for 142.29 seconds. The camera chooses each discrete pose by elapsed time.

## Paired comparison

The spatial tracker runs inside disposable HA. The evaluator also applies the previous rule from `ec4da5b` to the same in-zone classes and snapshot start times after unloading. That reference requires misses spanning one second and has the same cooldown. It was checked against the prior scheduler on 16,384 generated sequences. The comparison covers decisions only. All reported latency comes from actual spatial tracker callbacks.

The [scorer](../dev/visits.py) credits the first alert of the right class triggered by a sample during an annotated visit. Further alerts for the same visit are duplicates. Unmatched alerts are false alerts, including any in the controls. First alerts delivered after departure still count and are reported separately. A failed, expired, dropped or mismatched observation invalidates the run.

Arrival latency runs from the scheduled zone crossing to the first matching HA bus callback using one monotonic clock. It includes waiting for a sample, transfer, processing and dispatch. It excludes the cold request, closing sample, model startup and phone delivery. Missed visits have no latency sample. Percentiles use nearest rank and component summaries need not add up.

## Raspberry Pi 5 results

The run produced 619 timed observations from one warm RF-DETR Nano INT8 worker. The integration emitted 84 arrival events. No sample failed, expired or was replaced.

| Metric | Previous rule | Spatial tracker |
| --- | ---: | ---: |
| Matched visits | 75/96 | 83/96 |
| Recall | 78.1% | 86.5% |
| People | 35/48 | 36/48 |
| Vehicles | 40/48 | 47/48 |
| Subsecond visits | 12/16 | 12/16 |
| Duplicate alerts | 20 | 1 |
| False alerts | 0 | 0 |

| Visit type | Previous matches | Spatial matches | Previous duplicates | Spatial duplicates |
| --- | ---: | ---: | ---: | ---: |
| Initial entries | 29/32 | 29/32 | 14 | 1 |
| Returns | 20/32 | 28/32 | 6 | 0 |
| Brief passes | 26/32 | 26/32 | 0 | 0 |

| Spatial tracker timing in ms | Median | p95 | Maximum |
| --- | ---: | ---: | ---: |
| Crossing to HA alert | 602.50 | 871.43 | 1365.41 |
| Crossing to triggering sample | 260.54 | 498.48 | 1016.18 |
| Triggering sample to alert | 312.92 | 395.03 | 404.66 |
| Sample to observation, all frames | 311.17 | 405.34 | 781.43 |
| Model inference, all frames | 261.35 | 262.41 | 266.92 |

One visit fell between samples. Twelve other visits were sampled but had no matching in-zone detection. The first alert arrived after departure for 7 matched visits. Neither control produced an alert.

### What to investigate next

The tracker recovered eight more returns on identical observations and cut duplicate alerts from 20 to one. Twelve of the 13 remaining misses were people. Every visit with a matching in-zone detection generated an alert. The next development experiment should separate missing person detections from boxes whose midpoints fell outside the strip. Capture aggregate counts at those two stages before changing thresholds.

The measured p95 met the two-second goal for matched visits. Recall remains below 95%. This five-minute test shares a renderer across streets and uses a single sampling phase per sequence. It cannot establish household recall or false alerts per camera-day. Keep v2 as a regression suite and reserve new scenes for evaluating changes informed by these results.
