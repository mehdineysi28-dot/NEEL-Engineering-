# NEEL dedicated Linux sandbox runner

This runbook prepares a **dedicated, disposable Linux VM** for the strict Bubblewrap integration test. It does not enable OpenHands execution.

## Why this runner is required

The GitHub-hosted runner used by the regular CI currently rejects the unprivileged user namespace needed by Bubblewrap. The strict test therefore fails closed. Do not weaken the test or turn the failure back into a skip.

## Required host

- A dedicated disposable Linux VM (x86_64), not a developer workstation and not the production host.
- A supported kernel and distribution with unprivileged user namespaces enabled.
- A non-root GitHub Actions runner service account.
- Bubblewrap (bwrap), util-linux (prlimit), Python 3.11+, pip and the project test dependencies.
- A preloaded offline wheelhouse at /opt/neel-wheelhouse; include setuptools >=77, wheel, pypdf >=5 and <7, plus a README.txt describing exact pinned versions and provenance.
- No production credentials, deployment secrets, personal files, SSH keys, Docker socket, or access to NEEL production data.

## Host preparation

1. Create a fresh VM snapshot and a dedicated low-privilege account for the runner.
2. Install Bubblewrap and util-linux from the distribution's trusted package repository. Verify bwrap --version and prlimit --version.
3. Configure the kernel/distribution to permit unprivileged user namespaces according to the distribution's security guidance. Do not disable other host security controls to make the test pass.
4. Verify the runner account is not root and can create a user namespace. The actual Bubblewrap integration test is the final authority; a successful unshare probe alone is not proof.
5. Preload and verify the offline Python wheelhouse. The workflow installs from this directory only and does not contact PyPI.
6. Register the runner with GitHub using the labels self-hosted, linux, x64, and neel-sandbox. Prefer an ephemeral runner that is destroyed/re-imaged after the job.
7. Keep this runner restricted to this repository and trusted maintainers. Do not run untrusted fork PR code on it. The workflow is manual-only and refuses any ref other than feature/neel-openhands-adapter-v0.1.

## Network and permissions

The job has only contents: read, checkout credentials are not persisted, and no repository secrets are referenced. The host needs narrowly scoped connectivity for the GitHub Actions runner and repository checkout. The Bubblewrap child namespace must have no network route; the test asserts this. Do not expose host services to the sandbox.

## Run the verification

After the runner is registered and online, open the repository's Actions tab, select **NEEL Strict Sandbox Verification (Dedicated Runner)**, choose branch feature/neel-openhands-adapter-v0.1, and run the workflow manually.

A successful run must show the real Bubblewrap test passing, including:
- execution of the fixed allowlisted binary,
- no default route in the sandbox network namespace,
- inability to see a host-only secret file.

Any missing prerequisite or namespace failure must remain a failed run. Do not change NEEL_SANDBOX_STRICT=1 or convert this failure to a skip.

## Current limitation

This repository change only adds the guarded workflow and runbook. It does not provision a VM or register a runner. The sandbox is not considered proven until the manual workflow completes successfully on the dedicated host. OpenHands SDK execution remains disabled until a separate security review and owner approval.
