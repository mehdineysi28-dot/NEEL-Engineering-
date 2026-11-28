# Secure file storage MVP

- Uploaded PDF/JPEG/PNG/WEBP content is sniffed by magic bytes; client MIME and extension are not trusted.
- Files receive random opaque names, are stored outside the web root with restrictive permissions, and metadata is owner-scoped in SQLite.
- Every new upload is marked `quarantined`. It is not automatically sent to a model or treated as safe.
- Downloads are owner-authorized and should be served as attachments with `application/octet-stream` and `X-Content-Type-Options: nosniff`.
- Deletion is owner-scoped.
- Size cap: 20 MiB per file.

## Important limitations
This is quarantine storage, not malware scanning or safe document parsing. Before model analysis, integrate an isolated scanner/parser, CPU/memory/time limits, decompression-bomb protections, PDF active-content policy and audit/consent. Do not execute or render untrusted server-side files.
