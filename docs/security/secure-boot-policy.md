# Secure-boot policy and evidence boundary

## Current board declarations

The current firmware targets do **not** claim verified hardware secure boot:

| Board profile | Declared status | Evidence |
|---|---|---|
| ESP32-S3-DevKitC-1 | Unverified | None |
| nRF52840 Dongle (PCA10059) | Unverified | None |
| RP2040 Pico | Unsupported | None |
| STM32U585CI compile-only profile | Unverified | None |
| NUCLEO-H753ZI / STM32H753ZIT6 | Unverified | None |
| STM32WL55JC compile-only profile | Unverified | None |

The machine-readable inventory is `firmware/boot/board-capabilities.json`. The BSP contract also carries the declaration in `SecureBootDescriptor`. The RP2040 declaration is specifically about an immutable hardware secure-boot root; its existing signed-update checks do not change that status.

## Verification contract

A boot decision is accepted only when all of the following hold:

1. The selected BSP reports `SUPPORTED` with target-runtime or physical-HIL evidence, an exact bootloader identity, an external trust-anchor reference, and rollback protection.
2. The signed OTA manifest matches the board, profile, MCU, bootloader, driver-set digest, and minimum firmware version.
3. The artifact bytes match the manifest SHA-256 digest and the manifest's Ed25519 signature verifies using the external trust anchor.
4. The release evidence identifies the exact protected workflow `firmware-matrix.yml@refs/heads/main`, a non-zero workflow run, source commit, artifact digest, provenance digest, and Sigstore bundle digest.
5. The injected `SecureBootVerifier` validates the actual signature and provenance material. Metadata fields or caller-supplied booleans are not proof.
6. The firmware version is newer than the installed version and not below the policy minimum.

Any failure produces `BootDecision::RecoveryRequired`; it never falls back to executing an unverified image.

## Trust-anchor custody

The policy stores only an external public-key reference, such as a PKCS#11, HSM, KMS, or secure-element URI. Private keys, key bytes, tokens, and repository secrets are not accepted as policy values. The URI must contain a non-empty, whitespace-free object or endpoint after its scheme; bare scheme prefixes are invalid. A target verifier is responsible for resolving the reference through the board's provisioned trust mechanism.

The protected release workflow is:

`https://github.com/mojtaba-arvin/health-monitoring-helmet/.github/workflows/firmware-matrix.yml@refs/heads/main`

The firmware OTA manifest remains Ed25519-signed. The protected workflow's Sigstore signature bundle and build provenance are an additional release-origin check; neither replaces the other.

## Evidence boundary

Host tests and Renode/emulator tests prove deterministic software-policy behavior only. They do not prove OTP/eFuse programming, immutable ROM enforcement, secure-element provisioning, measured boot, anti-rollback fuses, physical recovery, or certification. No current board is promoted to `SUPPORTED` until exact-target runtime evidence and the external trust-anchor/rollback path are independently demonstrated.

The secure-boot policy gates execution and reuses the existing OTA manifest contract. It does not create a second OTA update or rollback state machine.
