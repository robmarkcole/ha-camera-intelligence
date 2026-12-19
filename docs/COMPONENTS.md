# Component review

Use Apache-2.0 for original project code. No model files, weights, training code or third-party Python packages ship with this repository. No account or API key is required by the test loop.

## Approved scope

| Component | Evidence and decision |
| --- | --- |
| Python 3.11+ standard library | [PSF license](https://docs.python.org/3/license.html). Contributor-provided interpreter. No redistribution. |
| `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` | [MIT](https://github.com/actions/checkout/blob/3d3c42e5aac5ba805825da76410c181273ba90b1/LICENSE). Read-only checkout in CI only. |
| `ghcr.io/home-assistant/home-assistant@sha256:03c0f60f78b6957be16883a996aca11ba3b8bb9cdde4110e6f926a85cdcb2c6d` | [Core 2026.12.2](https://github.com/home-assistant/core/blob/2026.12.2/LICENSE.md) under Apache-2.0. Unmodified upstream development environment only. Use its bundled [Pillow 13.0.0](https://github.com/python-pillow/Pillow/blob/13.0.0/LICENSE) (MIT-CMU per image metadata) for synthetic frames. No image distribution or blanket approval of bundled components. |

## Synthetic evaluation

Use the same pinned image and bundled Pillow for the procedural street renderer. Shapes, colors and ground truth are generated in memory by project code. No external assets, third-party datasets, calibration or training dependencies are involved. The separate evaluation allowlist contains only hashes of generated JPEGs.

## Integration forms

The pinned Core 2026.12.2 environment includes Probatio 0.13.0 (MIT per installed metadata). Use its existing schema API and HA selectors for config and options forms inside that development image. No installer or new wheel is involved. The manifest requires only HA's camera integration and declares no Python package requirements. The offline check limits the import exception to the custom component and verifies the manifest.

## Operator-provided Pi lab environment

The lab uses installed OpenSSH (client tested with 10.3p1) and the Pi operating system's Bubblewrap (tested with 0.12.0) as external commands. OpenSSH carries standard streams. Bubblewrap creates the isolated process. Check the operating system packages' own copyright and license notices. These tools are neither bundled nor linked into the worker. No downloads, new Python packages or model artifacts are needed. This decision covers running the lab only. Packaging either utility would require a separate distribution review.

## Scoped local inference

See [the RF-DETR Nano decision](NANO_LICENSES.md) for the exact approved local lab artifacts, license evidence, transitive dependencies and release limits.

## Held for review

RF-DETR Nano is the sole planned detector. Before downloading any other weights into a project workflow, record the exact source and checkpoint licenses separately. Review base weights, dataset terms, export and quantization tools, calibration data, inference runtime, native libraries and transitive dependencies. A permissive code license alone cannot authorize a model. No auto-downloads, telemetry, gated assets or mandatory keys.

For each addition or update, propose the following in a separate review before adoption.

1. State purpose, exact version, immutable artifact hash, upstream license evidence and provenance.
2. Record rights for use, modification, commercial use, redistribution, derived weights and fine-tuning as applicable. Document attribution, notices and source obligations.
3. Check the complete shipped dependency tree and model lineage. Include an offline reproducibility and removal plan.
4. Obtain maintainer approval, update this ledger and automated checks, then add the component with required notices. Stop at any unresolved terms.

The offline check matches direct imports and the external pins, including the Nano lab inventory. It cannot establish legal rights, inspect dynamic imports or approve a new component. Review changes to the ledger, workflow and checks together.
