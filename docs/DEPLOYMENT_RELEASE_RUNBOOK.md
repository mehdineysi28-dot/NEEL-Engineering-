# NEEL v0.1 — Deployment and Release Runbook

Status: preparation document; not evidence of a live deployment.
Target branch: integration/neel-v0.1

## 1. Release gates

Do not expose NEEL to the public internet until all gates below are recorded as passed:

- [ ] A supported Linux host is provisioned and patched.
- [ ] DNS points the chosen hostname to the host; ports 80/443 are reachable.
- [ ] Firewall exposes only 80/443 publicly; the WSGI application and Bridge ports are private/loopback only.
- [ ] Production secrets are generated on the host or in a secret manager. Never commit them or paste them into issues/logs.
- [ ] A unique owner credential is provisioned through a documented one-time bootstrap path; no default password is allowed.
- [ ] TLS is valid and HTTP redirects to HTTPS.
- [ ] Chat provider is configured with an HTTPS endpoint, bounded timeout, token/cost quota and a revocable API key.
- [ ] Database and file storage use persistent, permission-restricted volumes.
- [ ] Backup and restore have both been tested.
- [ ] Android acceptance tests and security smoke tests pass.
- [ ] Sandbox containment is verified on a compatible Linux host; a skipped test is not a pass.
- [ ] Rollback procedure and operator contact are documented.

## 2. Secrets and configuration

Use a host-level secret manager or root-readable environment file outside the repository. Set restrictive permissions (for example, directory 0700 and secret file 0600). Values below are names only; never put real values in this document:

