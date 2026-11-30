# NEEL OpenHands Adapter — v0.1 plan-only boundary

## Purpose
Provide a NEEL-owned adapter boundary for the vendored OpenHands Software Agent SDK without coupling NEEL Core directly to upstream APIs.

## Current implementation
- Maps a small NEEL mission record to a serializable `PreparedMission`.
- Enforces a relative workspace path and a bounded instruction size.
- Defaults to dry-run and explicitly disables provider calls, execution, and network.
- Uses only the Python standard library.
- Includes unit tests and a GitHub Actions workflow.

## Explicit non-capabilities
This version does not import or instantiate OpenHands SDK classes, call an LLM/provider, access the filesystem, run shell commands, install dependencies, access the network, apply patches, or commit changes. It is an adapter contract/prototype, not a connected agent.

## Safety and activation gates
1. Keep imported upstream source unchanged.
2. Review upstream license, dependency tree, SBOM, and advisories separately.
3. Prove a network-disabled sandbox on a compatible host before any agent execution.
4. Add a narrow tool allowlist and filesystem descriptor-safe workspace enforcement.
5. Preserve NEEL risk classification, owner approval, audit log, and workspace guard.
6. Use fake providers and deterministic tests before any real provider integration.
7. Do not enable provider credentials, Git write permissions, merge, deployment, or production access without separate explicit owner approval.

## CI
The workflow runs standard-library unit tests only. It does not install OpenHands or any third-party package and does not execute generated agent code.
