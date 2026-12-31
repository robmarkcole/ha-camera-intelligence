# Adaptive sampling after uncertain detections

## When sampling speeds up

The optional [scheduler](../custom_components/camera_intelligence/scheduler.py) watches the raw candidates before HA publishes its observations. It requests a burst when [temporal confirmation](CONFIDENCE.md#decision-rule) withholds at least one candidate scoring from 0.25 to below 0.50. A weak secondary box can trigger a burst even when another object is strong. Outside-zone candidates qualify so the next capture can catch a crossing. The zone and confirmation rules for alerts are unchanged.

- Request three follow-up captures at 3 Hz. Recalculate the next deadline from the last request start. A fast inference result does not cause an early extra sample. An overdue request can start immediately.
- Keep one inference in flight and at most one pending image. A result with a newer capture already queued cannot start a burst.
- Repeated uncertainty cannot extend a burst. After its last request, wait two seconds before a new triggering sample can start another. This cooldown is independent of the alert cooldown.
- A faster motion setting takes priority and consumes the same three-request budget. A worker failure cancels the burst. No images, identifiers or additional timers are retained for this policy.

The setting defaults to off, including for existing entries. Change it through the [setup or options form](INTEGRATION.md#what-the-integration-does). No new dependencies, model, worker protocol or notification settings are needed.

## Reproduce the comparison

Use the [reviewed local artifacts and Pi lab](NANO_LAB.md#reproduce). Run the two commands sequentially so each gets a dedicated Pi worker.

```sh
python3 -I tools/check.py
python3 tools/dev_ha.py
python3 -B -m tools.ha_lab --pi --held-out v3
python3 -B -m tools.ha_lab --pi --held-out v3 --adaptive
```

Both runs use the [frozen v3 replay](CONFIDENCE.md#reproduce) in disposable development HA with 96 synthetic visits, 192 approved 720p images, the center zone and motion acceleration off. Each run lasts 311.52 seconds after preparation. Both use RF-DETR Nano INT8, the same confidence thresholds and the same spatial visit policy. The camera selects an image by elapsed time. Different capture schedules can therefore sample different poses. Compare the top-level results from the two runs. The separate `previous_policy` field in each report evaluates the older 0.50 cutoff on that run's observations.

Arrival latency runs from the scheduled crossing to the first matching HA event callback. It includes the wait for a triggering sample, any confirmation delay, Pi inference and transport. Phone delivery and startup are excluded. Missed visits have no latency sample. The scorer uses the triggering capture time to associate a visit, so a callback after departure can still count. Stage percentiles use nearest rank and do not add. The timed observations exclude the cold and closing samples. The run aborts on an invalid, expired, failed or replaced sample.

## Interpreting short visits

Eight visits last 360 ms and another eight last 670 ms. A 3 Hz interval is about 333 ms. To confirm a weak candidate twice during a 360 ms visit, the first sample must arrive in roughly the first 27 ms, even before allowing for jitter or a slow reply. A burst triggered by that candidate cannot recover a visit that went entirely unsampled.

As a timing check, shift an ideal 500 ms sampling grid in 1 ms steps from 0 through 499 ms. Count a visit if a grid point falls at or after its start and strictly before its end, using the [v3 schedule](../dev/spatial_suite.py) rounded to milliseconds. Of 500 offsets, 396 sample 94 visits, 88 sample 93 and 16 sample 92. This calculation assumes perfect cadence and says nothing about detector accuracy. The actual Pi comparison below uses one run per policy, so small differences can reflect sampling phase or timing jitter.

## Pi 5 results

**Keep fixed 2 Hz as the default.** Adaptive sampling processed 3.2% more frames and matched one fewer visit. Its median arrival latency was 16 ms lower and p95 was 48 ms lower. The small timing improvement applied to different sets of matched visits.

The fixed run used the unchanged integration at `29d2463`. The adaptive run followed on the same Pi with a fresh session. Each used one worker. Both completed without failures, replacements or expiry. Both controls were silent.

| Measure | Fixed 2 Hz | Adaptive |
| --- | ---: | ---: |
| Timed frames | 620 | 640 |
| Effective samples per second | 1.990 | 2.054 |
| Visits sampled | 94/96 | 93/96 |
| Visits with an accepted in-zone detection | 88/96 | 88/96 |
| Visits with an alert | 87/96 | 86/96 |
| Recall | 90.6% | 89.6% |
| People | 39/48 | 39/48 |
| Vehicles | 48/48 | 47/48 |
| Initial visits | 30/32 | 30/32 |
| Returns | 30/32 | 29/32 |
| Brief passes | 27/32 | 27/32 |
| Subsecond visits | 12/16 | 12/16 |
| Duplicate alerts | 0 | 1 |
| False alerts | 0 | 0 |
| First alerts after departure | 6 | 7 |

HA issued 20 bursts covering 60 timed captures. These are captures at the faster target, including requests that would otherwise have run at the baseline. The net increase was 20 frames. The measured interval between a burst request and its preceding request was 335.84 ms at the median (2.98 Hz), 347.85 ms at p95 and 393.00 ms at maximum.

| Latency in ms | Fixed median | Adaptive median | Fixed p95 | Adaptive p95 |
| --- | ---: | ---: | ---: | ---: |
| Arrival to HA alert | 596.73 | 580.71 | 1040.85 | 993.28 |
| Arrival to triggering sample | 271.83 | 264.36 | 724.25 | 693.14 |
| Triggering sample to HA alert | 309.60 | 309.93 | 381.39 | 414.65 |
| Sample to observation, all timed frames | 307.66 | 310.85 | 381.37 | 400.36 |
| Pi inference, all timed frames | 261.95 | 261.25 | 263.01 | 262.42 |

The slowest first alert took 4539.03 ms at fixed cadence and 4579.00 ms with bursts. Each run met the two-second p95 target and fell short of 95% recall. Neither can establish a daily false-alert rate.

The adaptive duplicate occurred during an initial visit in shade. The net loss was in return visits, while brief-pass recall was unchanged. These aggregates cannot establish why a particular visit was missed. Before changing the default, vary the start phase across repeated trials and separate time to first usable detection from time waiting for confirmation or rearming.
