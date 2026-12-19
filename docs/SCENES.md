# Annotated street scenes in development HA

RF-DETR Nano INT8 found 55 of 64 annotated objects. The native HA observation now retains every detection. Reporting both classes recovered ten person detections and one vehicle detection previously lost in mixed scenes.

## Reproduce

Use the same [pinned Core image, external artifacts and verified Pi 5](NANO_LAB.md#reproduce) as the integration lab. Run from the repository root.

```sh
python3 -I tools/check.py
python3 -B -m tools.ha_lab --pi --scenes
```

The headless lab starts the native integration via its configuration flow. It samples the synthetic HA camera twice per second with motion disabled. A single verified SSH session carries JPEGs to the isolated worker. There is one unscored cold request using an empty frame, followed by all 64 frames shuffled with seed 410. A missing, expired, replaced or mismatched result invalidates the run. Neither the Pi nor the model receives the ground truth.

To reproduce a local archive without a Pi, run `python3 -B -m tools.export_scenes ../synthetic-street-64.zip` using the pinned local Docker image. Choose a new path outside the checkout. The ZIP contains the 64 unmarked JPEGs and `annotations.json` in COCO detection format. Box coordinates are pixel x, y, width and height. Dataset category 1 is person and category 2 is the aggregated vehicle class. These IDs are local to the export. Do not commit the archive or extracted images.

## Ground truth

[The renderer](../dev/scenes.py) draws original figures, road vehicles, trees, buildings and street markings using the existing Pillow environment. Each of 16 backgrounds is rendered empty, with a pedestrian, with a vehicle and with both. Four scales cross four conditions (day, reduced contrast, dusk and a foreground obstruction). Each class appears 32 times. The four variants for a background share geometry, so the observations are correlated.

Visible-object boxes come from the resized alpha masks before JPEG encoding. The renderer thresholds opacity at 128, excludes shadows and removes the occluded part before taking tight half-open pixel bounds. No model output is used to label the images. Each JPEG is 1280 × 720 at quality 85. [The scene protocol](../dev/scene_wire.py) pins all 64 hashes. HA, the relay and the worker reject other bytes. The original integration and benchmark keep their own separate allowlists.

## How scoring works

All native integration runs return boxes alongside the top-label reply. The extra fixed-size packet supports all 300 model queries. Each query contributes at most one target, the highest score among person, car, motorcycle, bus and truck. The four road-vehicle classes collapse into vehicle. The cutoff is 0.50 after sigmoid. Box coordinates are converted from normalized center and extent to clipped corners. The fixed model resize stretches both axes, so normalized corners map directly back to the input frame.

[The scorer](../dev/metrics.py) matches predictions in descending score order to the highest-overlap unmatched box of the same class. Intersection over union must be at least 0.50. Duplicates and unmatched predictions count as false positives. Unmatched annotations count as misses. Precision, recall and F1 use this single operating point. HA presence compares the set of labels in the actual observation event with the annotated class set, once per class per frame. It does not score localization. The evaluator also checks every reported box, score and count against the worker reply. A missing or duplicate arrival invalidates the run. Expected arrivals are classes present now and absent in both preceding valid frames, or unseen so far. Arrival events are timed separately.

## Results on the Pi 5

A fresh single-label baseline and two multi-object sessions on the same 64 scenes gave the same model detection counts. Counts below describe one pass. Repetition checks timing and reproducibility without increasing the number of distinct examples.

| Object detection | Matches | False positives | Misses | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Person | 23 | 0 | 9 | 100% | 71.9% | 83.6% |
| Vehicle | 32 | 0 | 0 | 100% | 100% | 100% |
| Combined | 55 | 0 | 9 | 100% | 85.9% | 92.4% |

All 16 empty scenes were clear. Exact object matches occurred in 55 of 64 frames, including 11 of 16 mixed frames. Five misses were in the large group and four in the distant group. By condition, day had one miss, reduced contrast four, dusk zero and partial occlusion four. Scale, pose, contrast, body style and background are not independently randomized. These counts cannot isolate causes.

### What reached HA

| HA observation | Single label | Multi-object, each pass |
| --- | ---: | ---: |
| Person present when annotated | 13/32 | 23/32 |
| Vehicle present when annotated | 31/32 | 32/32 |
| Class recall | 44/64 (68.8%) | 55/64 (85.9%) |
| Complete class set correct | 44/64 frames | 55/64 frames |
| Both classes on mixed frames | 0/16 | 11/16 |
| Spurious classes | 0 | 0 |
| Arrival events | 16 | 19 |

The single-label baseline used the previous integration with the same evaluation packet, scene order and thresholds. Both updated runs emitted 11 person arrivals and eight vehicle arrivals. These counts depend on the shuffled order and the two-miss rearming rule. They are not a measure of visit recall.

### Latency

| Elapsed time in ms | Median | p95 | Maximum |
| --- | ---: | ---: | ---: |
| HA request to observation, single label | 309.44 | 405.23 | 415.43 |
| HA request to observation, multi-object | 306.48 | 363.52 | 435.09 |
| HA request to observation, multi-object repeat | 307.00 | 381.38 | 408.03 |
| HA request to arrival, single label (16 events) | 308.70 | 405.24 | 405.24 |
| HA request to arrival, multi-object (19 events) | 307.75 | 363.55 | 363.55 |
| HA request to arrival, multi-object repeat (19 events) | 306.73 | 381.48 | 381.48 |
| Pi verification, multi-object repeat | 0.07 | 0.08 | 0.08 |
| Pi JPEG decode, multi-object repeat | 5.14 | 5.41 | 5.55 |
| Pi preprocessing, multi-object repeat | 7.18 | 7.23 | 7.29 |
| Pi model inference, multi-object repeat | 261.94 | 264.09 | 266.48 |
| Pi postprocessing, multi-object repeat | 0.24 | 0.26 | 0.30 |

The scheduler starts the monotonic HA clock before snapshot retrieval. The bus callback stops it. Elapsed time includes validation, queueing, SSH transfer, inference, the object payload and dispatch. Pi stage durations are measured locally. Percentiles use nearest rank. Cold requests took 504.52, 364.86 and 431.56 ms after setup and are excluded. Scene generation, model loading, arrival-to-sampling delay and mobile notifications are excluded.

Median inference took 261.84 ms before and 262.06 and 261.94 ms after. End-to-end medians were within 3 ms of one another. The tail varied across runs and the arrival samples differ. These measurements do not establish a speedup.

## Limits and visit testing

These are stylized stills with one adult figure and one vehicle at most. A separate [scripted integration test](INTEGRATION.md) exercises multiple people in one frame. Neither test establishes household accuracy, tracking, real visit recall or false alerts per camera-day. The [timed visit replay](VISITS.md) covers annotated entries, brief occlusions, departures and overlapping classes. Worker outages are tested separately.
