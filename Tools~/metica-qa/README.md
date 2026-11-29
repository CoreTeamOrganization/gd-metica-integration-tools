# metica-qa

One command runs the Metica QA for a GD SDK game on an Android device and leaves the evidence
in one folder. Pass/fail always comes from the raw device log, never from a screenshot.

Lives in `Tools~/` so Unity ignores it.

**Built so far:** build steps 1–2: runner, raw log capture, pass/fail checks, and Logcat window
screenshots through the [Logcat Camera](unity-logcat-camera/README.md). Adjust matching and the
Metica dashboard come in steps 3–4.

## Set up

```bash
cd Tools~/metica-qa
python3 -m venv venv && venv/bin/pip install -e '.[test]'
```

- Python 3.10+, and `adb` on PATH (or `ADB=/path/to/adb`).
- A checkout of [gd-ad-sdk-validator](https://github.com/CoreTeamOrganization/gd-ad-sdk-validator)
  **next to this repo** (or `GD_AD_SDK_VALIDATOR=/path`). metica-qa reuses its `devicelog.py` for the
  app's process ids, relaunch, `pm clear` and crash checks.
- For screenshots: the [Logcat Camera](unity-logcat-camera/README.md) project open in Unity, then
  check it once with `metica-qa camera-selftest --package <package>` while the game runs.

## Run

```bash
venv/bin/metica-qa run --config games/com.kkz.animal.skincare.games.yaml --apk ~/builds/animal.apk --device R58M12ABC
venv/bin/metica-qa run --package com.kkz.animal.skincare.games --steps remote,metica    # games/<package>.yaml
venv/bin/metica-qa run --package com.kkz.animal.skincare.games --resume                 # continue the last run
venv/bin/metica-qa run --package com.kkz.animal.skincare.games --no-camera              # log checks only
venv/bin/metica-qa camera-selftest --package com.kkz.animal.skincare.games              # one screenshot to check
venv/bin/metica-qa check qa-runs/…/logcat_02_remote_relaunch.txt --pid 4321            # checks on a saved log
venv/bin/metica-qa devices
```

Steps, in the order they run (`--steps` picks some; `fresh` runs first whenever `admob`,
`applovin` or `remote` is picked):

| Step | What happens | Pass when the log has (tag `Monetization` unless noted) |
|---|---|---|
| `fresh` | `pm clear`, start log, launch | `[SDK] Session Count : 1`, `[SDK] Using AppLovin as main AdNetwork (Unassigned)` |
| `admob` | waits; shows a banner / app open (home + back) if missing | `[Admob] Successfully initialized`, `Banner ad loaded`, `Appopen Showed` |
| `applovin` | waits; shows a banner / MREC if missing | `[Applovin] BANNER IS SHOWING`, `[MaxUnityAdManager] Showing BANNER with ad unit id "…"` (AppLovinSdk); MREC optional |
| `remote` | waits for the saved pref, force-stop, relaunch | `[SDK] Remote Switch saved: Metica as pref`, then `[SDK] Using Metica as main AdNetwork (Metica)` |
| `metica` | shows each format in `formats` | `[Metica] <Format> revenue paid - AdUnit: …, Revenue: …, Network: …`, `[MeticaAnalytics] LogImpressionEvent: …, Interstitial` (Unity) |
| `5x5` | `setprop debug.metica.test_user_id metica-force-test`, relaunch, 5 interstitials + 5 rewarded; again with `metica-force-holdout` | 5 Interstitial + 5 Rewarded revenue lines per user |
| `adjust` | build step 3 | — |

- **Showing ads.** `driver: auto` uses the GDSDK QA hook when the build has it
  ([spec](../../docs/gdsdk-qa-hook.md), build step 5), else `taps:` from the game config
  (**fragile**: coordinates break when the UI changes), else it asks the tester and waits for the
  log line. Full-screen ads are closed with Back after `watch` seconds; the activity in front
  tells when they are closed.
- **No fill.** Each ad is tried `1 + retries.no_fill` times; every wait has a timeout in `timeouts:`.
- **Process ids.** Checks count only lines from the game's own processes. Ids are re-read every
  2 s, since they change on every relaunch. The raw file keeps every line.
- **Always reset.** `debug.metica.test_user_id` and `debug.gdsdk.qa` are set back to `""` however the
  run ends (error, Ctrl-C, kill). Build step 3 adds the proxy reset to the same list.
- **Screenshots.** Each one is taken during its step, while that session is the one in the Logcat
  window (the next launch clears the device log): the search text typed in, the proof rows
  selected, then a capture. After every launch the window is pointed at the new process id.
  A screenshot that fails is a failed check of its step, with the camera's reason. The runner
  uses Unity's adb, grows the device log buffer to 16 MB (`adb logcat -G`, until reboot), and
  stops before the run if the camera is not ready.
- **Extra checks.** Error/fatal lines from the game and `[Integration] MISSING ADAPTERS` are
  listed under *Flags*. `Initializing GDMonetization vX` and `Initializing Metica SDK vX` give the
  SDK versions.

## Output

```
qa-runs/<package>/<app_version>/<YYYYmmdd-HHMMSS>/
  logcat_01_fresh.txt          raw `adb logcat -v threadtime`, one file per app launch
  logcat_02_remote_relaunch.txt
  01_admob.png …               numbered Logcat window screenshots
  run.json                     steps, checks, sessions; what --resume reads
  summary.md                   pass/fail per step, device, Android, SDK versions, proof lines
```

`qa-runs/` holds device ids and is gitignored.

## Per-game config

`games/<package>.yaml`. Only `package` is required; [games/example.yaml](games/example.yaml) has
every key with its default.

## Tests

```bash
venv/bin/pytest
```

They run whole QA runs against a fake device (`tests/fake_device.py`) that prints the log lines a
GD SDK game prints, plus another app's lines that must be ignored.
