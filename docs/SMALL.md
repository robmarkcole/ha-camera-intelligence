# RF-DETR Small in the development lab

Optional full-frame model for generated JPEGs only. The default remains Nano.
Use the [lab setup](NANO_LAB.md#reproduce) with the same three wheels and
`small_448_int8.onnx` together in the external directory named by `NANO_ARTIFACTS`.
Run `python3 -B -m tools.ha_lab --pi --model small --scenes` for the
64 annotated scenes or replace `--scenes` with `--held-out v3` for temporal
confirmation. Omit `--model small` to repeat with Nano. Region crops remain
Nano-only. Missing or modified files fail verification. To remove Small,
stop the lab and delete its external model and export environment.

## Artifact review

The Roboflow/rf-detr-small public model card declares Apache-2.0 for the
checkpoint. Use revision `3bdc465063270f99769da5a1b4c00c68bd2d439d` from
Hugging Face. Verify SHA-256 before loading local files.

| File | SHA-256 |
| --- | --- |
| config.json | cbc9ccde8860c7587c0672cd4df1e9ae2ee93112fef853283435e95dd7e0a595 |
| model.safetensors | 2bfab2fa5f5fcc4870e756c8dc8d2d5acca3a68ffcc0f7e84972661873eb5a1d |
| fp.onnx | 76e286088c23c870a95f2e7e0745550e415b5aad18ef2f96e259d8ab7e77ed06 |
| small_448_int8.onnx | ac826d8b228bab78ab2d203bdac11860f191907309a1dfc9abd67479a039e905 |

Local experiment only. No redistribution of weights or datasets. The checkpoint
uses a DINOv2 backbone and COCO labels. The card does not resolve individual
training image rights. Review lineage, terms and third-party notices again
before distribution. No calibration images, remote model code or training.
The [Pi runtime inventory](NANO_LICENSES.md) is unchanged.

## Development evidence

Two exports produced identical FP32 and INT8 hashes. Both graphs passed
ONNX validation. Freezing the positional embeddings preserved the reference
outputs on a seeded random input. The exported floating-point graph produced
finite outputs on three generated tensors. Query ordering can differ, so
numerical equivalence and the accuracy cost of INT8 remain open.

In a one-off local check, disposable Core ran the [64 generated scenes](SCENES.md)
with the verified Small graph, the same worker detector and binary protocol,
and a local subprocess in place of Pi transport. The export runtime and
Pillow 13.0.0 ran on Apple silicon. With the existing 0.50 confidence and
0.50 overlap thresholds, Small matched the published Nano counts. It found
32 of 32 vehicles and 23 of 32 people, with zero false positives. Median
end-to-end latency was 127 ms and p95 was 145 ms. The lab reports one
vehicle category and cannot establish bus or van accuracy.

On the separate synthetic scheduler fixtures the same local setup used
the existing temporal policy. A 30 second window at a target of 2 Hz
delivered 59 observations, zero replacements, median 145 ms and p95 155 ms.
Options reload and unload passed. No Pi speed, paired runtime compatibility,
camera freshness, notification delivery or production readiness is established.
Repeat both tests on the dedicated lab Pi before making hardware claims.

## Offline export

Use an isolated CPython 3.12 environment on Apple silicon outside the checkout.
Use Torch 2.10.0 and torchvision 0.25.0 (BSD), Transformers 5.10.2 and
safetensors 0.8.0 (Apache-2.0), NumPy 2.2.4 (BSD), ONNX 1.21.0 (Apache-2.0)
and ONNX Runtime 1.24.4 (MIT). These build tools and their dependencies
stay separate from HA, the worker and CI. Set HF_HUB_OFFLINE and
HF_HUB_DISABLE_TELEMETRY to 1. Put the verified inputs under `weights`.
The graph embeds RGB normalization and fixes positional embeddings at 448.
Dynamic per-channel quantization applies only to MatMul. A different export
hash needs separate review.


```python
import torch, numpy as np, onnx, onnxruntime as ort
from transformers import RfDetrForObjectDetection
from onnxruntime.quantization import quantize_dynamic, QuantType

torch.set_num_threads(3)
torch.manual_seed(9)


class Wrapper(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.net = RfDetrForObjectDetection.from_pretrained(
            "weights", local_files_only=True, attn_implementation="eager"
        )
        self.register_buffer(
            "avg", torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
        )
        self.register_buffer(
            "std", torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)
        )

    def forward(self, x):
        out = self.net(pixel_values=(x - self.avg) / self.std)
        return out.logits, out.pred_boxes


model = Wrapper().eval()
x = torch.rand(1, 3, 448, 448)
with torch.no_grad():
    refs0 = model(x)
    for module in model.modules():
        if type(module).__name__ == "RfDetrDinov2Embeddings":
            module.register_buffer(
                "fixed448",
                module.interpolate_pos_encoding(torch.zeros(1, 785, 384), 448, 448),
            )
            embed = module
    embed.interpolate_pos_encoding = lambda *a, **kw: embed.fixed448
    for a, b in zip(refs0, model(x)):
        torch.testing.assert_close(a, b)
    torch.onnx.export(
        model,
        (x,),
        "fp.onnx",
        input_names=["pixel_values"],
        output_names=["logits", "pred_boxes"],
        opset_version=18,
        dynamo=False,
        external_data=False,
    )
    onnx.checker.check_model("fp.onnx")
    session = ort.InferenceSession("fp.onnx", providers=["CPUExecutionProvider"])
    for z in [
        x,
        torch.rand_like(x),
        torch.nn.functional.interpolate(
            torch.rand(1, 3, 28, 28), size=(448, 448), mode="bilinear"
        ),
    ]:
        for r, o in zip(model(z), session.run(None, {"pixel_values": z.numpy()})):
            assert np.isfinite(o).all()
            print(np.abs(r.numpy() - o).mean())
path = "small_448_int8.onnx"
quantize_dynamic(
    "fp.onnx",
    path,
    per_channel=True,
    weight_type=QuantType.QInt8,
    op_types_to_quantize=["MatMul"],
)
onnx.checker.check_model(path)
sess = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
res = sess.run(None, {"pixel_values": x.numpy()})
print([(a.shape, np.isfinite(a).all()) for a in res])
```
