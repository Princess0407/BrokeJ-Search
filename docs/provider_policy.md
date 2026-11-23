# Provider policy

Status: Cairn P0 architecture freeze
Last reviewed: 2026-11-22

## Overview

This document defines Cairn's inference operating modes, provider selection rules, privacy requirements, and safe-failure behaviour. See [ADR-003](decisions/ADR-003.md) for the full rationale.

## Operating modes

### No-LLM mode (default)

No inference provider is configured or used. Core functionality — discovery, evaluation, and resume tailoring plan generation — works without any LLM. Future capabilities (application packet preparation, manual review workflow, application tracking — planned for P6/P7) are also designed to work without an LLM; they are not yet implemented. This is the default state after installation.

### Local-LLM mode

The user explicitly configures a local OpenAI-compatible inference endpoint. Examples of adapters that expose such an endpoint: Ollama, vLLM, LM Studio.

Configuration:
```
CAIRN_LLM_LOCAL_BASE_URL=http://localhost:11434/v1
CAIRN_LLM_LOCAL_MODEL=<model-name>
```
(These environment variable names are planned for P4; exact names will be determined when the LLM module is implemented.)

No candidate data is sent to a remote host in Local-LLM mode.

**Locality validation**: the LLM router must check that the configured endpoint resolves to a loopback address or private RFC 1918 range. If the URL appears to be a remote host, the router must warn the user before proceeding. The user may override this warning, but it may not be suppressed by configuration. See [ADR-003](decisions/ADR-003.md).

**RFC 1918 disclosure**: an RFC 1918 address (e.g., `192.168.x.x`, `10.x.x.x`) may be a different machine on the local network. In that case, candidate data is transmitted over the LAN and leaves the workstation. The locality-validation warning does not trigger for RFC 1918 addresses; this limitation must be disclosed to users who configure a non-loopback endpoint.

### Remote-LLM mode

**Disabled by default.**

Requirements before enabling:
1. User explicitly opts in per provider.
2. Provider privacy disclosure is shown and acknowledged before the first request.
3. User supplies their own API key. No shared or pooled keys.
4. Data minimisation: PII fields (contact details, raw resume text) are redacted from prompts where the task does not require them.
5. Attribution: every LLM-generated output stored in the database includes the provider name and model used.

## Provider set (initial scope)

**No LLM provider is currently implemented.** All inference support is planned for P4. The LLM module does not exist in the M1–M5 codebase.

| Provider | Type | Status |
|---|---|---|
| Generic OpenAI-compatible local endpoint | Local | Planned (P4) |
| One or two hosted providers (to be verified) | Remote | Planned (P4) |

Additional providers will be added when their APIs and privacy policies have been reviewed and tested. This document will be updated at that time.

Prescribing seven SDK implementations before any are tested is counter-productive. The LLM router must be designed to add providers without breaking the consent gate.

## Consent rules

1. No remote inference call may be made without explicit per-provider consent.
2. Consent must be per-provider, not a blanket "enable LLM" toggle.
3. The privacy disclosure shown at consent time must name: the provider, the data categories that may be transmitted, and a link to the provider's privacy policy at the time of configuration.
4. Consent is revocable. Revoking consent must disable the provider immediately.

## Capability-aware dispatch

The LLM router must check model availability before dispatching. If the configured model is unavailable:
1. Surface the error to the user.
2. Fall back to the No-LLM code path where one exists.
3. Do not silently produce degraded output attributed to the failed provider.
4. Do not silently fall back to a provider with a materially different privacy policy.

## Rate limits and quotas

- Rate limits and quotas are provider-specific and change over time. No hardcoded quota values or free-tier guarantees will be built into the application.
- When a provider returns a 429 or quota error, the error is surfaced to the user. The request is not silently retried against a different provider.
- Usage attribution is stored with the generated output so the user can track consumption.

## Secret handling

- API keys must not be stored in `.env` files committed to the repository.
- API keys must not appear in logs, stack traces, or error messages.
- For persistent use: store in the platform keyring (Linux `libsecret`, macOS Keychain, Windows Credential Manager).
- In headless environments: use environment variables. A `0o600`-restricted local secrets file (e.g., `.env`) is acceptable as a documented fallback. This is less secure than a keyring; document the limitation.
- **Prohibited**: writing credentials to files with world-readable permissions (`0o644` or looser). The prohibition on "unprotected plaintext files" means world-accessible files; a `0o600` local file is acceptable for headless development. See [ADR-003](decisions/ADR-003.md) for the full credential-handling rules.

## Safe failure

When all configured providers are unavailable:
1. Cairn continues to function in No-LLM mode for all features that have a deterministic code path.
2. Features that require inference (if any) show a clear error message, not a silent empty result.
3. No data is lost due to a provider failure.

## Future providers

Before adding a new remote provider:
1. Review the provider's current terms of service and privacy policy.
2. Document the data categories that will be transmitted.
3. Implement the consent gate for that specific provider.
4. Add at least one integration test that validates the consent check is enforced.
5. Update this document with the provider's current policy URL and review date.
