# NEEL authenticated Chat API

This module implements a single-owner, same-origin WSGI chat API. It is not a public multi-tenant identity system.

## Environment configuration
- `NEEL_OWNER_USERNAME`: owner login name.
- `NEEL_OWNER_PASSWORD_PBKDF2`: password verifier in `salt_hex$digest_hex` format.
- `NEEL_PUBLIC_ORIGIN`: exact HTTPS origin, e.g. `https://neel.example.test`, no trailing slash.
- Provider variables: see `NEEL_MODEL_PROVIDER.md`.
- Use a private, permission-restricted persistent path for the SQLite database.

Generate a password verifier offline:
```bash
python -c 'from getpass import getpass; from neel_core.chat_api import hash_password; print(hash_password(getpass("New password: ")))'
```
Keep the generated verifier in a server secret manager. The plaintext password is never stored.

## Routes
- `POST /api/v1/login` — JSON username/password; exact Origin required; issues Secure, HttpOnly, SameSite=Strict `__Host-neel_session` cookie and a CSRF token.
- `GET /api/v1/session` — validates session and rotates/returns CSRF token.
- `POST /api/v1/chat` — requires valid session, exact Origin, CSRF header, and rate-limit allowance. JSON body: `{"message":"...","conversation_id":null}`.
- `POST /api/v1/logout` — requires session, exact Origin and CSRF; revokes session and clears cookie.

## Security scope and limitations
- Password verifier uses PBKDF2-HMAC-SHA256 (310k rounds); login attempts limited to 5 per IP hash per 15 minutes.
- Sessions are random opaque tokens stored hashed server-side, expire after 12 hours and are revocable.
- Chat is limited to 20 requests/minute/session; messages max 8000 chars; body max 16 KiB.
- Conversations and messages are stored server-side and owner-scoped. Recent context is bounded.
- Provider key remains server-side. No CORS is enabled. Deploy only behind TLS and a trusted reverse proxy.
- This is a single-owner MVP, not suitable as a multi-user identity system without per-user accounts, recovery, MFA, audit/retention policy, stronger operational rate limiting, and independent review.
- Configure trusted proxy headers carefully; never trust client-supplied forwarded IP headers.
- File upload, secure file processing, attachment scanning, and ChatGPT-to-NEEL bridge integration are not implemented by this module.
- Add monitoring, encrypted backups, restore drills, secret rotation, lockout alerts and independent security review before public exposure.
