# Metica QA automation: plan (revised 2026-11-30)

Workflow page: https://claude.ai/artifact/1X1XrVLsQ3DG7g6QfdcpRE

## Context
Metica QA for a GD SDK game is manual today. Goal: give the tool a Google Drive link to an APK (Metica turned on
in Firebase Remote Config), press Start, and get evidence a dev trusts: Unity Logcat window screenshots with the
search word typed in and the proof lines selected, plus the real Adjust requests for the revenue check.

## Workflow (what the tool does)
| Check | Setup | Search words | Proof |
|---|---|---|---|
| Get the build | Download from Drive, `adb install -r -g`, ask the dev to turn Metica on in Remote Config | – | – |
| AppLovin ads | `pm clear`; proxy refuses `firebaseremoteconfig.googleapis.com` for the first 10 s (Wi-Fi stays on) | `[SDK]`, `showing` | Session Count 1, Using AppLovin (Unassigned), BANNER IS SHOWING, MaxUnityAdManager Showing BANNER/MREC |
| AdMob ads | `pm clear`; proxy refuses `applovin.com`, `applvn.com` all session | `[admob]` | Successfully initialized, Banner ad loaded, Appopen Showed |
| Metica remote switch | launch, wait for saved pref, relaunch | `Remote Switch`, `as main` | Remote Switch saved: Metica as pref; Using Metica as main AdNetwork (Metica) |
| Metica ads | same launch | `revenue`, `interstitial` | `[Metica] <Format> revenue paid …`; LogImpressionEvent Interstitial (tag Unity) |
| Trial test ID | `setprop debug.metica.test_user_id metica-force-test`, relaunch | `revenue` | 5 interstitial + 5 rewarded revenue lines; dashboard "Trial passed", "5 / 5" |
| Holdout test ID | same with `metica-force-holdout`; reset to "" after | `revenue` | same; "Holdout passed" |
| Adjust revenue callbacks | test copy with capture certificate built in, traffic over USB | `revenue` | each Metica revenue line ↔ Adjust `POST /ad_revenue`, same amount at 6 decimals, within ~3 s, accepted |

Rules:
- Game Probe plays in every check. The tool sets the phone up, reads log and traffic, takes screenshots.
- Ad map: the AppLovin ads check records each ad's type, placement and trigger; later checks pass it to Game Probe.
- Retry: a value not as expected (e.g. ads started before the Metica fetch) → kill the game, start the next attempt.
- Some checks clear app data (marked above). Proxy is always reset (`http_proxy :0`, `reverse --remove`).

## Reuse (no rewrites)
| Need | From |
|---|---|
| Process ids, relaunch, pm clear, crash check | gd-ad-sdk-validator `devicelog.py` (already used) |
| Block hosts live, no patch | proxycatcher `Capture.set_blocked(hosts, "refuse")`; AppLovin hosts from gd-ad-sdk-validator `hosts.py` |
| Phone through the proxy, no Wi-Fi setup | `adb reverse tcp:9090 tcp:9090` + `settings put global http_proxy 127.0.0.1:9090` (as gd-analytics-autopilot) |
| Test copy with certificate built in | gd-analytics-autopilot `engine/prep_android.py` (proxycatcher `prepare_app`) |
| Capture each request + response | gd-analytics-autopilot `engine/wire.py` (HAR lines) |
| Who plays, ad map, game memory | Game Probe play loop via gd-analytics-autopilot (pulls Game Probe's latest), `src/admap.js`, `~/.gd-tools/game-memory/<pkg>.json` |
| Logcat screenshots | Logcat Camera (built, build step 2) |

## Build status and order (stop for review after each)
1. Done: runner, raw logcat per session, pass/fail checks (`Tools~/metica-qa`, 32 tests).
2. Done, not yet run in Unity: Logcat Camera (`unity-logcat-camera`, Android Logcat 1.4.7).
3. Rework the runner to the checks above: Drive download, step names, proxy blocking (Remote Config 10 s, AppLovin),
   proxy reset in Cleanup, Trial and Holdout as separate checks.
4. Game Probe as the player: start it per check with the check's goal, stop it when the log counts are met; ad map
   written after AppLovin ads and read by later checks. Manual play stays as fallback.
5. Adjust revenue callbacks: test copy + wire capture, matching (amount, time with measured phone clock offset,
   response status), unmatched list, requests screenshot.
6. Metica dashboard capture (Playwright, saved login): Trial and Holdout cards.
7. End to end on `com.kkz.animal.skincare.games`.
GDSDK QA hook spec: optional now that Game Probe plays; later if wanted.

## Open questions
- Screenshot view for Adjust requests: GD Analytics Validator Events Timeline, or Traffic Inspector's Adjust tab.
- AdMob ads clears data so the saved Metica choice does not apply: confirm.
- Test copy is re-signed: if the Firebase API key is locked to the release certificate, Remote Config fails there.
- Drive link must be "Anyone with the link", or the tool needs Drive access.
- Unity: run `camera-selftest` and send the PNG; Android Logcat version in use.

## Verification
- Each step: pytest with the fake device (and a fake proxy/Game Probe), then a phone run of that check, folder sent back.
- Final: full run on Animal Makeover ASMR; review screenshots and summary.md.
