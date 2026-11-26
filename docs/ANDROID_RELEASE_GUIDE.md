# Android release guide

1. Merge the app change to `master` once CI is green: `android.yml` must pass build, lint, unit tests and the APK checks.
2. Start the release: Actions → Android → Run workflow on `master` → version `X.Y.Z`.
   - The version must be higher than the last one. versionCode = X·10000 + Y·100 + Z.
3. The workflow:
   1. decodes the signing key from secrets;
   2. builds `assembleRelease` and verifies it with `apksigner`;
   3. publishes `android-vX.Y.Z` with the APK, its SHA-256 and release notes;
   4. deletes the key file.
4. Owner: on the phone, open the release page while signed in to GitHub, download the APK and install it over the old version. Settings and the token are kept, because the application id and signing key never change.
5. Rollback: install the previous APK. Android refuses downgrades, so uninstall first; the token must then be entered again.
6. Key recovery:
   - copies: `~/.nasdaq-scanner-v2/android-signing/` in Cloud Shell, and `nsv2-backups/keys/android-signing.tar.gz` in the private bucket;
   - never generate a new key while the old one exists.
7. Update in the app: the in-app "check for updates" arrives in Release C. The backend will publish only the release metadata (version, date, SHA-256, link); the private repo still needs a GitHub sign-in to download.
