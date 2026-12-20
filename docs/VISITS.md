# Timed zone visits in development HA

## Reproduce

Use the [reviewed Pi 5 lab](NANO_LAB.md#reproduce) with the local Nano INT8 artifacts and pinned Core image. Run each command separately. The default visit rate is two samples per second. The replay disables motion acceleration.

```sh
python3 -I tools/check.py
python3 -B -m tools.ha_lab --pi --visits
python3 -B -m tools.ha_lab --pi --visits 1
```

The launcher configures the center zone through the native HA setup form. The same isolated worker processes generated 1280 × 720 JPEGs. Visit mode checks a separate list of 48 pinned poses at the camera, relay and worker. Only the evaluator has the [timeline and visit annotations](../dev/visits.py). The worker receives no zone, clock or visit data. A dropped, expired, failed or mismatched sample invalidates the run.

## Ground truth

Four 16.37-second sequences show a daylight street, reduced contrast, dusk and a foreground obstruction. The nonintegral duration moves entries relative to the sampling clock. Each sequence has two staggered arrivals, simultaneous re-entry by both classes, and a short return by one class. A visit means uninterrupted presence of one class in the center half of the image, including the scripted occlusion. The other class can enter or leave independently.

| Visit in each sequence | Entry (s) | Exit (s) | Detail |
| --- | ---: | ---: | --- |
| Person | 1.19 | 5.62 | Hidden from 3.20 to 3.91 |
| Vehicle | 2.46 | 6.94 | Lingers after the person leaves |
| Person and vehicle, scored separately | 8.87 | 12.04 | Vehicle hidden from 10.75 to 11.39 |
| Short return | 14.26 | 14.96 | Alternates between person and vehicle |

The renderer checks each visible silhouette's horizontal midpoint against the intended pose before playback. It holds each pose until its transition time. A simulated crossing is an instantaneous position change. The camera chooses the current pose using elapsed monotonic time, so an inference delay cannot stretch a visit.

## Scoring and clocks

- A cold empty request precedes the timed sequence. The next camera read sets time zero. A final empty sample closes the run. The scored timeline lasts 65.48 seconds.
- The first `camera_intelligence_detection` event of the right class whose triggering sample falls in the annotated interval matches that visit. Entry is inclusive and exit exclusive. A callback after departure still counts when the sample was in the visit. These late first alerts are counted separately.
- Additional alerts for a matched visit are duplicates. Alerts without a matching class and interval are false alerts. Visits with no matching alert stay in the recall denominator. The report also counts visits with any sample and with an in-zone detection.
- Latency starts at the scheduled crossing and ends at the HA event bus callback. This includes sampling delay, HA processing, transfer, Pi inference and dispatch. Times use one HA monotonic clock. Only matches contribute latency. The Pi measures inference duration separately. Model loading, rendering, HA notification actions and phone delivery are excluded. Percentiles use nearest rank.

## Pi 5 results with RF-DETR Nano INT8

| Metric | 1 Hz | 2 Hz |
| --- | ---: | ---: |
| Timed frames | 66 | 131 |
| Visits sampled | 18 | 20 |
| Visits with an in-zone detection | 18 | 20 |
| Visits alerted | 18/20 | 20/20 |
| Visit recall | 90% | 100% |
| People | 9/10 | 10/10 |
| Vehicles | 9/10 | 10/10 |
| 700 ms returns | 2/4 | 4/4 |
| Duplicates | 0 | 0 |
| False alerts | 0 | 0 |
| First alerts delivered after exit | 1 | 2 |
| Out-of-zone boxes in observations | 60 | 114 |

| Duration in ms | 1 Hz median | 1 Hz p95 | 2 Hz median | 2 Hz p95 |
| --- | ---: | ---: | ---: | ---: |
| Crossing to HA alert | 811.76 | 1199.26 | 594.60 | 815.79 |
| Crossing to triggering sample | 496.61 | 890.26 | 269.04 | 494.68 |
| Triggering sample to HA alert | 311.13 | 366.59 | 315.23 | 364.94 |
| Sample to observation, all frames | 311.30 | 397.83 | 310.03 | 380.00 |
| Pi model inference, all frames | 262.20 | 273.18 | 261.12 | 262.48 |

Both runs completed with one warm worker, zero sample errors, no expired or replaced frames and no duplicate alerts. Medians and percentiles are calculated independently, so timing rows need not add up. The two missed visits at 1 Hz fell between samples. The reported p95 at that rate is the slowest of 18 matched visits.

### Why elapsed time matters

An initial policy required three valid misses to rearm a class. At 1 Hz this produced only 12 alerts for 20 visits even though the detector found 18 visits. The earlier visit could stay active across a departure and return. At 2 Hz that same policy delivered 20 alerts.

This earlier replay used the pre-tracking policy. The [spatial evaluation](SPATIAL.md) documents the current behavior. The previous policy required misses spanning one second and kept a separate two-second cooldown per class. It alerted on all 18 sampled visits at 1 Hz. Keep 2 Hz as the starting point for one camera on this Pi. The shorter wait for the next sample matters more here than small differences in inference time.

### Limits

These are repeated poses on four backgrounds, with one actor per class. The same sequences informed the rearming change. Treat the result as a regression test. It cannot establish general visit recall, identity tracking or false alerts per camera-day. The timed runs do not include a worker outage. Offline tests cover failures during the absence timer and a separate scripted HA run checks reconnection. The [held-out evaluation](HELD_OUT.md) varies entry phases, gaps, boundary movement and negative periods on new sequences.
