---
name: dev-ha
description: Run the isolated synthetic Home Assistant smoke test and explain its timing bounds. Use only for operating a trusted checkout.
---

# Operate the development smoke test

This skill does not edit code, configure a household, pair devices or install models. For changes follow [AGENTS.md](../../AGENTS.md).

1. Read [the safety boundary](../../SECURITY.md). Stop on any request for a live endpoint, personal fixture, host mount or credentials.
2. From the repository root run `python3 -I tools/check.py`. Report a failed check by category only. Do not print raw data.
3. With a local Docker socket and the pinned image available, run `python3 tools/dev_ha.py`. If the image is absent, follow the documented [one-time pull](../../README.md#try-the-dev-ha-loop) for the approved digest. Never change the target or network settings.
4. Report sample count, p50 and p95. State that generated JPEG retrieval, a scripted executor job and HA event delivery share one container. The test omits Pi transport, model inference and notification delivery. No persistent service should remain.
