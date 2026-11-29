# NEEL Iran Access Browser — Connection Engine Design

## Decision

The browser must stop treating a localhost HTTP proxy as its primary transport. The current Orbot/WebView proxy switch is only an optional, best-effort path and does not provide a reliable multi-protocol engine.

The selected integration direction is **sing-box/libbox behind Android VpnService**, with the Persian NEEL UI kept independent from the transport implementation. This is the same general architecture used by established open-source Android clients such as Hiddify and other sing-box clients.

## Target architecture

```
Persian NEEL Browser UI
        |
ConnectionManager (state machine + diagnostics)
        |
VpnEngine interface
        |
SingBoxEngine (libbox adapter)
        |
Android VpnService / TUN
        |
Selected remote endpoint / profile
```

The browser's WebView and, optionally, other apps selected by the user will route through Android's VPN interface only while the user has explicitly enabled the tunnel. Android's system VPN consent dialog must be shown; no silent activation.

## Transport families to support through imported profiles

- VLESS with TLS/REALITY (where supported by the selected core version)
- Hysteria2 / QUIC (where UDP is available)
- Shadowsocks
- Trojan
- WireGuard
- Tor/Orbot as a separate optional fallback, not falsely reported as connected merely because a proxy setting was applied

The app will not invent server addresses, credentials, subscription URLs, or claim that a protocol works on a carrier without a real connection test. It is a client: a usable remote endpoint/profile is required for server-based transports.

## Automatic route selection

1. Validate and parse imported profiles locally.
2. Run bounded connectivity probes against the configured endpoints.
3. Rank successful candidates by handshake success, latency, and recent failure history.
4. Attempt the best candidate.
5. On a confirmed transport failure, move to the next eligible candidate with bounded retries and backoff.
6. Show truthful states: disconnected, permission required, connecting, connected, degraded, failed.
7. Keep diagnostics local and redact credentials, UUIDs, subscription URLs, and private addresses from logs.

Do not claim a route is connected based only on DNS success, a configured proxy, or an Android VPN consent result. Verify a real HTTPS request through the tunnel.

## Security requirements

- Use upstream sing-box/libbox binaries and APIs; do not implement cryptography or protocol handshakes ourselves.
- Pin dependency versions and verify release checksums before shipping.
- Keep profile secrets in Android Keystore-backed encrypted storage where feasible.
- Never disable TLS certificate validation.
- Never expose a local unauthenticated proxy listener to the LAN.
- Require explicit user action before starting/stopping the Android VPN.
- Provide a clear stop/disconnect control and a foreground-service notification.
- Do not upload browsing history or profile data to NEEL servers.
- Respect upstream GPL-3.0 licensing and preserve required notices if libbox is linked.

## Implementation phases

### Phase 1 — Core integration proof
- Add Android VpnService declaration and consent flow.
- Add a small VpnEngine interface and ConnectionManager state machine.
- Integrate a pinned libbox Android artifact using the upstream-supported method.
- Build a minimal test configuration only; do not ship fabricated server credentials.
- CI must compile and run unit tests.

### Phase 2 — Profile handling
- Import supported share links and sing-box JSON from paste/file/QR.
- Validate before saving; mask secrets in UI and logs.
- Store profiles locally with encryption.

### Phase 3 — Failover and diagnostics
- Test candidate endpoints with bounded timeouts.
- Add per-network observations for Wi-Fi and mobile data.
- Add retry/backoff and clear failure explanations.
- Do not promise carrier-specific success until tested on that carrier and region.

### Phase 4 — Browser integration
- Route WebView traffic through the Android VPN tunnel.
- Enable JavaScript only for normal web compatibility; keep file access disabled and SSL errors fatal.
- Add Persian status, data usage, and a visible emergency disconnect control.

## Acceptance criteria before an APK is called usable

- GitHub Actions build succeeds from a clean checkout.
- Unit tests cover profile parsing, redaction, state transitions, retry bounds, and failover.
- APK installs on the target Android device.
- Android VPN permission flow works.
- A real HTTPS request succeeds through a user-supplied test profile.
- Switching between Wi-Fi and mobile data is tested.
- Failed connections are reported honestly; no fake "connected" status.
- No merge, release, signing, or deployment occurs without explicit approval.

## Current status

This document records the architecture decision only. The existing WebView/Orbot prototype is not yet a sing-box VPN client, no server profile is bundled, and no APK has been verified on a physical device.
