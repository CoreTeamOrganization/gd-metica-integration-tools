# TODO

## To build

Nothing queued.

## Test in Unity

Everything below compiles and passes the scratch test harness, but has not been run in a
real project yet.

Suggested runs: one GD SDK 5.0.x game, and one custom-SDK game that had Metica v1. Those two
cover all of the list below.

### Window and steps

- [ ] "Reviewed — next step" moves to the next step at once, and keeps working after a step
      that makes Unity recompile (fix for the stuck "refresh queued" flag).
- [ ] Re-check and Skip still respond after a recompile.
- [ ] A step waiting on a compile shows the "waiting" box, then turns into done (or into
      the real error).
- [ ] Per-step commit: the Commit button commits only that step's files (and their .meta),
      with the prefilled summary and description; nothing is pushed.
- [ ] Commit and push pushes the current branch (sets upstream the first time); Push shows on
      a committed step while there are unpushed commits, and disappears once pushed.

### Analytics abstractions in the Metica SDK step (GD SDK v5)

- [ ] Gradle row on Unity 6 (bundled 8.13): green with "Unity's bundled Gradle 8.13"; Unity 2022 (7.5.1): red.
- [ ] Old Metica SDK folder with MeticaAnalyticsAbstractions (asmdef + IMeticaAnalytics.cs) inside: the step
      lists it; Remove → Move to Assets → it lands in "Assets/Moved from MeticaSdk/", the old SDK goes, the
      new one compiles. Delete with old SDK → the step then offers the abstractions package.
- [ ] Applovin section without MRec (or Banner): Copy → Metica gets only the formats Applovin has; the step
      passes and notes "Not in Applovin, so not copied: MRec".
- [ ] METICA_ANALYTICS in Player settings, no abstractions package: the step shows the problem
      and "Add analytics abstractions"; it lands in Packages/ + manifest and Metica compiles.
- [ ] Compile errors naming Metica.Analytics.Abstractions show as notes; they clear after it's added.
- [ ] Pick the .tgz… and Open download folder work; GD SDK 6.2.2+ (own copy) never asks.

### AB Assignment library (Remote Metica switch / Remote Switch window)

- [ ] GD SDK 6.2.x: Decided by → AB Assignment library → Apply: the package lands (manifest + lock), then
      MeticaABAssignment.cs and AdsManager's one-line pick + 2 tags; compiles; the step passes with the Firebase note.
- [ ] Same on GD SDK 5.x (after the patch step) and 6.0.x (warning about the user id shows).
- [ ] On a device, Firebase metica_assignment set: "[ABAssignment] Events go to Metica ingestion…", then at ads init
      "AB Assignment: group …, route …", "Using … as main AdNetwork (Metica/MAX)", "Sent n event(s) to Metica (HTTP 202…)";
      interstitial / rewarded placements start with metica| or baseline|; MAX route: MAX user id = device id.
- [ ] Kill switch ("enabled": false): route MAX on every device, group label kept.
- [ ] Back to Firebase MainAdNetwork: MeticaABAssignment.cs and the tags go, AdsManager reads MainAdNetwork; compiles.
- [ ] A project with Newtonsoft.Json.dll under Assets: the step shows the duplicate problem.
- [ ] Standalone: Remote Switch window → update MeticaRemoteConfig.cs / MeticaAdsManager.cs → Set up → compiles;
      ShouldInitialize logs "from the AB Assignment library"; Remove MeticaABAssignment.cs → back to MainAdNetwork.

### Ad-unit logs (patch step, GD SDK)

- [ ] GD SDK 5.x game: Apply patches → the eleven AdMob / AppLovin ad-unit scripts get `using
      Monetization.Runtime.Logger;` and the missing logs; compiles. On a device: "Rewarded ad loaded",
      "Rewarded ad showing - Placement: …", "Rewarded revenue paid - AdUnit: …, Revenue: …, Network: …,
      Placement: …" for MAX and AdMob, like the Metica lines.
- [ ] GD SDK 6.x game: only the interstitial / rewarded revenue logs reworded (Placement added), the show
      logs, AdMob rewarded's loaded log and AppLovin rewarded's new OnAdLoadedEvent handler; banner and
      MRec unchanged. The modified-file check calls all eleven Patched.
