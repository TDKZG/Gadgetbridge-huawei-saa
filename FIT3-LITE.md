# Fit 3 Lite — experimental development

This branch is based on [Huawei SAA v0.4](https://github.com/SyriusM/Gadgetbridge-huawei-saa/tree/bbee6dbbc64717b4302a90092217c5e14d028d2c). Gadgetbridge is AGPLv3; existing license and notices remain in effect. Watch Fit 3 live sensor support is unverified.

## Build
The workflow checks out the pinned upstream commit, applies scripts/prepare_lite.py, builds a non-debug release and checks the final APK manifest against a restrictive allowlist. It verifies the unsigned APK, signs it with the owner's persistent key, checks the signer certificate against the pinned fingerprint, then verifies the signed manifest again. The build job has read-only permissions; separate cleanup jobs use the built-in token with Actions write permission only. The source patch and manifest are included as audit artifacts. The complete corresponding source is the pinned upstream commit plus the patch and build instructions in this branch.

## Storage and build policy (approved)
- Manual dispatch only; no build on push, no scheduled build, no persistent GitHub Gradle cache.
- Standard GitHub-hosted Ubuntu runner, 30-minute build timeout, one active workflow at a time (pending manual requests can be superseded).
- Retain the newest successfully built, signed, verified and uploaded APK for up to 90 days. Only after confirming the new signed artifact, delete older artifacts named fit3-lite-signed or fit3-lite-unsigned from this branch. Failed builds leave previous APKs untouched. If cleanup fails, duplicates may remain until a subsequent successful run.
- Retain only the newest audit artifact, up to 3 days. Delete older Fit 3 audits only after confirming the replacement upload. Repository retention must allow 90 days.
- On each manual run, delete only completed Fit 3 workflow logs older than 7 days, not the runs, APKs or other workflows. If no build runs, GitHub's repository-wide retention applies instead (up to 90 days). Strict seven-day expiry is not guaranteed by this manual-only policy.
- Keep source history. Do not use paid runners or store release APKs in Git.
- To make manual dispatch available, set fit3-lite as default branch in repository settings (original upstream branch remains intact). Enable Actions only after reviewing inherited workflows; disable any unrelated workflows if present.
- No persistent build cache, duplicate unsigned upload or signing key artifact. The temporary signing directory is removed at the end of the signing step; hosted runner storage is ephemeral.

## Signing setup (owner only)
On a trusted Windows PC, install/use JDK (keytool) and GitHub CLI (gh). Sign in to GitHub as TDKZG, then review and run scripts/setup-signing-windows.ps1 locally. It creates or reuses the owner's password-protected PKCS12 key at %USERPROFILE%\.fit3-lite-signing\fit3-lite.p12, sets two encrypted Actions repository secrets and a public certificate fingerprint repository variable:
- FIT3_KEYSTORE_B64 (secret)
- FIT3_KEYSTORE_PASSWORD (secret)
- FIT3_CERT_SHA256 (variable, 64 hex digits, no colons)

Keep the original key and password securely under the owner's control. Never commit the key, share it in chat, upload it as an artifact, or regenerate it for routine updates. Base64 is transport encoding, not encryption. The script refuses to generate a replacement when credentials already exist in GitHub or overwrite a mismatched pinned fingerprint. Secrets are supplied only to the preflight/signing steps; do not run untrusted workflows with these secrets. Review changes before manually dispatching a build.

No signing credentials are configured by committing this workflow; the owner must run the setup. The first signed build remains untested. The prototype is not a complete security audit; keep Play Protect enabled and use an independent alarm.

## Design choices
- No firmware changes; keep Huawei DvLite sensor code and manual experimental opt-in.
- Remove SMS, contacts, call, camera, background location, Internet Helper and other permissions outside the initial allowlist.
- Remove Android notification listener and monitor service registrations entirely; limit the initial permission wizard. Final APK verification rejects notification-listener and accessibility declarations even if disabled. Notification relaying is not part of this Lite variant.
- Permit only the additional normal AndroidX WorkManager ACCESS_NETWORK_STATE permission observed in build #4. It does not grant network socket access; INTERNET remains forbidden. See https://developer.android.com/reference/androidx/work/package-summary.
- Retain foreground location initially for upstream discovery; review whether it can be eliminated on newer Android versions.
- Keep original application ID for DIY integration; cannot coexist with the standard app under the same ID.
- Other integration code and exported components still require review. The manifest gate is not a full security audit.

## Acceptance tests
1. Build and verify merged manifest. Review app startup and disabled services for permission errors.
2. Sign using a user-controlled key, after review. Keep Play Protect enabled; no guarantee it will accept the app.
3. Pair Fit 3, with no reset. If necessary stop Huawei Health temporarily.
4. Enable global experimental settings and the per-device Sleep as Android experimental option; select Provider device.
5. Sleep as Android: DIY, package nodomain.freeyourgadget.gadgetbridge. Confirm wearable motion with stationary phone, then heart rate. Check that the stream stops.
6. Verify screen-off tracking, reconnection, battery, return to normal watch operation, and independent backup alarm before overnight testing.

If DvLite does not stream on Fit 3, inspect sanitized diagnostic logs (remove MAC addresses, credentials and health data). Do not assume firmware supports the required commands. Do not modify the watch firmware.

## Status
Build #7 compiled, signed, verified and uploaded successfully, and cleanup removed older artifacts. Play Protect blocked installation with a sensitive-data warning. The next revision removes unused notification service registrations entirely and strengthens manifest checks. The new revision, device compatibility, runtime behavior and complete security audit remain unverified. Keep Play Protect enabled; if a reviewed APK is still blocked, use the official Play Protect appeal process.
