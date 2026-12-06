# Changelog

All notable, verified changes to NASDAQ Scanner V2 are recorded here. This file was missing from the repository on 2026-12-06; entries below summarize the latest verified milestones. For full context see `PROJECT_HANDOVER.md`.

## 2026-12-06 (evening)

### Android 0.9.4
- Signed APK published (Android run 47606194173) from master `31c5564`; APK SHA-256 `3de79461e686314247174108093f83a37c0465d6e19265a1e5d8a145e5fb0edd`; same signing certificate `cab36a68…`.
- PR #48: filled "Download & install X.Y.Z" button first when an update is available; PR #49: release notes 0.9.4.

### Backend 0.14.6 (prepared)
- Only change vs 0.14.5: `scanner/app_release.json` advertises Android 0.9.4.

## 2026-12-06 (later)

### Android 0.9.3
- Signed APK published (Android run 47599852488) from master `6c529ba`; APK SHA-256 `683383dcb7d90dbc9ede649f567867e1564fbe4eeb10f2fa6835ba854e2c26e2`; same signing certificate `cab36a68…`.
- Vietnamese fixes (PR #44): whole-word phrase replacement, numeric templates, ~70 server reason translations; full reasons instead of ellipsis; in-app release notes 0.9.1–0.9.3 (PR #45).

### Backend 0.14.5 (prepared)
- Only change vs 0.14.4: `scanner/app_release.json` advertises Android 0.9.3. Production 0.14.3 still advertises 0.7.0, so the in-app update check reports "up to date" until a backend with new metadata is deployed.

## 2026-12-06

### Android 0.9.2
- Published signed APK from master commit `8c380f8eb2080938b2cdd7869d9274d804134daa`.
- Android workflow #67 succeeded, including tests, lint, release signing, signature/checksum verification and GitHub Release publication.
- APK SHA-256: `fe6d97c376d6a6b3e0066492bebb901071bb3bfb7db6545dbf63f8cf422e2f91`.
- Chase-risk detail explains distance from SMA20, ATR extension and caution bands in Vietnamese.

### Backend 0.14.4 preparation
- PR #41 fixed trade-flow baseline backfill selection; merged and post-merge CI passed 8/8.
- PR #42 synchronized package version to 0.14.4; merged and post-merge CI passed 8/8.
- Backend release tag/assets and production deployment are **not confirmed/published** by this entry. Production was last known to be 0.14.3, schema 8.

## 2026-12-05

### Chase-risk explanation
- PR #43 merged: adds transparent SMA20-distance and ATR-extension explanation to setup-state detail and Android stock details.
- Existing chase-risk detection and BUY exclusion remain unchanged.
- LOW/MEDIUM/HIGH thresholds are caution bands, not calibrated probabilities or buy/sell recommendations.