- [ ] Apply again: nothing changes; the step shows all patches in place.

### AdMob off the main thread (patch step, GD SDK)

- [ ] GD SDK 6.x: Apply patches → AdNetworkAdmob has `RaiseAdEventsOnUnityMainThread = false; // Metica
      Integration Tools…` and `MobileAds.Initialize(status => ThreadDispatcher.Enqueue(() => …))`;
      AdmobRewarded unchanged; compiles. On a device with AdMob serving: init log, then a rewarded ad
      gives the reward once (no "can only be called from the main thread" error); 6.2.5: the AdMob init
      status event still arrives.
- [ ] A game whose AdmobRewarded gives the reward on close (custom ShowRewarded with a dismissed
      callback): those calls end up inside ThreadDispatcher.Enqueue; the step notes the Show handler to
      check by hand; reward and dismiss both still reach the game.
- [ ] GD SDK 5.x: neither file changes.

### Wrapper files: members the game added to the SDK

- [ ] A game with `public abstract void RefershBanner();` in BannerAdUnit: the step shows the
      problem; running it adds the stub to MeticaBanner, it compiles, and the warning names the
      game's own RefershBanner to copy from. Unmodified GD SDK: nothing reported.

### MainAdNetwork (GD SDK and standalone)

- [ ] GD SDK 5.x, fresh: Patch the existing SDK files compiles; first session logs
      "main AdNetwork (Unassigned)" and AppMetrica gets GameData { MainAdNetwork: Unassigned }.
- [ ] Firebase AdsSettings `{"MainAdNetwork":"Metica"}` → log "Remote Switch saved: Metica as
      pref", next session Metica, GameData "Metica"; `"MAX"` → MAX; `"metica"` / `" MAX "` work too.
- [ ] `{"MainAdNetwork":"Unassigned"}` on a device that was Metica → "Remote Switch saved:
      Unassigned as pref"; next session AppLovin, GameData "Unassigned".
- [ ] A wrong value (`"Mettica"`, `true`, `2`) → error log `Remote MainAdNetwork "Mettica" is not
      one of Unassigned, MAX, Metica, MainAdNetwork stays …`, pref unchanged.
- [ ] No MainAdNetwork in AdsSettings → "Remote AdsSettings has no MainAdNetwork, MainAdNetwork
      stays …", pref unchanged — also right after a fetch that had it, in the same session.
- [ ] A first-time game (GD SDK 5.x – 6.2.0): Decided by on **Firebase MainAdNetwork**, only the
      **Remote value** dropdown, on **JSON (AdsSettings)**; the step lists what's missing, no "Pick…".
      Apply with nothing touched = JSON: `PersistMainAdNetwork(string adsSettings)`, nothing about UseMetica, no
      UseMetica on RemoteConfiguration; `{"UseMetica":true}` in Firebase does nothing.
      Pick Parameter instead: `PersistMainAdNetwork()` reading the `MainAdNetwork` parameter.
- [ ] Parameter, on device: Firebase parameter `MainAdNetwork` (String) = `Metica` → "Remote Switch
      saved: Metica as pref"; no such parameter → "Remote config has no MainAdNetwork parameter…";
      an in-app default for it doesn't count.
- [ ] A game with old remote switch code — patched by the earlier tool (the game integrated on
      2026-11-16 has the form with logs), or stock GD SDK 6.2.1+: the step says "Old remote switch
      code found" as missing, and shows both dropdowns on **New MainAdNetwork** and **JSON (AdsSettings)**
      with their one-line summaries. Apply with nothing touched writes New MainAdNetwork + JSON.
- [ ] **New MainAdNetwork** (+ JSON or Parameter) → Apply: PersistRemoteToggles is the two lines,
      PersistMainAdNetwork added, no EarlierUseMetica; it compiles; lines the game added in
      PersistRemoteToggles stay; the step notes "Remote switch: MainAdNetwork only — from the …".
