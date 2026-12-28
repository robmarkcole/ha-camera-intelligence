# Persistent pairing in the development lab

Dev Core owns sampling, zones and event policy. The ARM64 container owns model loading and inference. Each request sends one generated JPEG over certificate-pinned HTTPS. The worker accepts only two exact synthetic 720p fixtures from pinned Core. Other encoders may produce different bytes and fail closed. The service never fetches a camera URL. No images are written by the worker.

## Build locally

Use an empty staging directory outside the checkout and an approved offline wheel directory. Use the pinned base cached locally. From the repository root in a POSIX shell, set WHEELS to the dedicated directory containing exactly the six [approved ARM64 wheels](../worker/requirements.txt).

```sh
(
  set -eu
  stage=$(mktemp -d)
  trap 'rm -rf "$stage"' EXIT
  mkdir "$stage/dev" "$stage/worker"
  cp dev/nano.py dev/worker.py dev/https_worker.py "$stage/dev/"
  cp worker/requirements.txt "$stage/worker/"
  cp "${WHEELS:?}"/*.whl "$stage/"
  docker build --network none --platform linux/arm64 -f worker/Dockerfile -t ci-dev-worker:trial "$stage"
)
```

Transfer with Docker save and load over a trusted channel if needed. Verify the image digest. Supply a read-only directory with one or both approved graphs named `model_int8.onnx` and `small_448_int8.onnx`. Startup verifies each graph against the [model pins](../dev/nano.py). Model changes load on demand.

## Pair and verify

Run only on a dedicated isolated development machine. This example keeps the port inside the worker network namespace. For a same-host headless test, start a separate disposable Core container with `--network container:inference-lab` and use the IPv4 loopback address. For separate hosts use an approved loopback transport to dev Core. For the two-host test a byte relay joined the two container loopbacks over verified SSH, with TLS terminating inside the containers. The relay is lab infrastructure and is outside the integration. No discovery or public listener is needed.

```sh
docker run -d --name inference-lab --network none --read-only \
  --cap-drop ALL --security-opt no-new-privileges --log-driver none \
  --pids-limit 96 --memory 1200m -v "${MODELS:?}:/models:ro" \
  -v inference-state:/state ci-dev-worker:trial
docker exec inference-lab python -Bs -m dev.https_worker pair
```

1. Keep the console private. The invitation contains the certificate fingerprint and a single-use random code valid for five minutes. Issuing another replaces the pending code.
2. [Install in disposable Core](INTEGRATION.md#manual-installation). Select **Pair an HTTPS worker**, enter the private IPv4 endpoint reachable from Core (default port 8443) and paste the entire invitation. Select the alternating camera, Nano and one sample per second. Finish setup.
3. Check connected status and latency. Use **Configure** to switch to the fixed camera and Small. Restart the container and Core with their respective state intact and check reconnection. Switch back to Nano.
4. Remove the entry and run `docker exec inference-lab python -Bs -m dev.https_worker revoke` to invalidate the grant and pending invitation. Also revoke if setup was abandoned after exchange, the endpoint changes or credentials may have leaked. Pair again with a fresh invitation. Stop and remove disposable resources after testing.

## Limits and evidence

Protect the HA config entry and backups as secrets. Core stores a reusable credential, endpoint, pin and model list. The private state volume retains the TLS key, certificate and hashed grant for one client. Pairing uses the exact certificate digest without public CA or expiry validation. Plan manual rotation. Changing available models requires pairing again. The single-request server has bounded bodies and socket timeouts. It lacks production admission control, automated rotation and remote revocation. Keep it isolated. A direct private network deployment would require explicit binding via `WORKER_BIND`, restricted reachability and separate security review.

Two runs used a fresh pairing each, four observations per model before restart and four per model after restarting the Docker worker and Core process. All 32 samples completed at one request per second. Replayed invitations, incorrect grants, incorrect pins and unexpected input failed. The test drove Core configuration and options flows programmatically. It did not exercise the browser, direct LAN routing, sustained throughput or detection accuracy.
