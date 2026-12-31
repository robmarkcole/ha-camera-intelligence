# Persistent pairing in the development lab

Dev Core owns sampling, zones and event policy. The ARM64 container owns model loading and inference. By default each inference request sends one generated JPEG over certificate-pinned HTTPS. The worker accepts only two exact synthetic 720p fixtures from pinned Core. Other encoders may produce different bytes and fail closed. The service never fetches a camera URL. No images are written by the worker.

## Build locally

Use Python 3.11 or newer and a local Docker engine with the pinned base
cached. Supply a private directory outside the checkout with exactly the six
[approved ARM64 wheels](../worker/requirements.txt). From the repository root run

```sh
python3 -I tools/workerctl.py build "$WHEELS"
```

The command checks each digest before copying the wheels and five reviewed
source files into a temporary build context. Docker builds the ARM64 image
`camera-intelligence-dev:trial` with network access disabled for build steps.
The command prints the local image ID. No model files enter the image.

Transfer with Docker save and load over a trusted channel if needed. Verify the image digest. Supply a read-only directory with one or both approved graphs named `model_int8.onnx` and `small_448_int8.onnx`. Startup verifies each graph against the [model pins](../dev/nano.py). Model changes load on demand.

## Install on Linux

Copy `tools/workerctl.py` to a private working directory on the worker.
Use Python 3.11 or newer with access to the local Docker engine. Check
that Docker starts at boot. Keep the graphs readable by container UID
10001 in a stable location. Set MODELS to their directory. For a private
LAN lab set BIND to the worker's reserved private IPv4 address and CLIENT
to the source address that the worker sees for the dev Core host.

```sh
python3 -I workerctl.py install "$MODELS" --bind "$BIND" --client "$CLIENT"
python3 -I workerctl.py status
python3 -I workerctl.py pair
```

Use sudo for the commands if your local engine requires it. Only run a
trusted copy. Install uses the loaded image ID and mounts only recognized
graphs read-only. The worker container is named `camera-intelligence-dev`.
Status reports the process, health and restart policy. Health measures the
server loop heartbeat. Verify actual inference using HA's latency sensor.

Without either address the container uses isolated networking. For a
same-host headless test use `--network container:camera-intelligence-dev`
on disposable Core and connect to loopback. Supplying both addresses
selects Linux host networking. The worker binds only the specified IPv4
address on TCP 8443 and closes connections from other sources before TLS.
The TCP port is still reachable. Use a dedicated trusted lab network
and restrict access at the firewall. Never forward this port to the internet.
Hosts sharing a source address also share the source check.

## Evaluation mode

Append `--evaluation` to the install command for a dedicated evaluation
worker. Use a fresh pairing to advertise this capability. A previous
synthetic pairing cannot silently switch input formats. Rebuild the image
with the matching installer before installing. The normal fixture endpoint
continues to enforce its JPEG allowlist.

After [explicit consent in Core](INTEGRATION.md#camera-evaluation), Core
decodes a JPEG of at most 8 MiB, 12 megapixels and 8192 pixels per side.
It sends only tightly packed RGB bytes over pinned HTTPS to `/evaluate`.
The endpoint requires pairing and exactly three bytes per pixel at 384
square for Nano or 448 square for Small. A paired client can submit any
pixels of the selected size. The worker cannot verify camera identity or
masking. Protect the grant and opt in only for an isolated evaluation.
Keep the default installation for generated fixture tests.

## Lifecycle

Run `python3 -I workerctl.py` followed by one action.

| Action | Effect |
| --- | --- |
| `start` | Start the installed container and wait for health. |
| `stop` | Stop and keep stopped across reboots until explicitly started. |
| `restart` | Restart and wait for health, retaining the pairing. |
| `status` | Inspect local state without printing client addresses or secrets. |
| `pair` | Display a private invitation while running and unpaired. |
| `revoke` | Invalidate the pending invitation and current grant while running. |
| `remove` | Remove a stopped container and retain the state volume. |

Docker's `unless-stopped` policy restarts a running installation when
Docker starts. An unhealthy status alone does not trigger a restart.
After an install timeout check status and stop before troubleshooting.
To replace the image or change network settings, stop and remove the
container, load the verified image and repeat install. The named volume
`camera-intelligence-dev-state` preserves the certificate and grant.
Keep the previous image ID and original models for rollback. To retire the
worker, revoke before stopping, remove the container, then delete just
that volume if you intend to discard the certificate permanently.

## Pair and verify

1. Keep the console private. The invitation contains the certificate fingerprint and a single-use random code valid for five minutes. Issuing another replaces the pending code.
2. [Install in disposable Core](INTEGRATION.md#manual-installation). Select **Pair an HTTPS worker**, enter the private IPv4 endpoint reachable from Core (default port 8443) and paste the entire invitation. Select the alternating camera, Nano and one sample per second. Finish setup.
3. Check connected status and latency. Use **Configure** to switch to the fixed camera and Small. Restart the container and Core with their respective state intact and check reconnection. Switch back to Nano.
4. Remove the entry and run `python3 -I workerctl.py revoke` to invalidate the grant and pending invitation. Also revoke if setup was abandoned after exchange, the endpoint changes or credentials may have leaked. Pair again with a fresh invitation. Stop and remove disposable resources after testing.

## Limits and evidence

Protect the HA config entry and backups as secrets. Core stores a reusable credential, endpoint, pin and model list. The private state volume retains the TLS key, certificate and hashed grant for one client. Pairing uses the exact certificate digest without public CA or expiry validation. Plan manual rotation. Changing available models requires pairing again. The single-request server has bounded bodies and socket timeouts. It lacks production admission control, automated rotation and remote revocation. Keep it isolated.

A local ARM64 Docker check installed both verified models, paired once,
and read the authenticated model list after restart and again after stop
and start. The same credential returned HTTP 401 after revocation.
The stopped container was removed with the state volume retained until
separate test cleanup. This check did not reboot the host.

Earlier isolated tests used two runs with a fresh pairing each, four observations per model before restart and four per model after restarting the Docker worker and Core process. All 32 samples completed at one request per second. Replayed invitations, incorrect grants, incorrect pins and unexpected input failed. The test drove Core configuration and options flows programmatically. It did not exercise the browser, direct LAN routing, sustained throughput or detection accuracy.
