# metica-qa

Give it a Google Drive link to a GD SDK build with Metica turned on in Firebase Remote Config. It installs the game,
Game Probe plays it once for each check, and the dev gets screenshots of Unity's Logcat window (search typed in,
proof lines selected), the real Adjust requests for the revenue check, raw logs and `summary.md`.
Pass/fail always comes from the raw device log (and, for Adjust, the captured requests), never from a screenshot.

Lives in `Tools~/` so Unity ignores it. Workflow page: https://claude.ai/artifact/1X1XrVLsQ3DG7g6QfdcpRE

## The checks

| Check | Setup on the phone | Searches | Pass when |
|---|---|---|---|
| AppLovin ads | `pm clear`; Firebase Remote Config failed until the main network is chosen (at least 10 s; Wi-Fi stays on) | `[SDK]`, `showing` | Session Count 1, Using AppLovin as main AdNetwork, BANNER IS SHOWING, MaxUnityAdManager Showing BANNER (MREC optional) |
| AdMob ads | `pm clear`; `applovin.com`, `applvn.com` refused all session | `[admob]` | Successfully initialized, Banner ad loaded, Appopen Showed |
| Metica remote switch | launch, then relaunch | `Remote Switch`, `as main` | Remote Switch saved: Metica as pref; Using Metica as main AdNetwork. GD SDK 5.4.0 has no saved line: the game's `remote_fetch_line` (YAML) and `UseMetica` is 'True' with source 'RemoteValue' instead |
| Metica ads | same launch | `revenue`, `interstitial` | a `[Metica] <Format> revenue paid` line per format; LogImpressionEvent Interstitial |
| Trial test ID | `setprop debug.metica.test_user_id metica-force-test`, relaunch | `revenue` | 5 interstitial + 5 rewarded revenue lines; dashboard "Trial passed", "5 / 5 impressions" |
| Holdout test ID | same with `metica-force-holdout`, reset to "" after | `revenue` | same; "Holdout passed" |
| Adjust revenue callbacks | test copy (capture certificate built in, data cleared), traffic over USB | `revenue` | each Metica revenue line has an Adjust `POST /ad_revenue` with the same amount at 6 decimals, within 3 s, answered 200/202 |

