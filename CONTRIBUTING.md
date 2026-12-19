# Contributing

Human and agent-assisted contributions are welcome. A human submitter must understand, review and test every line, verify all claims and disclose assistance accurately in the PR. Agents should follow [AGENTS.md](AGENTS.md). Maintainership includes final decisions about scope, licenses, privacy and releases.

## Pick a change

**Open for contributions** · small documentation fixes, regression tests, synthetic scenarios and focused fixes within existing boundaries.

**Coordinate first** · architecture, new dependencies or models, wire and event contracts, configuration, CI permissions, privacy or licensing changes, persistence, hardware labs, external services and releases. Agree on acceptance evidence before a large implementation. Use the [roadmap](ROADMAP.md) and [component review](docs/COMPONENTS.md).

## Local workflow

1. Check applicable contribution, governance, AI and PR policies. Read the [privacy rules](SECURITY.md) before cloning or sharing any material. Use a full clone and a branch such as `feat/synthetic-replay`. Keep personal identifiers out of branch names.
2. Review `.githooks`, `tools/setup.py` and `tools/privacy.py`. Run `python3 tools/setup.py` once in a trusted clone. It sets a shared non-contact identity, disables commit signing and selects project hooks in local Git config only. This replaces any existing local hook path. Do not run hooks or checkout unreviewed changes in a trusted clone.
3. Write the failing case, implement the smallest change and update documentation. Run `python3 -I tools/check.py` and, when relevant, the [dev HA test](README.md#try-the-dev-ha-loop).
4. Review staged content and metadata locally. Stage only intended paths. Use a short impersonal commit subject. Push a feature branch after the checks pass. Never post unfiltered output.
5. Use the [PR template](.github/PULL_REQUEST_TEMPLATE.md). Report commands, counts, regression coverage and any skipped checks. No screenshots or attachments. Wait for review.

## Maintainer review

Review the difference from the base branch, tests, failure modes and license impact. Inspect changes to automation before running untrusted code. GitHub-generated edit, squash, merge and signing metadata can include account identities. Preserve the reviewed anonymous commits with a controlled fast-forward after approval, or validate a locally prepared merge through the same checks. Recheck the resulting tree and history before publishing. This project identity is unrelated to account authentication.

The workflow runs on pushes and PR heads with full history. It does not enforce GitHub branch settings or protect data already pushed. A reviewer should require passing checks and independent review before landing changes.
