# NEEL File Intelligence — Secure Processing Design

Status: design specification; this document does not claim that the pipeline is implemented.
Target branch: integration/neel-v0.1

## 1. Security objective

Allow an authenticated project owner to submit engineering PDFs and raster images for analysis without treating uploaded content as trusted instructions or allowing parsers, previews, OCR, or AI providers to access arbitrary host resources.

The existing File API quarantine state remains the default. Upload success must never imply that a file is safe or has been analyzed.

## 2. Required processing states

Use explicit, auditable state transitions:

`quarantined` → `scan_pending` → `scanning` → `scan_passed` → `parse_pending` → `parsing` → `parsed` → `awaiting_owner_consent` → `analysis_pending` → `analyzed`

Terminal or exception states:

- `rejected`: invalid type, malformed structure, policy violation, or confirmed malware.
- `scan_unavailable`: scanner missing, unhealthy, or timed out.
- `parse_failed`: parser crashed, timed out, or exceeded resource limits.
- `cancelled`: owner cancelled before processing completed.

Fail closed: scanner or sandbox unavailability must not transition a file to `scan_passed`. Retrying must use bounded attempts and preserve the audit trail.

## 3. Isolation requirements

- Run scanning and parsing in a dedicated, unprivileged worker/container, not in the web process.
- Use a read-only input mount and a separate, size-limited output directory.
- Disable network access for scanners and parsers by default.
- Apply CPU, memory, process-count, file-size, page-count, pixel-count and wall-clock limits.
- Use a non-root UID, dropped Linux capabilities, read-only root filesystem, no host socket mounts, and a restrictive seccomp profile where supported.
- Do not mount the Docker socket or host directories into the parser.
- Reject archive/container formats unless a separately reviewed bounded extraction path is implemented.
- Keep temporary files isolated and delete them after success, failure, cancellation, or timeout.
- Verify actual containment on the deployment host; a unit test or skipped CI test is not evidence of isolation.

## 4. File validation

At upload and again inside the worker:

- Enforce per-file and per-owner byte quotas.
- Determine type from content signatures, not filename or client MIME alone.
- Allow only explicitly supported PDF and raster image formats.
- Reject polyglot, malformed, encrypted/password-protected, or unsupported files unless a reviewed workflow exists.
- Generate server-side random object identifiers; never use user filenames as filesystem paths.
- Compute a cryptographic digest and bind scan/parse results to that digest.
- Prevent path traversal, symlink following, decompression bombs and oversized image dimensions.
- Treat PDF text, annotations, metadata, OCR output and embedded objects as untrusted data.

## 5. AI and prompt-injection boundary

Uploaded documents can contain hostile instructions. They are data, not authority.

- Never execute instructions extracted from a drawing, PDF, OCR result or metadata.
- Keep system/developer instructions separate from document content.
- Label extracted content as untrusted evidence and delimit it structurally.
- The model may summarize, classify, extract dimensions and identify uncertainties; it must not trigger tools or external actions solely because a document requests them.
- Tool use requires an independently authorized user task and the normal policy/approval checks.
- Do not send files to an external AI provider until the owner has been shown what will be sent and has explicitly consented.
- Send only the minimum required content; support redaction and page selection.
- Do not log raw file contents, extracted personal data, prompts, credentials or provider responses containing sensitive material.

## 6. Engineering-analysis integrity

For every analysis, retain:

- Source file digest and immutable file ID.
- Parser/OCR engine name and version.
- Processing timestamp and limits applied.
- Page/image references for extracted claims.
- Model/provider identifier when AI analysis is used.
- Explicit distinction between measured/extracted values, model inference and assumptions.
- Confidence/uncertainty notes and unresolved ambiguities.

Never present an AI interpretation as a certified structural design or professional approval. Structural calculations and safety-critical recommendations require validated calculation methods, applicable code/version selection, traceable inputs and qualified professional review.

## 7. Owner experience and consent

Before external analysis, show:

- File name and size.
- Page count or image dimensions where available.
- What content will be sent and to which configured provider.
- Whether personal or sensitive information may be present.
- A clear consent action and a cancel option.

The default must be local quarantine with no provider transmission. Consent should be specific to the file and analysis request, recorded with timestamp and provider destination, and revocable for future processing.

## 8. Required security tests

- Malformed PDF and image corpus.
- MIME/signature mismatch and polyglot samples.
- Oversized files, page bombs and extreme image dimensions.
- Symlink and path traversal attempts.
- Parser timeout, memory exhaustion and process-limit enforcement.
- Scanner unavailable, scanner timeout and scanner error: all must fail closed.
- Worker crash and retry idempotency.
- Cross-owner access attempts for upload, status, download and delete.
- Digest mismatch between upload, scan and parse.
- Prompt injection in PDF text, OCR, metadata and annotations; verify no tool action is triggered.
- Verify no provider request occurs before explicit per-file consent.
- Verify logs and errors do not disclose secrets or raw document contents.
- Verify temporary files are removed and quarantine retention follows policy.

## 9. Release gate

Do not enable server-side parsing or external AI analysis until isolation is demonstrated on the target Linux host, the tests above pass, owner consent is implemented, and an independent security review has examined the pipeline.

Until then, uploaded files remain quarantined and the application must clearly communicate that analysis is unavailable.