- [ ] Pick **Keep both** + JSON → Apply: the same plus the `EarlierUseMetica` line and method; it
      compiles; `{"UseMetica":true}` alone → "Remote AdsSettings has the old UseMetica key, not
      MainAdNetwork: Metica" then "Remote Switch saved: Metica as pref"; with
      `"MainAdNetwork":"MAX"` next to it → MAX. Keep both + Parameter: the same with the
      `UseMetica` Boolean parameter ("Remote config has the old UseMetica parameter…").
- [ ] Converting, on a done step: both dropdowns still there, showing what the code has. Change
      Remote value JSON → Parameter → the step says "Convert the remote switch: JSON (AdsSettings) →
      Parameter. Apply the remote switch to convert…"; Apply converts it and it compiles; set it back to JSON →
      converts back. The same for Keep both ↔ New MainAdNetwork, and both at once.
- [ ] A PersistMainAdNetwork edited by hand + a conversion picked: Apply reports "isn't converted",
      the file is unchanged.
- [ ] JSON: RemoteConfiguration has `public string MainAdNetwork;` with its tooltip (after
      `UseMetica` when there); DefaultRemoteSettings shows it empty; Firebase → Remote →
      ClipboardJson has `"MainAdNetwork":""`; with no AdsSettings in Firebase the device logs
      "Remote AdsSettings has no MainAdNetwork…" and keeps its value. Convert to Parameter: the
      field goes. A JSON project patched before this: the step lists it missing; Apply adds it.
- [ ] Remote Switch window, GD SDK: opens from GameDistrict → Metica → Remote Switch… and from ⋮.
      On a project without the patch step done it says why and Apply is off. Otherwise the same
      dropdowns as the step; Apply writes / converts the switch only (git diff: RemoteConfigManager
      and RemoteConfiguration only); the main window's step agrees afterwards.
- [ ] Split steps, GD SDK 6.2.0: "Patch the existing SDK files" → git diff has no AdsManager,
      MonetizationPreferences, RemoteConfigManager or RemoteConfiguration change; compiles. "Remote
      Metica switch" lists the preference, the switch and the AdsManager read; Apply does nothing until
      Remote value is picked; then all of it in one commit, compiles.
- [ ] Split steps, GD SDK 5.x: after the patch step AdsManager has the Metica network with
      `var useMetica = false; // … Remote Metica switch …` and compiles; the switch step turns it into
      the MainAdNetwork read and adds GameData.
- [ ] Split steps, 6.2.1+: the patch step leaves AdsManager alone; the switch step shows Keep both /
      New MainAdNetwork (on New MainAdNetwork) and moves AdsManager to MainAdNetwork.
- [ ] Remote Switch window, stock GD SDK 6.0.x / 6.2.0 / 6.2.1+ (no Ads integration): the dropdowns
      show at once (no Prepare); Apply → git diff only MonetizationPreferences, RemoteConfigManager,
      AdsManager (+ RemoteConfiguration for JSON, SDKConfiguration on 6.0–6.2.0); compiles. On a
      device: "Using AppLovin as main AdNetwork (Unassigned)" first, GameData with MainAdNetwork in
      AppMetrica; after a fetch with MainAdNetwork = Metica and a relaunch, Metica.
