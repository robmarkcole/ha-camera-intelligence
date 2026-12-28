"""Closed development boundary."""

DOMAIN = "camera_intelligence"
LAB = DOMAIN + "_dev_session"
CAMERA = "camera.synthetic"
MOTION = "binary_sensor.synthetic_motion"
SIGNAL = DOMAIN + "_update"
DETECTION = DOMAIN + "_detection"
OBSERVATION = DOMAIN + "_observation"

DEMO_CAMERAS = {"street": "Synthetic street", "walk": "Synthetic footpath"}
MODELS = {
    "demo": "Scripted demo (no inference)",
    "scripted": "Scripted lab worker (no inference)",
    "nano": "RF-DETR Nano · 384 INT8",
    "small": "RF-DETR Small · 448 INT8",
}


REMOTE_CAMERAS = {
    "alternating": "Synthetic alternating view",
    "fixed": "Synthetic fixed view",
}


def available(lab, remote=None):
    if remote:
        return REMOTE_CAMERAS, {k: MODELS[k] for k in remote["models"]}
    if lab is None:
        return DEMO_CAMERAS, {"demo": MODELS["demo"]}
    return {k: entity.name for k, entity in lab.cameras.items()}, {
        k: MODELS[k] for k in lab.models
    }
