# Selective region inference for small people

## How the Pi selects a crop

The [worker](../dev/nano.py) starts with the usual full-frame RF-DETR Nano INT8 inference on each verified 1280 × 720 JPEG. With `--regions` enabled it can run the same warm 384 × 384 model once more on a 640 × 360 crop from the original decoded image. A person occupies twice as many model input pixels along each axis. No extra image crosses the network. The crop stays in worker memory for that request.

1. Look for a person proposal scoring at least 0.05 and below 0.50, with predicted height from 2.5% through 20% of frame height and positive width up to 15% of frame width. Skip proposals overlapping a strong person. Choose the highest remaining score. The 0.05 floor is private to the crop selector. It cannot trigger an HA observation on its own.
2. Center the crop on the proposal and shift it inside the image at edges. Keep the original aspect ratio. After any second pass, process the next request with full-frame inference alone so the worker can catch up at 2 Hz.
3. Map crop predictions to normalized full-frame coordinates. Require a person score of at least 0.50 and overlap of at least half the larger box extent on each axis. Use this same overlap rule to avoid duplicating strong full-frame detections. Keep the best matching crop result, replacing overlapping weak person boxes while preserving vehicles and other people. If there is no qualifying result, keep the full-frame output. Never exceed the existing 300-box limit.
4. HA applies its existing [confidence, zone and visit rules](CONFIDENCE.md#decision-rule). Scores below 0.25 stay out of the reply's detection list. The Pi never sees the fixture annotations, person scale or visit schedule.

## Reproduce

Use the [reviewed Pi lab](NANO_LAB.md#reproduce), pinned development HA image and external INT8 artifacts. Run sequentially with dedicated worker sessions.

```sh
python3 -I tools/check.py
python3 tools/dev_ha.py
python3 -B -m tools.ha_lab --pi --held-out v3
python3 -B -m tools.ha_lab --pi --held-out v3 --regions
```

Both runs use the same [frozen synthetic v3 timeline](CONFIDENCE.md#reproduce) with 96 visits over 311.52 seconds, 192 allowlisted images, a center zone and fixed 2 Hz requests. Motion and adaptive sampling are off. Full-frame inference is the default. Compare the two top-level reports. The separate `previous_policy` field replays a historical confidence threshold within a run.

The [scorer](../dev/visits.py) matches by class and triggering capture time. A second alert during that visit is a duplicate. An unmatched alert is false. Latency starts at scheduled arrival and ends at the first matching HA bus callback. It includes waiting for a sample, confirmation, queueing, transport, all inference passes and dispatch. It excludes cold start and phone delivery. Misses have no latency sample. First callbacks after departure still count. Per-stage percentiles use nearest rank and do not add.

The timed frames exclude the cold and closing requests. The Pi reports three aggregate counters after the v3 region session ends, covering all requests including those two boundary frames. They count extra passes, accepted refinements and refinements whose original score was below 0.25. Multiple refinements can belong to one visit, or occur outside the zone. Reported inference time sums both model calls on frames with a crop.

## Pi 5 results

**Keep full-frame inference as the default.** Region inference matched the same number of visits in every person-size group, added one duplicate and raised median arrival latency by 120 ms. The extra passes stayed within the queue capacity at 2 Hz.

The control ran first using the full-frame worker from `25132d1` with scale reporting added to the evaluator. The region run followed in a fresh session. Each used one worker, returned 620 timed observations at 1.99 Hz and completed without replacement, expiry or failure. Motion and adaptive bursts stayed off.

| Measure | Full frame | Selective regions |
| --- | ---: | ---: |
| Visits sampled | 93/96 | 93/96 |
| Visits with an accepted in-zone detection | 87/96 | 87/96 |
| Visits with an alert | 86/96 | 86/96 |
| Recall | 89.6% | 89.6% |
| People | 38/48 | 38/48 |
| Vehicles | 48/48 | 48/48 |
| Subsecond visits | 11/16 | 11/16 |
| Duplicate alerts | 0 | 1 |
| False alerts | 0 | 0 |
| First alerts after departure | 6 | 9 |

The region worker ran 191 additional model calls across 622 total requests, a 30.7% increase. Four crops met the merge criteria (2.1% of crops). One of those started from a proposal below 0.25. A stronger box can arrive during an already active visit. Both controls were silent. The one duplicate was a vehicle alert during an initial visit in daylight. The aggregate comparison cannot establish its cause.

| Person height in the renderer | Full-frame visits matched | Region visits matched |
| --- | ---: | ---: |
| Large, 405 px | 6/12 | 6/12 |
| Medium, 235 px | 11/12 | 11/12 |
| Small, 125 px | 10/12 | 10/12 |
| Distant, 65 px | 11/12 | 11/12 |

The [scale breakdown](../dev/spatial_suite.py) groups visits by nominal sprite height before occlusion. These are class visits, including those with a companion. Crop eligibility uses the predicted box height, so a crop can occur in any group. Each group has the same four brief-pass durations and spans all four scene conditions.

| Latency in ms | Full median | Region median | Full p95 | Region p95 |
| --- | ---: | ---: | ---: | ---: |
| Zone arrival to HA alert | 583.44 | 703.39 | 1034.95 | 1064.10 |
| Arrival to triggering sample | 275.89 | 278.08 | 728.95 | 701.55 |
| Triggering sample to HA alert | 309.30 | 369.11 | 362.71 | 591.69 |
| Sample to observation, all timed frames | 308.49 | 370.94 | 398.10 | 583.97 |
| Pi inference, all timed frames | 262.23 | 261.28 | 263.16 | 522.90 |

The slowest first alert took 4573.12 ms for full frames and 4550.62 ms for regions. Both met the two-second p95 target and fell short of 95% recall. One run per mode on reused synthetic scenes cannot establish household accuracy, daily false alerts or a causal latency difference for any individual visit. Sample times can differ between runs.

### What to investigate next

Six of ten misses occurred in the largest group in each run. Check that group's visible annotations, confidence, midpoint rejection and visit rearming by episode. Separate visits that fell between captures. Test any change on new streets before promoting it. A person with no usable proposal cannot trigger a second pass under this rule.
