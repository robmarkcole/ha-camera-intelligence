# Camera Intelligence 0.5.0b1

This is an opt-in pilot for one registered HA camera and one paired
inference worker. Installation by repository link requires a GitHub
connection for Marketplace. The worker only needs access from Core.
The integration does not require camera credentials or a direct stream.

## Before installation

- Check Core is at least 2026.12.2. This is the tested version. Back up
  HA and confirm you can restore it. Keep backups private as they may
  contain the worker grant.
- Verify the existing camera returns current JPEG snapshots and any masks
  apply to snapshots. Confirm all users and automations with camera access
  are allowed to see this view. Keep the preview disabled if unsure.
- Follow the [worker setup](WORKER.md#install-on-linux) with the matching
  image and installer. Add `--evaluation` to **install**. Restrict the client
  to Core's private source address as seen from the worker. Do not expose
  the port publicly. A worker paired to another client needs its own
  planned cutover. Revoke its pairing before retiring it. Confirm Docker
  starts at boot and the worker reports healthy.

## Install and pair

1. After publication open **Settings → Marketplace → Add from link**.
   Paste the GitHub repository URL from this project's main page. Choose
   **Integration** if prompted. Select **0.5.0b1** explicitly in the version
   picker. Stop if it is missing. Install and restart Home Assistant.
2. Open **Settings → Devices & services → Add integration → Camera
   Intelligence**. Select **Pair an HTTPS worker**. Leave the synthetic
   demonstration settings alone.
3. On the worker run `python3 -I workerctl.py pair` with Docker permissions.
   Enter the private worker address and the entire five-minute invitation
   in HA. Protect the invitation like a password. If setup was abandoned
   after exchange, revoke the grant before requesting a new invitation.
4. Choose the existing camera, **Small 448 INT8** when installed and **1**
   snapshot per second. Check the processing box to start. Optionally
   enable the annotated preview separately. Both choices persist after
   restart. Every options submission asks for fresh consent.
5. Check the connected indicator and verify completed samples increase on
   the latency sensor. If enabled, add **Camera intelligence detections** to
   a live Picture Entity card. Check the original alongside it. Waiting
   images indicate missing or stale results. A fresh result does not
   guarantee the upstream camera has supplied a new frame.

## Privacy and stopping

The source selection is bound to its registry record. A replacement under
the same entity name cannot inherit consent. Older configurations without
that binding start paused. Reconfigure after a rename or replacement.
Changing the physical view behind an unchanged record cannot be detected.
Pause before repositioning a camera or changing its upstream settings.

The preview is an independent HA camera. Hiding a dashboard card does
not restrict access. The integration requests exclusion of per-frame and
cumulative box counts from Recorder. Live state and diagnostics still show
counts. HA can store latency, availability and other scheduling history.
Exclude the integration entities from Recorder before use if that matters.
The integration does not record images, send notifications or publish
arrival events in evaluation mode.

To pause, submit **Configure** with both boxes unchecked. To retire the
pilot remove the integration entry, revoke the worker grant, stop the
worker and uninstall the custom integration in Marketplace. Restart Core.
Keep the worker volume protected until you decide to retire its identity.
Use the pre-install backup if recovery is needed. Older builds do not
enforce these consent checks.

## Maintainer release checklist

- Review the feature branch and full history, privacy and licensing.
  Run the offline gate, development smoke test and scripted integration
  test with disconnect recovery. Review the Marketplace metadata and
  confirm the target commit contains the component and root metadata.
- After review, make the integration and repository metadata available on
  the default branch. Publish a GitHub **pre-release** tagged `0.5.0b1`
  from the reviewed commit. The manifest version must match. Use the
  repository layout directly. The manual development ZIP is unnecessary.
- Verify discovery, explicit version selection, installation and removal
  in disposable Core through Marketplace before wider use. This is a
  custom repository pilot. Catalog submission is outside this release.

The isolated test extracts the component archive, runs Core's Marketplace
metadata checks, sets up generated cameras and stubs the paired transport.
It checks consent, camera replacement, preview expiry, options, reload,
removal and simulated outage recovery. It cannot validate online discovery,
hardware performance, upstream freshness or real-world detection accuracy.
