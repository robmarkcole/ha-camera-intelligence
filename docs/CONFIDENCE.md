# Confidence and temporal confirmation

## Decision rule

The Pi runs the same [reviewed Nano INT8 export](NANO_LICENSES.md). It keeps up to 300 candidates in the existing fixed-size reply. No extra inference pass, package, image transfer or persistent storage is required.

| Score | Action |
| --- | --- |
| At least 0.50 | Accept immediately. Existing visit, zone and cooldown rules still apply. |
| 0.25 to below 0.50 | Accept only with a matching box in the previous capture. |
| Below 0.25 | Discard on the Pi. |

The lower cutoff is an experimental choice. A score of 0.25 corresponds to a target logit of about −1.10. The [worker](../dev/nano.py) now considers negative logits down to that floor. Older replays retain the original cutoff.

The [scheduler](../custom_components/camera_intelligence/scheduler.py) associates each class independently with the [existing spatial matcher](SPATIAL.md#how-the-policy-works). Each box participates in at most one match. Strong boxes compete for matches too. A weaker box needs a predecessor on the same side of the zone boundary, so an outside sighting cannot confirm an entry. The previous box can itself be weak. This lets two consistent weak samples qualify without waiting for a strong one.

Consecutive snapshot requests must be more than zero and at most 1.25 seconds apart. This accommodates the 1 Hz setting with scheduling jitter. At 2 Hz a weak first sighting usually needs another half second. A missing class, skipped capture, invalid sample or outage breaks the chain. If a class has more than 24 boxes, HA discards its confirmation history and accepts only strong boxes for that class on that frame. Unconfirmed boxes never reach HA observations, arrival events or the visit tracker. The matcher assigns no persistent identity.

## Reproduce

Use the [isolated Pi lab](NANO_LAB.md#reproduce) and the pinned development HA image. Run from a trusted checkout.

```sh
python3 -I tools/check.py
python3 tools/dev_ha.py
python3 -B -m tools.ha_lab --pi --held-out v3
```

The [frozen manifest](../tests/test_spatial_suite.py) covers the [96-visit timeline](SPATIAL.md#what-changed-in-the-test) and 192 new generated 720p JPEGs. Street seeds, positions and mirror choices change. Timing, actor designs, scale and lighting conditions are shared with v2. The 311.52-second replay uses the center strip at 2 Hz with motion acceleration off. Only generated images matching the new allowlist pass all three checks in Core, the relay and the Pi. The Pi receives no labels or schedule.

After unloading, the evaluator applies the spatial policy at a 0.50 cutoff to the same raw predictions and snapshot times. This gives paired alert counts. Only the new policy fires actual HA events. The [scorer](../dev/visits.py) matches the triggering capture to the visit of the same class. A second alert for that visit is a duplicate. An alert outside all matching visits is false. Arrival latency starts at the scheduled crossing and ends at the first matching HA bus callback, including sampling, confirmation, Pi processing and transport. It excludes startup and phone delivery. Misses have no latency sample. Percentiles use nearest rank.

## Pi 5 results

One warm RF-DETR Nano INT8 worker returned 620 timed observations. No request failed, expired or was replaced. HA emitted 87 alerts, two of which had a best in-zone score below 0.50. Both policies were silent during the empty and outside-only controls.

| Metric | Spatial policy at 0.50 | With confirmation |
| --- | ---: | ---: |
| Matched visits | 85/96 | 87/96 |
| Recall | 88.5% | 90.6% |
| People | 37/48 | 39/48 |
| Vehicles | 48/48 | 48/48 |
| Initial entries | 29/32 | 30/32 |
| Returns | 29/32 | 30/32 |
| Brief passes | 27/32 | 27/32 |
| Subsecond visits | 12/16 | 12/16 |
| Duplicate alerts | 1 | 0 |
| False alerts | 0 | 0 |

Both net gains and the reduction in duplicates occurred in shade. The spatial baseline here uses the new images and the current sample times. The [earlier v2 result](SPATIAL.md#raspberry-pi-5-results) used different images.

| Measured latency in ms | Median | p95 | Maximum |
| --- | ---: | ---: | ---: |
| Zone arrival to HA alert | 615.37 | 986.12 | 4535.52 |
| Arrival to triggering sample | 268.22 | 690.10 | 4226.87 |
| Triggering sample to HA alert | 311.11 | 380.52 | 404.08 |
| Sample to observation, all timed frames | 309.51 | 394.05 | 498.38 |
| Pi inference, all timed frames | 262.07 | 263.22 | 268.87 |

The first three rows cover 87 matched visits. Seven first alerts arrived after departure. Stage quantiles do not add. The worst delay occurred mostly before the triggering sample. A maximum of 404.08 ms elapsed from any triggering sample to its callback. This comparison provides no separate baseline callback latency.

### Why visits were missed

All nine misses were people. The evaluator classifies each visit by the strongest evidence available at the 0.25 floor, before temporal confirmation.

| Evidence | Visits |
| --- | ---: |
| No sample during the visit | 2 |
| Sampled without a same-class candidate | 2 |
| Same class only outside the zone | 1 |
| In-zone candidates only below 0.50 | 5 |
| At least one in-zone score of 0.50 or higher | 86 |

Of 91 visits with raw in-zone evidence, 88 had an accepted observation and 87 triggered alerts. Three weak-only visits therefore lacked confirmation. One visit with accepted evidence did not trigger a new alert. Outside-only evidence can include a bystander. These counts cannot identify individual actors or distinguish a localized bystander from a misplaced box.

The p95 met the two-second target. The 95% recall target requires 92 matches, more than the 91 visits with raw in-zone evidence in this run. Changing confirmation alone cannot reach it on these observations. Investigate short person visits, missed sampling opportunities and time to first usable box before relaxing the rule. Repeated poses can reproduce the same mistake on consecutive frames. A five-minute synthetic replay cannot establish a daily false-alert rate or household performance.
