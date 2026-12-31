# Component review

Use Apache-2.0 for original project code. No model files, weights, training code or third-party Python packages ship with this repository. No account or API key is required by the test loop.

## Development worker

The local ARM64 build uses the official Python image pinned to `python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f`. Python uses the PSF license. The Debian base includes OpenSSL for local certificate creation. Use the bundled aiohttp client in dev Core (Apache-2.0). No HA package installation. These decisions cover local testing only. Review all base packages and notices separately before distribution.

[Wheel hashes](../worker/requirements.txt) cover the existing [runtime versions and licenses](NANO_LICENSES.md), including binary wheels for NumPy, Pillow and packaging in place of host packages. Reviewed requirements digest `41065f19122b73d041d1551fa93da507db1b49c6b2e1c8d885f0cd997967d481`. See [worker boundaries](WORKER.md).

## Approved scope

| Component | Evidence and decision |
| --- | --- |
| Python 3.11+ standard library | [PSF license](https://docs.python.org/3/license.html). Contributor-provided interpreter. No redistribution. |
| `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` | [MIT](https://github.com/actions/checkout/blob/3d3c42e5aac5ba805825da76410c181273ba90b1/LICENSE). Read-only checkout in CI only. |
| `ghcr.io/home-assistant/home-assistant@sha256:03c0f60f78b6957be16883a996aca11ba3b8bb9cdde4110e6f926a85cdcb2c6d` | [Core 2026.12.2](https://github.com/home-assistant/core/blob/2026.12.2/LICENSE.md) under Apache-2.0. Unmodified upstream development environment only. Use its bundled [Pillow 13.0.0](https://github.com/python-pillow/Pillow/blob/13.0.0/LICENSE) (MIT-CMU per image metadata) for synthetic frames. No image distribution or blanket approval of bundled components. |

## Marketplace pilot

Version 0.5.0b1 targets installation by repository link. The offline lab
uses the pinned Core image's Marketplace repository parser and integration
manifest checks. The integration uses Core's entity registry and Recorder
attribute exclusions. No publication workflow, additional runtime dependency,
new worker protocol or additional model permission is included.

## Detection preview

The optional [camera evaluation](INTEGRATION.md#camera-evaluation) reuses
Core's bundled Pillow for bounded JPEG decoding, resizing and annotation
in an executor. The dedicated worker accepts fixed-size RGB through a
separately enabled authenticated endpoint. This adds no dependency or
permission to redistribute images. Repository tests use generated data.

## Synthetic evaluation

Use the same pinned image and bundled Pillow for the procedural street renderer and standalone demo camera. Generate both demo frames in an executor during setup. The integration archive contains original code and metadata only. Shapes, colors and ground truth are generated in memory by project code. No external assets, third-party datasets, calibration or training dependencies are involved. The separate evaluation allowlist contains only hashes of generated JPEGs.

## Integration forms

The pinned Core 2026.12.2 environment includes Probatio 0.13.0 (MIT per installed metadata). Use its existing schema API and HA selectors for config and options forms inside that development image. No installer or new wheel is involved. The manifest requires only HA's camera integration and declares no Python package requirements. The offline check limits the import exception to the custom component and verifies the manifest.

## Operator-provided Pi lab environment

The lab uses installed OpenSSH (client tested with 10.3p1) and the Pi operating system's Bubblewrap (tested with 0.12.0) as external commands. OpenSSH carries standard streams. Bubblewrap creates the isolated process. Check the operating system packages' own copyright and license notices. These tools are neither bundled nor linked into the worker. No downloads, new Python packages or model artifacts are needed. This decision covers running the lab only. Packaging either utility would require a separate distribution review.

## Scoped local inference

See [the RF-DETR Nano decision](NANO_LICENSES.md) for the exact approved local lab artifacts, license evidence, transitive dependencies and release limits.

## Considered but not adopted

### Supervision and Trackers

**Decision.** Keep both libraries out of the HA integration and Pi worker. Minimize the number of direct and transitive dependencies. Keep the bounded spatial matcher and class visit policy in HA, and run the selected RF-DETR export directly with the [reviewed ONNX stack](NANO_LICENSES.md). Training and evaluation use would require separate approval.

**Overlap.** Supervision provides box overlap calculations, polygon membership, crossing counts, annotations and detection metrics. Its tracked crossings require object IDs and a first observation inside a zone does not count as a crossing. HA should alert on that first observation, suppress repeat alerts when another person joins and preserve occupancy through outages. Supervision removed ByteTrack in 0.31.0. Using its successor would require the separate Trackers package and tuning for 2 Hz sampling.

**Dependency cost.** The investigation used PyPI release metadata for CPython 3.13 on Linux ARM64. Counts include each candidate and its default transitive dependencies, excluding the lab's existing NumPy, Pillow and packaging. The second row includes the first.

| Candidate | Project license | Additional packages | Estimated wheel downloads |
| --- | --- | ---: | ---: |
| Supervision 0.34.1 | MIT | 20 | 84.3 MB |
| Supervision with Trackers 2.7.1 | MIT and Apache-2.0 respectively | 28 | 141.6 MB |

These estimates depend on the versions available at review time. Installed size, memory and latency were not measured. Supervision brings SciPy, Matplotlib and PyAV. Trackers adds OpenCV. Before adoption, review the exact wheels, including FFmpeg and codec terms in PyAV and FFmpeg and Qt notices in Linux OpenCV builds. The top-level licenses alone cannot settle redistribution rights.

**When to reconsider.** In the [2 Hz synthetic replay](SPATIAL.md#raspberry-pi-5-results), 83 of 96 visits triggered an alert, covering every visit with a matching in-zone detection. Of the 13 remaining visits, one fell between samples and 12 had no matching in-zone detection. The run produced one duplicate and zero false alerts. Neither candidate ran in this test. Investigate detection confidence and zone rejection first. Revisit a tracker if missed associations or duplicate alerts become a material problem. Compare on the same observations and report visit recall, duplicates, false alerts and arrival latency alongside dependency cost.

Supervision's annotations and standard detection metrics may be useful in a [separate training environment](../ROADMAP.md#personalization-without-a-cloud-dependency). Keep visit scoring independent so it still measures alerts delivered by HA.

## Held for review

The dev lab supports Nano and the optional [RF-DETR Small export](SMALL.md). Before downloading any other weights into a project workflow, record the exact source and checkpoint licenses separately. Review base weights, dataset terms, export and quantization tools, calibration data, inference runtime, native libraries and transitive dependencies. A permissive code license alone cannot authorize a model. No auto-downloads, telemetry, gated assets or mandatory keys.

For each addition or update, propose the following in a separate review before adoption.

1. State purpose, exact version, immutable artifact hash, upstream license evidence and provenance.
2. Record rights for use, modification, commercial use, redistribution, derived weights and fine-tuning as applicable. Document attribution, notices and source obligations.
3. Check the complete shipped dependency tree and model lineage. Include an offline reproducibility and removal plan.
4. Obtain maintainer approval, update this ledger and automated checks, then add the component with required notices. Stop at any unresolved terms.

The offline check matches direct imports and the external pins, including both detector inventories. It cannot establish legal rights, inspect dynamic imports or approve a new component. Review changes to the ledger, workflow and checks together.
