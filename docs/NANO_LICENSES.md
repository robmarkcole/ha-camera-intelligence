# RF-DETR Nano component decision

## Scope

Use the two unmodified ONNX Community exports below for local, synthetic, CPU inference on a lab Pi. No hosted service, token, training data, model download at runtime, package installer or exporter is involved. The repository distributes original source under Apache-2.0. It does not distribute any of the artifacts below. The evidence supports this use only. Reopen the decision for redistribution, training, a different exporter or a changed pin.

## Model provenance

- **Source**. The `roboflow/rf-detr` repository declares Apache-2.0 and explicitly identifies the RF-DETR-N 384 × 384 model as Apache-2.0 for commercial use. Do not generalize to the PML variants. No upstream Python source or training dependencies are imported.
- **Checkpoint**. The Roboflow/rf-detr-nano Hugging Face card at `9f201577d9415f0378084748d27e68586e6b3600` declares Apache-2.0. Its `model.safetensors` SHA-256 is `497b1dbcc8f9d115b806fb82d140d7e22e5b5c3fba45abefef39dd4f99c1f737`. This identifies the upstream reference, not a required runtime file. The DINOv2 repository separately states that its code and model weights are Apache-2.0. No separate backbone is loaded.
- **Data**. The upstream card identifies COCO 2017. COCO terms cover annotations under CC BY 4.0 and reserve image rights to their owners. No images, annotations, training, calibration or validation data are imported. A weight license does not grant rights to the underlying images.
- **Deployed artifact**. Hugging Face `onnx-community/rfdetr_nano-ONNX` revision `eae21cee0687a91bcf9fa071605c48d7705d2d91` independently declares Apache-2.0 for the published ONNX models. Use the repository's own preprocessor and class mapping. Its card does not document a reproducible conversion command, calibration set or exact parent hash. Rely on the export's own license for local evaluation. Do not claim bitwise equivalence to the reference checkpoint or approve a rebuild on that basis. No local conversion or quantization libraries are needed.

| File under that revision | SHA-256 |
| --- | --- |
| `onnx/model.onnx` | `9cbac6b11ce34a03034e4d5a24cfac5f18632fd6761d1311dd640232088d7fee` |
| `onnx/model_int8.onnx` | `b7ac65b911fdb07b2f3f17b4a4e3bfada76e202f8b9c536b91159945c9fea7e1` |
| `preprocessor_config.json` | `2e1eccd7d40143055fe4be530e27dc8eee3e0fe1359928b3f27a31e80582ab37` |
| `config.json` | `246ba9f59fb646d9c76de7a6b8d0b36babc06f03564bb68c5d46fa01eb21faac` |

## CPU runtime

The following unmodified wheels are validated against PyPI release metadata. The CPython 3.13 Linux ARM64 worker expands them inside temporary storage with their notices intact. No optional symbolic or quantization extras are installed.

| Package | License evidence | Wheel SHA-256 |
| --- | --- | --- |
| onnxruntime 1.32.0 | MIT, packaged LICENSE and ThirdPartyNotices.txt | `54d02baff2df38777b4c3cc7af326406fe8b8a48f54720f4c446d2d327920a79` |
| flatbuffers 25.12.19 | Apache-2.0, PyPI metadata and upstream LICENSE | `7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4` |
| protobuf 6.33.6 | BSD-3-Clause, wheel LICENSE | `e2afbae9b8e1825e3529f88d514754e094278bb95eadc0e199751cdd9a2e82a2` |

The remaining required ONNX Runtime dependencies are the lab OS packages NumPy 2.2.4 (BSD-3-Clause, bundled notices) and packaging 25.0 (Apache-2.0 or BSD-2-Clause). Pillow 11.1.0 uses the permissive PIL grant retained in the OS package. The OS supplies Python, libjpeg-turbo, BLAS, LAPACK and standard system libraries. Keep the OS packages and their individual copyright files intact. The worker uses the CPU provider only.

## Release controls

Apache-2.0 permits commercial use, modification and distribution subject to its conditions. Retain license and attribution notices, identify modified files and carry forward applicable NOTICE content. Preserve MIT and BSD notices and disclaimers. ONNX Runtime's third-party notices include Eigen under MPL-2.0. A binary release would require mapping exact included components, meeting applicable source availability and notice obligations, and reviewing the native OS and wheel dependency closure. Do not label the stack entirely Apache-2.0 or ship a runtime bundle on this decision. Fine-tuned weights would need a new dataset, parent and rights review. No warranties or trademark rights are inferred.

For removal, close the SSH session to discard the worker namespace, then remove the operator's external artifact directory when no longer needed. Keep only the hash manifest and aggregate results in version control.
