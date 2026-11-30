# Logcat Camera

A small Unity project whose only job is to drive Unity's own **Android Logcat** window
(`com.unity.mobile.android-logcat`) for `metica-qa` and screenshot it. The evidence is the real
window, as a tester sees it: the device, the app's process, the search text typed in, and the
proof rows selected. The camera never draws or imitates any part of the window.

## In a Unity project you already have open

Copy `Assets/Editor/LogcatCamera/` (with its `.meta` files) into that project's `Assets/Editor/`. It is editor-only
(never in a build) and needs Android Logcat 1.4.5, 1.4.6 or 1.4.7 there; for example
KZ_FCG_Wedding-Rush-Draw-Puzzle-Game has 1.4.5 on Unity 2022.3.62f2. Only one Unity editor can have the camera at a
time (port 8686). Remove the folder when done if the project should not keep it.

## Set up (once per QA machine)

1. Unity **2021.3 or newer** with **Android Build Support** (Unity Hub → Installs → Add modules).
2. Unity Hub → **Add project from disk** → this folder (`Tools~/metica-qa/unity-logcat-camera`).
   `ProjectVersion.txt` says 2022.3.0f1; pick any installed 2021.3+ editor when Hub asks.
3. On open, the Console says `[LogcatCamera] Listening on http://127.0.0.1:8686/ (Android Logcat 1.4.7)`.
   Anything else is printed as an error with the reason. **GameDistrict → Logcat Camera → Check**
   repeats it.
4. macOS only: System Settings → Privacy & Security → **Screen Recording** → allow Unity; the first
   run also asks to let your terminal control **System Events** (it brings Unity to the front).
5. Check it: start the game on the phone, then
   `metica-qa camera-selftest --package <package>` and open the PNG it saves.

## During a run

- Leave the Unity editor open, not minimized, on a connected screen. The capture reads screen
  pixels, so the Logcat window must not be covered. The runner brings Unity to the front before
  each capture: on Windows it hands Unity the foreground, on macOS it uses System Events. If
  Unity still is not in front, the screenshot fails with that reason instead of capturing the
  wrong window.
- Docked or floating both work; size the window so 10–15 rows fit for the 5x5 screenshots.
- The runner uses **Unity's adb** (the one the Logcat window uses). Two adb versions on one
  machine keep killing each other's server, and the window would lose the device.

## Android Logcat version

Works with **1.4.5, 1.4.6 and 1.4.7** (`LogcatReflection.VerifiedVersions`); this project pins 1.4.7. Every type
and member the camera reflects was checked by script against each version's source (1.4.5 to 1.4.7 differ by one
line the camera does not use), and also exists in 1.5.0 (Unity 6 only). Any other version stops every command with
a message. To add one: check it the same way, add it to `VerifiedVersions`, run `camera-selftest`, look at the PNG.

## What it changes in the window

To make sure no proof line is hidden by earlier settings: Priority → **Verbose**, Tags →
**No Filter**, search options → plain text and ignore case (so `[admob]` is not read as a
regular expression), Scroll → **Disabled** (as the window's own arrow keys do, so the selected
rows stay in view). These are the window's own settings, saved like any change made by hand.

## Commands

The runner POSTs JSON to `http://127.0.0.1:8686/<command>` (port: `LOGCAT_CAMERA_PORT`).
Commands run one at a time on Unity's main thread. Errors return HTTP 500 with
`{"ok": false, "error": "…"}`.

| Command | Body | What it does |
|---|---|---|
| `probe` | – | Package version, member check, Unity version, editor pid, the window's adb path, `pixelsPerPoint` |
| `show` | `x, y, width, height` (optional) | Opens the window (`Window → Analysis → Android Logcat`); places it when floating |
| `setDevice` | `deviceId` | Selects the device in the window's device menu |
| `selectProcess` | `package, pid` | The window's *Filter by process id*; checks the name is the package. Called after every launch: the pid changes |
| `setFilter` | `filter` | Types the search text |
| `highlight` | `rows[]: time, pid, tid, tag, message` | Waits for the rows, selects them, scrolls them into view |
| `capture` | `path` | Window pixels via `InternalEditorUtility.ReadScreenPixel` × `EditorGUIUtility.pixelsPerPoint` → PNG; returns where each selected row is, for build step 3's boxes |

## Files

```
Packages/manifest.json                  the pinned Android Logcat package
Assets/Editor/LogcatCamera/
  CameraServer.cs     HttpListener on 127.0.0.1, one command at a time on the main thread
  Commands.cs         the commands above
  LogcatReflection.cs every package member used, found by name; fails with the missing list
  LogcatWindow.cs     device, process, search, selection, scrolling, row layout
  WindowCapture.cs    bring to front, read the screen, write the PNG
```