- OWNER_USERNAME
- OWNER_PASSWORD_HASH (use the project's supported password provisioning flow; do not invent a hash format)
- SESSION_SIGNING_SECRET
- BRIDGE_HMAC_SECRET
- PROVIDER_API_KEY
- PROVIDER_BASE_URL (HTTPS only)
- ALLOWED_ORIGIN (exact HTTPS origin)

Generate independent random secrets for each purpose. Do not reuse the provider key as a session or HMAC secret. Rotate and revoke credentials after suspected exposure.

## 3. Network boundary

- Publish only the reverse proxy's HTTP/HTTPS ports.
- Bind the application server to a private container network or loopback.
- Do not publish Bridge routes or the Bridge listener directly.
- Restrict administrative SSH to trusted source addresses and key-based authentication.
- Configure proxy request-size limits, header limits, timeouts and per-IP rate limits in addition to application per-owner quotas.
- Set exact allowed origins; do not use wildcard CORS with credentials.
- Confirm health endpoints do not reveal configuration, secrets, stack traces or personal data.

## 4. Persistent data and backups

Identify the actual Compose volume names and mount points before operating the service. Back up, at minimum:

- SQLite databases (use a consistent SQLite backup method; do not copy a live database file blindly).
- Private uploaded-file storage and quarantine metadata.
- Required deployment configuration, excluding secrets unless the backup is encrypted.

Encrypt backups with an independently managed age identity, restrict access, define retention, and test a restore into an isolated environment before release. A successful backup command without a restore test is not an accepted backup.

### Consistent encrypted backup

Install Python 3.12 and the `age` utility on the host. Generate an age identity once and store its private identity file offline with restrictive permissions:

```bash
age-keygen -o /secure/neel-backup-identity.txt
chmod 600 /secure/neel-backup-identity.txt
age-keygen -y /secure/neel-backup-identity.txt
```

The last command prints the public recipient. Store that public value in the operator's secret manager as `NEEL_BACKUP_RECIPIENT`; do not store the private identity in the repository or on the same backup destination.

Find the actual host mount points from the running containers, then run the repository backup module from the checked-out release source:

```bash
STATE_VOLUME="$(docker inspect --format '{{range .Mounts}}{{if eq .Destination \"/var/lib/neel\"}}{{.Source}}{{end}}{{end}}' "$(docker compose ps -q neel)")"
QUEUE_VOLUME="$(docker inspect --format '{{range .Mounts}}{{if eq .Destination \"/var/lib/neel/queue\"}}{{.Source}}{{end}}{{end}}' "$(docker compose ps -q worker)")"
PYTHONPATH=src python3 -m neel_core.backup backup \
  --state-dir "$STATE_VOLUME" \
  --queue-dir "$QUEUE_VOLUME" \
  --output-dir /mnt/encrypted-neel-backups \
  --recipient "$NEEL_BACKUP_RECIPIENT"
```

The module uses SQLite's online backup API for the Bridge, approval nonce, chat, project, file metadata and Worker queue databases. It also includes the private file objects, the active audit log and up to five rotated audit segments, writes a SHA-256 manifest, then encrypts the archive with age. Audit rotation defaults to 10 MiB with five retained segments; it bounds local growth but does not provide tamper-proof off-host retention. The output directory should be a separate encrypted/off-host destination with restricted permissions. The backup does not include Caddy TLS certificate volumes or the host's secret files; document and protect those separately.

### Restore rehearsal (non-destructive)

Decrypt and validate into a new, empty staging directory. This command never overwrites live volumes:

```bash
PYTHONPATH=src python3 -m neel_core.backup restore /mnt/encrypted-neel-backups/neel-YYYYMMDDTHHMMSSffffffZ.tar.gz.age \
  --identity-file /secure/neel-backup-identity.txt \
  --staging-dir /mnt/restore-drills/neel-staging
```

The restore tool verifies every manifest hash and runs SQLite `PRAGMA quick_check` on each database. Only after a successful isolated restore rehearsal should an operator schedule downtime, stop services, preserve the current volumes, and manually copy validated staging data into the corresponding volume mount points. Never point the restore command at a live data directory.

Run the backup on a host scheduler (for example, systemd timer or cron), retain multiple generations, periodically copy encrypted archives off-host, and perform a restore drill at least quarterly and after schema migrations.

## 5. Preflight and smoke tests

After deployment to a private staging host:

1. Validate Compose configuration and image build.
2. Confirm containers run as non-root where designed.
3. Confirm only the reverse proxy publishes public ports.
4. Verify valid TLS, HTTPS redirect, security headers and exact origin policy.
5. Verify unauthenticated API requests are rejected.
6. Verify login, session rotation, CSRF, logout and expired-session rejection.
7. Verify a chat request reaches the configured provider and returns a sanitized response; test timeout, quota and provider failure.
8. Verify conversation ownership with a negative cross-owner test.
9. Upload an allowed test PDF/image; confirm it remains quarantined and is not sent to a provider without explicit consent and a supported scanning/processing path.
10. Verify oversize, malformed, MIME-mismatched and unauthorized file requests are rejected.
11. Verify Bridge cannot be reached from the public network and HMAC replay/stale requests fail.
12. Run Worker concurrency, crash/restart and fencing tests.
13. Keep `NEEL_ENABLE_SANDBOX_PYTHON=0` and `NEEL_REQUIRE_BUBBLEWRAP=0` until host validation is complete. Run Bubblewrap/seccomp/cgroups containment tests on the actual host; only then set both flags to `1`. Worker startup must pass `BubblewrapSandbox.verify_runtime()` before it registers the Python handler. If required controls are unavailable, keep untrusted execution disabled (fail closed).
14. Install the PWA on Android Chrome over HTTPS; test cold start, offline shell, IndexedDB persistence, upload, chat, microphone permission and text fallback.

Record timestamp, commit SHA, host OS/kernel, test results and operator for every staging run. Redact secrets and personal data.

## 6. Release, monitoring and rollback

- Deploy an immutable image identified by commit SHA; do not deploy an unpinned `latest` tag.
- Keep the previous known-good image and database backup available.
- Monitor process health, disk space, queue age, provider failures, latency, rate-limit events and unexpected restarts. Avoid logging message bodies, tokens, file contents or credentials.
- Define alert thresholds and an incident procedure for leaked credentials, unauthorized access, data loss and runaway provider cost.
- On failed smoke tests: stop rollout, restrict access to staging, preserve sanitized logs, restore the previous image and recover data only through the tested restore procedure.
- Do not merge the integration PR or mark the release production-ready solely because CI passes.

## 7. Android acceptance record

For each supported Android/browser combination, record:

- Device model and Android version
- Browser name/version
- Installed PWA version/commit
- Login/logout and session-expiry result
- Chat round-trip and provider error handling
- PDF/image upload and quarantine behavior
- Offline shell and local-data persistence
- Voice permission and text fallback
- Any accessibility, RTL or layout defects

## 8. Current known blockers

At the time this runbook was added, the integration PR describes these as not yet operationally verified: live provider round-trip, public HTTPS deployment, real Android acceptance, production secret provisioning, backup/restore, independent security review, and host-level sandbox containment. Keep these blockers visible until evidence is attached to the release record.
