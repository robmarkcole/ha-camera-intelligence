# Held-out synthetic visit evaluation

Run the following from the repository root in the [reviewed Pi lab](NANO_LAB.md#reproduce). Supply the verified Pi destination at the private prompt. The command uses disposable development Core with no network access and the existing isolated RF-DETR Nano INT8 worker. Allow more than five minutes for setup and real-time replay.

```sh
python3 -I tools/check.py
python3 -B -m tools.ha_lab --pi --held-out
```

This page records the pre-tracking results from commit `ec4da5b`. Running this command now uses the current policy on the same v1 fixtures. See the [second held-out evaluation](SPATIAL.md) for the spatial tracker and a comparison on identical observations.

## What was held out

The original [20-visit replay](VISITS.md) informed the absence rule. This suite uses new background seeds, poses and transition times. It shares the procedural renderer and actor designs with the earlier tests. The 132 generated JPEGs have no digest overlap with either earlier fixture set. The [manifest test](../tests/test_held_out.py) pins the ordered frame hashes, transitions, intervals and duration together. The manifest was fixed before the first inference run.

The detector, 0.50 confidence cutoff, center strip, two-second class cooldown and one-second absence rule were unchanged from the prior integration. The launcher fixes baseline sampling at 2 Hz and disables motion acceleration. The camera, relay and Pi check the separate frame allowlist. The worker gets no timeline or annotations. Only aggregate results leave the test.

## Sequence design

- The [schedule](../dev/held_out.py) starts with 30 seconds of empty streets. Twelve 20.37-second sequences follow. The last 30 seconds show both classes outside the zone, close to its edges. Each control cycles through the twelve backgrounds.
- Daylight, reduced contrast, dusk and foreground obstruction each appear at medium, small and distant scales. Alternate streets are mirrored. Each sequence uses step changes between poses. The camera selects the current pose by elapsed time.
- Each street has three person visits and three vehicle visits. The first pair enters at different times. The second pair returns together. Two separate passes follow, with durations of 320, 720 or 1280 ms. The report's subsecond group contains 16 of these 24 passes.
- Each class disappears within an annotated visit for 0.63, 1.24 or 1.86 seconds. Those gaps represent full occlusions. A person leaving for 0.90 or 2.14 seconds before re-entry counts as a separate visit. A second person joining an occupied zone does not create a separate class visit. These cases test the limits of a presence rule without identity tracking.
- The center zone uses horizontal box midpoints from 25% inclusive to 75% exclusive. The generator verifies visible actor counts and box membership independently of inference. In total, neither class is annotated in the zone for 176.944 seconds of the 304.44-second timeline.

## Measurement

The [original visit scorer](../dev/visits.py) assigns each alert by class and triggering camera read time within the annotated interval. The first match counts once, subsequent matches are duplicates and unmatched alerts are false alerts. The two control counts are subsets of false alerts. A false alert can also occur when a different class is present. A callback after departure still counts if its triggering sample was inside the interval.

Latency runs from the scheduled crossing to the first matching HA detection callback on one monotonic clock. It includes the wait for sampling, image handling, transport, inference and dispatch. Model loading, a cold empty request, a closing sample and notification delivery are excluded. Only matched visits contribute to the latency distribution. Percentiles use nearest rank. Stage medians and percentiles need not add up. A failed, expired, replaced or mismatched sample invalidates the run.

## Pi 5 results at 2 Hz

One run produced 605 timed observations and 75 alerts. The 64 first matches give **88.9% recall**. There were **11 duplicate alerts** and **zero false alerts**, including zero during both dedicated controls. Six first alerts reached HA after the subject left. No samples were replaced, expired or failed. A single worker served the run.

| Group | Matched visits | Duplicate alerts |
| --- | ---: | ---: |
| Initial entries | 23/24 | 5 |
| Returns | 18/24 | 6 |
| Brief passes | 23/24 | 0 |
| **Total** | **64/72** | **11** |

| Condition | Matched visits | Duplicate alerts |
| --- | ---: | ---: |
| Daylight | 16/18 | 2 |
| Reduced contrast | 14/18 | 3 |
| Dusk | 17/18 | 0 |
| Foreground obstruction | 17/18 | 6 |

Person recall was 28/36 (77.8%) and vehicle recall was 36/36 (100%). All 72 intervals contained a camera sample. In 69 intervals the correct class appeared in an in-zone detection. Three missed visits therefore lacked a matching in-zone detection and five had one without a matching arrival. Of 16 passes lasting less than a second, 15 triggered an alert. Observations retained 498 outside-zone boxes.

| Elapsed time (ms) | Median | p95 | Maximum |
| --- | ---: | ---: | ---: |
| Zone crossing to HA alert | 462.70 | 805.64 | 1310.51 |
| Crossing to triggering sample | 125.86 | 450.67 | 992.90 |
| Triggering sample to HA alert | 314.40 | 395.78 | 429.63 |
| Camera read to observation, all frames | 310.26 | 392.20 | 429.60 |
| Pi inference, all frames | 260.91 | 261.84 | 269.13 |

### Interpretation

The run met the roadmap's p95 latency target for matched visits and fell short of the 95% recall target. Six of eight misses occurred on returns. A short departure and a long occlusion can both produce a sequence of missing detections. The current rule can merge separate visits or rearm during an occlusion. The aggregate counts cannot determine the cause of each error.

Test explicit evidence of an exit, such as movement across the boundary, separately from a disappearance on development sequences. Keep this result as a reference. Use fresh, previously unseen sequences to validate any change informed by these results.

The 12 streets share actor designs and related timing patterns. The run uses one sampling phase per street. It cannot establish household accuracy, individual tracking performance or a daily false-alert rate.
