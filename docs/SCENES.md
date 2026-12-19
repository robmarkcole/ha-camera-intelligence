# Annotated street scenes in development HA

RF-DETR Nano INT8 found 55 of 64 annotated objects. The native HA observation retained 44. The difference is most visible when a person and a vehicle share the scene.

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

This mode returns evaluation boxes alongside the normal top-label reply. The extra fixed-size packet supports all 300 model queries. Each query contributes at most one target, the highest score among person, car, motorcycle, bus and truck. The four road-vehicle classes collapse into vehicle. The cutoff is 0.50 after sigmoid. Box coordinates are converted from normalized center and extent to clipped corners. The fixed model resize stretches both axes, so normalized corners map directly back to the input frame.

[The scorer](../dev/metrics.py) matches predictions in descending score order to the highest-overlap unmatched box of the same class. Intersection over union must be at least 0.50. Duplicates and unmatched predictions count as false positives. Unmatched annotations count as misses. Precision, recall and F1 use this single operating point. HA presence uses the class actually delivered in the observation event and requires no box. Arrival events follow the existing two-miss rearming rule and are timed separately.

## Results on the Pi 5

Two sessions on the same 64 scenes gave the same detection counts. Counts below describe one pass. Repetition checks timing and reproducibility without increasing the number of distinct examples.

| Object detection | Matches | False positives | Misses | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Person | 23 | 0 | 9 | 100% | 71.9% | 83.6% |
| Vehicle | 32 | 0 | 0 | 100% | 100% | 100% |
| Combined | 55 | 0 | 9 | 100% | 85.9% | 92.4% |

All 16 empty scenes were clear. Exact object matches occurred in 55 of 64 frames, including 11 of 16 mixed frames. Five misses were in the large group and four in the distant group. By condition, day had one miss, reduced contrast four, dusk zero and partial occlusion four. Scale, pose, contrast, body style and background are not independently randomized. These counts cannot isolate causes.

The existing HA observation publishes a single label. It reported a person in 13 of 32 person-positive frames and a vehicle in 31 of 32 vehicle-positive frames, with zero spurious labels. The complete class set was correct in 44 of 64 frames. The single-label limit discarded ten detected people and one detected vehicle across the 11 mixed scenes where both were found. The extra predictions stay in the evaluator. Changing the automation contract is separate work.

| Elapsed time in ms | Median | p95 | Maximum |
| --- | ---: | ---: | ---: |
| HA request to observation, first pass | 318.55 | 387.74 | 406.81 |
| HA request to observation, repeat | 306.62 | 351.85 | 402.16 |
| HA request to arrival event, repeat (16 events) | 307.41 | 388.80 | 388.80 |
| Pi JPEG decode, repeat | 5.10 | 5.41 | 5.51 |
| Pi preprocessing, repeat | 7.18 | 7.26 | 7.27 |
| Pi model inference, repeat | 261.34 | 262.34 | 269.72 |
| Pi postprocessing, repeat | 0.24 | 0.25 | 0.27 |

The scheduler starts the monotonic HA clock before snapshot retrieval. The bus callback stops it. Elapsed time includes validation, queueing, SSH transfer, inference, the evaluation payload and dispatch. Pi stage durations are measured locally. Percentiles use nearest rank. Cold requests took 356.70 and 493.97 ms after setup and are excluded. Scene generation, model loading, arrival-to-sampling delay and mobile notifications are excluded.

## Limits and next test

These are stylized stills with one adult figure and one vehicle at most. They exercise the inference and integration paths, not household accuracy, tracking, real visit recall or false alerts per camera-day. The next regression should preserve both classes in a mixed observation, rearm each independently and replay sequences with an explicit visit timeline.