- **Who plays:** Game Probe (Claude), told which ads to show; the tool ends its run once the log has every line.
- **Ad formats per network:** the page (and `networks:` in the game's YAML) says which formats AdMob, AppLovin and
  Metica show in this game; each check tests only those. Metica never has app open. With "Metica follows AppLovin"
  on, Metica's list is AppLovin's. Continue saves the choice to `games/<package>.yaml`; `run --networks <json>` too.
- **Privacy policy:** after every `pm clear` the GD SDK waits for its privacy panel. Game Probe accepts it first
  (done at `[SDK] On Privacy Policy panel accepted`); without Game Probe the tester taps it.
- **Blocking a host:** the proxy answers its TLS with its own certificate, which a release build refuses. A refused
  CONNECT is not enough: Android's HttpURLConnection then retries the request direct, past the proxy.
- **Screenshots:** the tool raises Unity's window itself; the PC must stay unlocked for the whole run.
- **Ad map:** the AppLovin ads check saves each ad's type, placement and trigger to the shared GD game memory
  (`~/.gd-tools/game-memory/<package>.json`); later checks give it to Game Probe.
- **Retry rule:** a launch that is not on Metica when it should be is killed and launched again (3 tries).
- **Always put back:** test ID, phone proxy (`http_proxy :0`, `adb reverse --remove`), screen-on setting, however
  the run ends (error, Ctrl+C, Stop on the page).

## What it reuses

| From | What |
|---|---|
| [gd-game-probe](https://github.com/CoreTeamOrganization/gd-game-probe) | Claude plays: its `act.js` (phone controls, back-to-game guard, stuck-ad rescue), Claude CLI wrapper, play rules, phone lock |
| [gd-analytics-autopilot](https://github.com/CoreTeamOrganization/gd-analytics-autopilot) | `engine/prep_android.py` (test copy, certificate built in), `engine/wire.py` (Adjust/Metica requests and responses); the ad map's log lines and memory format |
| [proxycatcher](https://github.com/CoreTeamOrganization/proxycatcher) | the blocking proxy: `Capture.set_blocked(hosts, "refuse")` |
| [gd-ad-sdk-validator](https://github.com/CoreTeamOrganization/gd-ad-sdk-validator) | `devicelog.py` (process ids, relaunch, `pm clear`, crash check, clock offset); AppLovin host list |
| this repo | the Logcat Camera (`unity-logcat-camera/`), Unity's Android Logcat window driven for the screenshots |

## Quick setup on Windows

```powershell
git clone -b claude/metica-qa-automation https://github.com/CoreTeamOrganization/gd-metica-integration-tools
cd "gd-metica-integration-tools\Tools~\metica-qa"
powershell -ExecutionPolicy Bypass -File setup.ps1 -UnityProject "C:\path\to\your\open\Unity\project"
venv\Scripts\metica-qa ui
```

setup.ps1 does steps 2 to 5 below (and copies the Logcat Camera into that Unity project).

## Prerequisites (once per QA computer)

1. **Python 3.10+, Node.js 20+, Git.**
2. **Clone side by side** (one folder):
   ```
   gd-metica-integration-tools   (branch claude/metica-qa-automation)
   gd-ad-sdk-validator
   proxycatcher
   gd-game-probe
   gd-analytics-autopilot
   ```
3. **Install:**
   ```bash
   cd gd-metica-integration-tools/Tools~/metica-qa
   python -m venv venv
   venv/bin/pip install -e '.[test,dashboard]'          # Windows: venv\Scripts\pip
   venv/bin/python -m playwright install chromium        # for the Metica dashboard screenshots
   cd ../../../gd-game-probe && npm install              # Game Probe's packages
   ```
4. **Claude Code** installed and signed in once (`claude` in a terminal). Game Probe uses it; no API key.
5. **Unity 2021.3+ with Android Build Support**, the `unity-logcat-camera` project open (see its README), then
   `metica-qa camera-selftest --package <package>` with the game running. Check the PNG.
6. **For the Adjust check:** Java, apktool and the Android build-tools (zipalign, apksigner). The easiest way: open
   GD Analytics Autopilot once with "Also read what the game sends" on; it downloads them into `~/.gd-tools`.
7. **Metica dashboard:** put the game's SmartFloors > Integration testing URL in its YAML (`dashboard: {url: …}`),
   then `metica-qa dashboard-login --package <package>` once. Without it the dashboard screenshots are skipped.
8. **Phone:** USB debugging allowed, unlocked, signed in to Google Play. **Build:** Metica on in Remote Config; for
   AppLovin interstitial/rewarded revenue lines (ad map), AppLovin MAX verbose logging on.
9. **Drive link** shared as "Anyone with the link", to a **universal APK built from Unity or CI**: not an APK pulled
   from a Google Play install (its native libraries are in split APKs it lacks) and without PairIP (it refuses to
   run when not installed from Play, and the Adjust test copy cannot be made). `metica-qa scan <apk>` tells you,
   and a run refuses such an APK before installing it.

## Run

```bash
venv/bin/metica-qa ui                                   # the page: Drive link, phone, Download and install, Continue
venv/bin/metica-qa run --package com.kkz.animal.skincare.games --drive "https://drive.google.com/file/d/…/view"
venv/bin/metica-qa run --package <package> --no-install --metica-on --steps switch,metica   # build already on the phone
venv/bin/metica-qa run --package <package> --resume      # continue the last run; passed checks are skipped
venv/bin/metica-qa camera-selftest --package <package> --search "as main"
venv/bin/metica-qa scan build.apk                        # can it run on its own, PairIP, which log lines it can print
venv/bin/metica-qa check qa-runs/…/logcat_03_switch.txt --pid 4321
```

`--driver probe|hook|taps|manual` picks who shows the ads (default: Game Probe when set up). `--no-camera` runs the
log checks without screenshots.

## Output

```
qa-runs/<package>/<app_version>/<YYYYmmdd-HHMMSS>/
  01_applovin_sdk.png …        numbered Logcat window screenshots (+ trial/holdout dashboard cards)
  logcat_01_applovin.txt …     raw `adb logcat -v threadtime`, one per app launch
  play/<check>/                Game Probe's run: prompt, actions, screenshots
  adjust_wire.jsonl            every captured Adjust/Metica request and response (HAR entries)
  adjust_matches.json          each Metica revenue line and its Adjust request
  progress.log, run.json       what happened; run.json is what --resume and the page read
  summary.md                   pass or fail per check, device, Android, SDK versions, ad map, flags
```

`qa-runs/` and `storage_state.json` hold device ids and a login: both are gitignored.

## Not run yet on a real phone

Built and tested here against a fake phone (`tests/`, 45 tests), plus for real: the blocking proxy (proxycatcher +
mitmproxy), the Game Probe launcher (under Node, against a stand-in Game Probe), and gd-analytics-autopilot's
`wire.py` and `prep_android.py --check`. Not yet run: a real phone, Unity, Claude playing, the Metica dashboard.
The screenshot of the Adjust requests waits on which view to use (see summary.md: "pending").

## Tests

```bash
venv/bin/pytest
```