- [ ] Home: third card "Remote Switch" opens the window; its line matches the project (custom SDK,
      needs the patch step, not in place yet / not complete, or the switch's state) and updates after Apply.
- [ ] Remote Switch window, custom SDK: no runtime → says so. An older MeticaRemoteConfig.cs →
      "isn't this tool's version" → Update asks, backs up, replaces. Pick Parameter / JSON (and Keep
      both for Parameter) → the snippet; Copy; pasted into the game's fetch handler it compiles with
      `using Firebase.RemoteConfig;` and logs "Remote switch stored: MainAdNetwork = …".
- [ ] From the bool preference (GD SDK 6.2.1+, the first tool patch): every user starts Unassigned.
- [ ] Compare with original GD SDK: RemoteConfigManager / RemoteConfiguration show as the tool's
      on all four (Keep both / New MainAdNetwork × Parameter / JSON).
- [ ] GD SDK 6.0–6.2.0: Remote Metica switch writes the MainAdNetwork read and a GameData event.
- [ ] Standalone: at ads init, once per session, `[Metica] MainAdNetwork = Metica from saved pref →
      Metica this session` (`Unassigned` / `MAX` → AppLovin), from the patched init too.
- [ ] Standalone: rewrite the runtime (Overwrite on); OnEvent gets GameData once per session;
      `MeticaRemoteConfig.Apply("Metica")` → next session Metica; `Apply("Unassigned")` → back to
      Unassigned; `Apply("Mettica")` → false, error log, nothing stored; `Apply("")` → nothing.
- [ ] Standalone: `MeticaRemoteConfig.ApplyAdsSettings(json)` with the Firebase AdsSettings value —
      `{"MainAdNetwork":"Metica"}`, and the earlier `{"UseMetica":true}`; a game still calling
      `Apply(true)` compiles and works as before.
- [ ] Logs (GD SDK): next launch after a saved value, "Using Metica as main AdNetwork (Metica)".
      GD 6.x shows the value in brackets too.

### GD SDK 5.0.0-beta5 banner (IsTopPriority never set)

- [ ] Copy of the beta5 game, already integrated: Wrapper files shows "MeticaBanner waits for
      IsTopPriority…"; running it rewrites only the load handler to `AdsManager.ShowBanner()`;
      compiles; Compare shows MeticaBanner as the tool's.
- [ ] Fresh beta5 copy: Wrapper files writes the NoPriority banner straight away.
- [ ] On device (beta5, Metica on): the banner shows on the first screen, AdMob's is hidden, the
      PADDownloader banner canvas turns on; it stays shown across auto-refreshes and hides on
      `AdsManager.HideBanner()`; with ads removed it never shows.
- [ ] Stock 5.0.0 / 5.0.1: still the IsTopPriority banner, nothing flagged.

### Metica ad units (GD SDK 6, per platform)

- [ ] iOS build target, only iOS IDs in Applovin: Copy fills Metica's iOS key and IDs, leaves
      Android as it was, and the step passes ("Checked for iOS").
- [ ] Android target: the same for Android; switch target to iOS → the step asks for the iOS copy.

### Integration review (optional last step, both runs)

- [ ] Claude Code CLI installed: "Build bundle and run review" writes
      `MeticaIntegrationReview/<time>/` (review.md, facts.json, sdk-diffs/, sdk-original/,
      git-diff.patch, git-log.txt), installs `.claude/skills/metica-integration-review`, shows
      "Claude is reviewing…", and turns into the findings when done (result.json read).
- [ ] A recompile while it runs: the step still shows it running and picks up result.json after.
- [ ] Blockers: each an open row (detail, fix, Open file); ticking Acknowledged passes the step
      once all are ticked; warnings never block. Stop the review kills it.
- [ ] No CLI: the step says so; Build bundle only copies the prompt; pasting it into Claude Code
      in the project folder writes result.json and the step picks it up.
- [ ] Compare with commit: a commit hash there is used as the git base; a bad one is reported.
- [ ] Beta5 copy with the old banner: the review reports the IsTopPriority blocker; unknown build
      warning shown on the step.
- [ ] OneLineDraw (5.4.0), a 6.x game and a standalone game: reviews finish with sensible
      findings (no false blockers on the tool's own patches).
- [ ] macOS: the CLI is found from a Hub-started Unity (short PATH).

### Game additions to carry over (GD SDK)

- [ ] OneLineDraw (GD 5.4.0): the step lists the AdsManager hooks, the Adjust
      `AdImpressionAppLovin` lines (adapted, `MeticaMaxAdInfo.From(meticaAd)`), the logs (tagged,
      unticked) and the edited rewarded-failed retry (by hand). Carry → it compiles, the lines sit
      where the hint said, `MeticaMaxAdInfo.cs` is written, and a second Carry changes nothing.
- [ ] An unmodified GD SDK: the step doesn't show.
- [ ] A game with a displayed handler (`OnAdDisplayedEvent`): the Metica unit gets an
      `On…ShowSuccessEvent` handler and its subscription.
- [ ] Untick everything but logs → passes; a code line left unticked → asks to tick or skip.
- [ ] Compare → Replace with original on an AppLovin unit with uncarried lines: the dialog warns.
- [ ] On device with Metica on: the hooks and the Adjust ad-revenue event fire.

### Commit the tool install (Home)

- [ ] Fresh install from the git URL: Home shows "Commit the tool install" with both files and
      "Add Metica Integration Tools 0.2.0 (<hash>)"; Commit → only those two files committed; the
      section goes away.
- [ ] Update (lock entry deleted, re-resolved): "Update Metica Integration Tools to …".
- [ ] Another package also uncommitted in manifest.json: it's listed, Commit asks first.
- [ ] Not a git repo / only someone else's package change: nothing shown.

### Performance events (Analytics)

- [ ] Add GD Performance Tracker → it installs, GD_PERFORMANCE_TRACKER shows on Android and iOS
      (from the genre creator; the row's button if not).
- [ ] Prefab row: Scene dropdown lists the enabled Build Settings scenes; Add puts GDPerfTracker in
      the boot scene without closing the open one; the row turns done.
- [ ] GD SDK 5.x: Add to RemoteConfigManager → compiles, ConfigurePerformanceTracking runs after the
      fetch (check the Console with the three Firebase keys set).
- [ ] loadTime / perfStats: pick a script + function → the calls land at its end and compile (a game
      asmdef gets the genre runtime reference); a value-returning function without a final return
      says to copy instead. Copy the code puts the snippet on the clipboard.
- [ ] On an Android device: loadTime and perfStats show in the Metica logs.

### iOS build target

- [ ] iOS project: Metica SDK step passes without Android (note instead), the xcframework gets
      iOS ticked, no Enable iOS switch; MAX step and Android build setup pass with a note.
- [ ] Switch to Android: those steps ask for the resolve / build rows again.

### Compare

- [ ] Optional "Compare with original GD SDK" step: opens the window, can be skipped in one
      click, and the flow carries on.
- [ ] Compare window: clicking a file shows its diff; filters (Metica / Tool / All) work;
      Open project file / Open original work; release picker shows when the version is
      unreadable.
- [ ] Replace with original: asks first; a changed file goes back to the original (line
      endings kept) with a copy in MeticaIntegrationBackups/Replaced/<time>/; a missing file is
      added back; the list re-scans and the file is gone from it.
- [ ] Delete (added files only, in place of Replace): asks first; file and .meta copied to
      MeticaIntegrationBackups/Deleted/<time>/, then deleted; the list re-scans.
- [ ] Ticks: tick several files (and tick-all in the bar); ticking keeps the list's scroll and
      the diff shown; Replace only when all ticked are changed/missing, Delete only when all
      are added, both off for a mix (with the hint); one confirm for all; filter change drops
      ticks that are no longer shown.

### Metica v1

- [ ] Metica v1 code step lists the v1 lines, and passes once they are gone.
- [ ] File rows show name + count, folder faded below; clicking a row opens its lines.
- [ ] Hover Comment / Remove on a file and on a single line; Remove on a file asks first;
      "by hand" lines have no buttons; Unity recompiles after, and any leftover shows as a
      compile error.
- [ ] Metica SDK step removes old Metica from both Package Manager (`com.metica.unity`) and
      Assets, then adds 2.45.6, and the project compiles.
- [ ] MeticaSdk scene object warning shows, and clears once the object is deleted.

### GD SDK 5.0 – 5.2 (device)

- [ ] Interstitial, rewarded, banner and MREC show through Metica.
- [ ] Revenue events fire (Firebase, Adjust, AppMetrica).
- [ ] 5.0 consent patch: `MeticaConsentSettings` is in the consent list and consent reaches Metica.
- [ ] 5.0.0 – 5.0.1 banner (hand-ported, the riskiest): shows, hides, reloads, and respects
      other banners' priority.

### Standalone (device)

- [ ] Banner and MREC start at the positions set in MeticaAdsConfig.
- [ ] Metica banner auto-refreshes (no `startAutoRefresh … BANNER not found` in logcat), GD SDK
      and standalone.
- [ ] `MeticaAdsManager.LoadInterstitial()` / `LoadRewarded()` load an ad, and do nothing
      when one is already loaded.
- [ ] MREC with MRec Offset (e.g. Bottom, (0, -140)) lands in the same place as the game's
      MAX MREC, on Android and iOS; `RepositionMRec(position, offset)` moves it.

### Standalone game-code patches (a custom-SDK game with MAX)

- [ ] Init patch: pick script + function; UseMetica added; MAX → `_Max`, AdMob → `_AdMob`;
      compiles; with the switch on, Metica starts and MAX doesn't; off, MAX + AdMob as before.
- [ ] Interstitial / rewarded / banner / MREC patches: calls switch on UseMetica; the game's
      close and reward handlers run after a Metica ad (reward granted once, game resumes).
- [ ] Rename: ShowMax… → Show… with every caller; skipped and reported when wired in a scene.
- [ ] `isMaxInitialized`-style warnings appear where they should.
- [ ] Revenue step: subscription before Initialize, empty handler, warning while empty.
- [ ] Runtime: `ShowRewarded` onClosed after close and after a failed show (not compiled
      against the Metica SDK yet).

### Standalone revenue on the native thread

- [ ] Interstitial / rewarded revenue reaches Firebase, Adjust and AppMetrica while the ad is
      still open (check logcat timestamps vs ad close), with no "can only be called from the
      main thread" errors.
- [ ] Banner / MREC revenue still reported.

### Analytics Integration (custom SDK game, and a GD SDK 5.x game)

- [ ] Steps 1–3: Metica SDK (Android libraries resolved), abstractions (.tgz download →
      Packages/ + manifest), genre creator #v2.1.1; the project compiles after each; each
      commits on its own.
- [ ] "Pick .tgz instead…" works with a local copy.
- [ ] Step 4: Create stays disabled until the name is valid and Excel chosen; name error under
      the field while typing; files + `<Game>Analytics.asset` after the compile; App Id / Api
      Key / App Token written to the asset; Enable Metica Logs on.
- [ ] Step 4: game name prefilled from Player Settings (e.g. "Anti Stress Game" → AntiStressGame);
      Adjust App Token prefilled (GD: AdjustConfiguration; custom: AdjustConfig in code / Adjust
      prefab); Metica App ID / API Key prefilled from MeticaSettings (build target's platform) or
      MeticaAdsConfig; typing (even clearing) wins; values land in the asset.
- [ ] Secret fields show a Show / Hide text button (genre step and Metica settings step).
- [ ] Step 6, custom SDK: startup script written (or skipped when the game does it); on device,
      install once, sessionStart every launch.
- [ ] Step 6, GD SDK: no script — `<Game>Analytics.Initialize()` at the top of
      AnalyticsManager.Initialize(); an old MeticaAnalyticsStartup.cs is deleted; compiles.
- [ ] Step 5, GD SDK: install (first launch) and sessionStart in the GetAdid callback after
      UpdateAdjustInfo; a file wired by the earlier version gets just those lines; on device,
      install once, sessionStart every launch, both after the Adjust ID.
- [ ] Add Genre Creator's commit includes ProjectSettings.asset (METICA_ANALYTICS); no
      MeticaIntegrationBackups file left uncommitted.
- [ ] Step 5: GD SDK — AdjustAnalyticsNetwork.cs patched and compiles; custom SDK — the
      Adjust.InitSdk file found / picked; .asmdef reference added when inside one.
- [ ] On device: Adjust callbacks carry `muid`; the genre asset gets the Adjust ID.
- [ ] Genre creator 2.0.0 installed: step 3 says it's older than 2.1.0; Update to v2.1.1 moves the
      manifest entry and it compiles.
- [ ] Send the Firebase instance ID — GD SDK 5.0–5.2 (in `Initialize`) and 5.3+ (in
      `CheckAndFixDependenciesAsync`), and a custom SDK game: the lines go first in the
      dependencies-available block and compile; on device the log / Adjust callbacks carry
      `firebase_app_instance_id` and Metica events carry `firebaseAppInstanceId` (empty only before
      Firebase answers). A game without Firebase Analytics passes with a note.
- [ ] Step 7 passes only with Gradle 8.6, JDK 17, Kotlin and AGP 8.4.0 set.

## Known issues

None open.
