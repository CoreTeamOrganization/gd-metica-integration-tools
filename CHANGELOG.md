# Changelog

## Unreleased

- Ads integration, GD SDK, "Patch the existing SDK files": **load, show and revenue logs in the AdMob
  and AppLovin ad-unit scripts** (AdmobInterstitial / Rewarded / Banner / CollapsibleBanner / MRec /
  AppOpen, ApplovinInterstitial / Rewarded / Banner / MRec / Appopen). A log goes in only where the
  loaded callback, show function or revenue callback has none. The revenue log has the Metica units'
  form, `<Ad type> revenue paid - AdUnit: …, Revenue: …, Network: …` plus `, Placement: …` for
  interstitial and rewarded, built from what the callback passes to AdRevenueInfo; one in another form
  (6.x's interstitial and rewarded have no placement) is reworded. AppLovin rewarded gets an
  `OnAdLoadedEvent` handler that only logs. The eleven scripts join the modified-file check. Checked on
  every stock release, 5.0.0–6.2.5, and on six local games: complete after one run, a second run
  changes nothing.
- Remote Metica switch: **the dropdowns start on defaults** — Decided by **Firebase MainAdNetwork**,
  Remote switch **New MainAdNetwork** (was "Implement new"; asked only where old UseMetica code is
  found), Remote value **JSON (AdsSettings)** — so Apply works with nothing picked; "Pick one…" is
  gone. The same in the Remote Switch window (custom SDK games too).
- **Metica's AB Assignment library** as a second way to decide Metica or MAX, one per game: **Decided by**
  — Firebase MainAdNetwork (the default) or AB Assignment library — in the Remote Metica switch step and the
  Remote Switch window; picking the other converts it. GD SDK: the package (`com.abassignment.unity`, pinned in
  `MeticaTargetVersion.asset`, 2.3.0) through Package Manager, `MeticaABAssignment.cs` next to the SDK's Metica
  code (Initialize with MeticaConfiguration's keys, every fetch reported, the group at ads init, MAX given the
  user id Metica gets and the id linked with ReportCustomId, the ads-init outcome reported), AdsManager's pick as
  one line, and interstitial / rewarded placements tagged with the group. Preferences and RemoteConfigManager
  are left alone. Standalone: the window sets it up; `MeticaRemoteConfig` gets `ExternalSwitch` /
  `PlacementTagger` hooks and `MeticaAdsManager` tags its placements (both templates updated), and the fetch
  handler gets a `ReportRemoteConfig` line. Checked on every stock release, 5.0.0–6.2.5: fresh, converted from
  MainAdNetwork and back (identical to the MainAdNetwork result), idempotent, and the modified-file check
  calls it patched; both runtime files compile against the library.
- Ads integration, GD SDK, "Patch the existing SDK files": **AdMob events off the Unity main thread**.
  `AdNetworkAdmob`'s `MobileAds.RaiseAdEventsOnUnityMainThread = true` (6.x) becomes `false` (5.x
  already has it), and the init handler it then gets off the main thread is queued onto
  ThreadDispatcher (6.2.5's reads `Time.realtimeSinceStartup`, which would throw). In `AdmobRewarded`,
  every call of the reward callback (and of a dismissed one a game added) that an AdMob event reaches
  goes through `ThreadDispatcher.Enqueue` — the `Show` handler and any other handler giving the reward
  (on close, an `…Reward…` event, a lambda); a handler the tool can't follow is listed to check by hand.
  Stock AdMob code already dispatches, so stock 5.x is unchanged and 6.x changes only in
  `AdNetworkAdmob`. Both files join the modified-file check.
- Ads integration, GD SDK: **everything about the remote switch moved into the "Remote Metica switch"
  step**, on every version — the `MainAdNetwork` enum and preference, the switch in RemoteConfigManager
  (its Parameter / JSON and Keep both / Implement new dropdowns), RemoteConfiguration's field, and
  AdsManager reading `MainAdNetwork` with the GameData event and the log (in place of v5's placeholder,
  the 6.0–6.2.0 build-time flag, or the 6.2.1+ `UseMetica` bool). "Patch the existing SDK files" keeps
  the Metica plumbing only; on v5 it writes the Metica network with AppLovin still chosen, so each step
  compiles on its own, and on 6.x it no longer touches AdsManager (it used to add only a `using` there,
  leaving the switch half done on 6.0–6.2.0 when the next step was skipped). The switch goes in whole
  or not at all. The Remote Switch window runs the same step, so its separate Prepare is gone. The
  final files are unchanged: checked on every stock release, 5.0.0–6.2.5, for all four switch forms.
- Gradle row: Unity's bundled Gradle now passes when it is 8.6 or newer (Unity 6 bundles 8.13); it was
  always red on the bundled Gradle.
- Metica SDK step: files a game put inside an old Metica SDK folder (analytics abstractions, or anything a
  Metica release doesn't have) are listed, and removal asks first: **Move to Assets** (into one new
  "Moved from MeticaSdk" folder, GUIDs kept) or **Delete with old SDK**.
- Metica ad units: only the formats the Applovin section has an ID for (of Interstitial, Rewarded, Banner,
  MRec) are copied and checked — a game without MRec no longer shows Metica fields as empty.
- Remote switch, JSON (AdsSettings): `RemoteConfiguration` gets an empty `MainAdNetwork` string field,
  so `DefaultRemoteSettings` and Firebase → Remote → ClipboardJson carry the key. Left empty (its
  tooltip says so): the in-app `AdsSettings` must not change a device. Converting to Parameter removes
  it; a JSON project patched earlier shows it as missing in the patch step, and Apply adds it.
- Remote Switch window, GD SDK 6.x (6.0.0–6.2.5) without the Ads integration: **Prepare** adds only
  what the switch needs — the `MainAdNetwork` preference and enum, and `AdsManager` reading it (in
  place of the build-time flag, or of the `UseMetica` bool on 6.2.1+) and sending it in `GameData` —
  with the Ads integration's own edits, then the switch's dropdowns show. Other projects missing
  them are still sent to the Ads integration. Home has a third card, **Remote Switch**, that opens
  the window and says where the project stands. README: the v6 table row for 6.2.1+ said "nothing".
- New **Remote Switch** window (GameDistrict → Metica → Remote Switch…, and the window's ⋮ menu):
  the remote switch on its own. GD SDK: the patch step's two dropdowns and patch, nothing else — it
  refuses, saying why, until the MainAdNetwork preference and AdsManager's read are in. Custom SDK:
  updates `MeticaRemoteConfig.cs` to the tool's version (confirm, backup) and gives the fetch-handler
  lines for Parameter / JSON with a Copy button. The dropdown code moved into `RemoteSwitchPatch`, shared.
- Standalone: the generated `OnMeticaAdRevenue` stub now says `info.Format` is the
  `AdFormat` enum (Interstitial, Rewarded, Banner, MRec) and must not be compared to MAX's
  `"INTER"` / `"BANNER"` strings; the integration review flags that mistake. A custom SDK game
  logged every Metica impression to Adjust and AppMetrica with the wrong format this way.
- Patch step no longer gets stuck on "PersistRemoteToggles doesn't log the remote switch" when
  the old `MainAdNetwork.Set(...)` line already has a hand-added `Remote Switch saved: ` log
  next to it. Verify now flags an old line only while its log marker is absent — the same rule
  Apply uses — so it can't report a patch Apply has nothing to do for. Same fix for AdsManager's
  "as main AdNetwork" log check.
- Repo created. Ads Integration wizard moved in from `Monetization-SDK-Unity`'s
  `Assets/MeticaIntegrationTool/`, repackaged as `com.gamedistrict.metica-integration-tools`.
  - `MeticaPaths.ToolRoot` now resolves via `PackageManager.PackageInfo.FindForAssembly`
    instead of scanning `Assets/` — required once the tool no longer lives there.
  - Target SDK version pinning now reads a per-project override
    (`Assets/MeticaIntegrationToolsSettings/MeticaTargetVersion.asset`) if the project has
    created one, falling back to the packaged default — a shared, often-read-only package
    install is the wrong place to hand-edit a per-project setting.
  - `RemoveToolStep` now removes the package via `Client.Remove(...)` (Package Manager)
    instead of `AssetDatabase.DeleteAsset` on its own folder — the old approach only made
    sense when the tool was a plain Assets folder. *(Since replaced by `ToolRemover`, below.)*
  - `GradleVersionStep`, `KotlinTemplateStep`, `GradleTemplateEditor` moved to
    `Editor/Shared/Gradle/` — shared with the Genre Creator flow once it lands, so only one
    place owns `baseProjectTemplate.gradle`.
- Genre Creator moved in from `gd-analytics-genre-creator`, verbatim — still its original
  ad-hoc window, not yet rebuilt as wizard steps.
  - `Runtime/` (`AnalyticsEventData`, `GDMeticaAnalytics`, and their asmdef) kept their
    exact original name, namespace (`GameDistrict.MeticaAnalytics`) and script GUIDs —
    existing games already have generated code and saved references against them.
  - Editor-only genre code (`GenreCreator/`, `MeticaSymbolInstaller`, `PerformanceTrackerPrompt`)
    renamed into the shared `GameDistrict.MeticaIntegrationTools` namespace — safe, since
    nothing outside the package references an editor script by name.
  - Added `GameDistrict.MeticaAnalytics.Runtime` to the Editor asmdef's references
    (`GenreExcelParser` reflects on `typeof(GDMeticaAnalytics)`), and
    `com.unity.nuget.newtonsoft-json` to `package.json`.
  - Menu moved from `GameDistrict/Metica Analytics/Create New Genre...` to
    `GameDistrict/Metica/Genre Creator...`, alongside Ads Integration.
  - **Known gap, not yet fixed:** `PerformanceTrackerPrompt`'s `[InitializeOnLoad]` popup
    now fires for Ads-only projects too, not just Genre Creator ones. Fold into a Genre
    wizard step when the window is rebuilt (next phase), instead of a package-wide prompt.

- Genre Creator's window rebuilt as wizard steps, matching Ads Integration's UX.
  - Extracted `MeticaStepWizardWindow` (`Editor/Shared/`) from `MeticaIntegrationWindow` —
    the generic verify/sign-off/review-gate/log engine, unchanged in behavior. Both windows
    are now this shell plus their own step list and header; `MeticaIntegrationWindow` itself
    was refactored onto it (mechanical extraction, not a rewrite — the Ads flow's own logic,
    including the GDSDK/standalone step-list switch, is unchanged).
  - New `GenreWizardWindow`, at `GameDistrict/Metica/Genre Creator...` (moved off
    `GenreCreatorWindow`, which keeps its logic but lost its menu item — it opens only from
    the wizard's last step now): `GradleVersionStep`, `GradleJdkStep` (new), `KotlinTemplateStep`
    — all shared with Ads — then `PerformanceTrackerStep`, then `GenreDefinitionStep`.
  - New `GradleJdkStep` (`Editor/Shared/Gradle/`): points `gradleTemplate.properties`'
    `org.gradle.java.home` at a JDK 17+ install, enabling Custom Gradle Properties Template
    the same way `KotlinTemplateStep` enables Custom Base Gradle Template — by copying
    Unity's own default rather than guessing `android.useAndroidX`/`enableJetifier`. Reads a
    JDK's version from its own `release` file, mirroring how `GradleVersionStep` reads
    Gradle's version from `gradle-launcher-*.jar` rather than invoking a binary.
  - **Fixed the known gap above:** `PerformanceTrackerPrompt`'s package-wide
    `[InitializeOnLoad]` popup is gone, replaced by `PerformanceTrackerStep` (Genre wizard
    only, explicit Verify/Apply, `Client.Add` deferred and progress-barred like
    `RemoveToolStep`'s `Client.Remove`).
  - New `GenreDefinitionStep`: not a one-time setup step like the ones before it (there is no
    "wrong" number of genres) — always verifies, and its button opens `GenreCreatorWindow`
    for as long as the game keeps adding genres.
  - **New known gap:** `MeticaSymbolInstaller` still runs as a package-wide
    `[InitializeOnLoad]` installer rather than a step. *(The claim first made here, that it
    was harmless for an Ads-only project, was wrong — see the fix below.)*

- Fixed: `MeticaSymbolInstaller` added `METICA_ANALYTICS` whenever `Metica.SDK` was loaded,
  so in an Ads-only project it would switch on the Metica SDK's own analytics code without
  the `MeticaAnalyticsAbstractions` assembly that code needs, and the Metica SDK stopped
  compiling. It now requires both assemblies.
- Fixed: `GenreExcelParser` lost its `using GameDistrict.MeticaAnalytics;` when editor code
  moved to the `GameDistrict.MeticaIntegrationTools` namespace, so `typeof(GDMeticaAnalytics)`
  no longer resolved and the whole Editor assembly failed to compile.
- Step messages trimmed, in both windows:
  - A step shows a one-line summary, its **first** problem only (with a "+N more" count),
    and short status notes.
  - New `MeticaStep.Why`: the longer explanation, shown with the remaining problems under a
    **Why?** foldout that starts closed. Every step's explanatory `HelpBox` moved there, so
    `DrawBody` is back to interactive controls only.
  - Steps that checked many things (patch core files, ad units, standalone runtime) now report
    one count line ("3 of 13 patches missing.") with the per-item lines under Why?.
- Tool removal is no longer a step at the end of the Ads flow (`RemoveToolStep` deleted).
  New `ToolRemover`: **GameDistrict → Metica → Remove Integration Tools…**, also in both
  windows' ⋮ tab menu (`MeticaStepWizardWindow` implements `IHasCustomMenu`). Refuses while
  `Assets/MeticaGenres/` has genres, since they inherit from `Runtime/`. Otherwise deletes
  `Assets/MeticaIntegrationToolsSettings/` and calls `Client.Remove`.
- New `PackageRequests.Track`: waits on a Package Manager request by polling from
  `EditorApplication.update`, the documented pattern, instead of a `Thread.Sleep` loop on the
  main thread. Used by `ToolRemover` and `PerformanceTrackerStep`.
- `Editor/Ads/README.md` brought up to date: menu path, pinned target version, MAX 8.1.0+ /
  Moloco 4.3.1+, the package location and tool removal.
- Fixed: added the 68 missing `.meta` files (every Ads/Shared script, the templates, the
  folders, `package.json`, the READMEs). A git-installed package is read-only, so Unity
  ignores any asset without a committed `.meta` — the Ads window would not have existed in a
  project that added this package by git URL. Fresh GUIDs; nothing references these by GUID.

- Stock copies of the GD SDK files the tool edits: `Tools~/ExportStockFiles.ps1` exports every
  non-beta v5.x.y release (15, v5.0.0 to v5.5.0) into `Editor/Ads/Stock/` — 49 unique files
  plus `manifest.json` (version → the Version string it reports → path → stored file).
- Modified-file check (`ModifiedFileCheck`, no UI yet): reads the GD SDK version from
  `MonetizationInitializeOnLoad.cs` (5.0.0 reports `"5.0.0-beta5"`) and classifies each file
  the tool patches as stock / patched / modified / missing, ignoring line endings and trailing
  whitespace. "Patched" is worked out by running the real patch code on the stock copy in
  memory (`SourcePatcher.InMemory`, `MeticaPatchSet`), so hand-written code that merely
  contains the tool's marker strings shows as modified. Wrapper files are compared with the
  tool's own templates; `MeticaAdsHooks.cs` is skipped, since it is meant to be edited.
- Fixed patching on GD SDK 5.0.0–5.2.0. Checked on all 15 releases in memory: every patch now
  applies, and a second run changes nothing.
  - `MonetizationConfigurationsPath`: anchors after `AppMetrica` when there is no `InApps`
    (5.0.x).
  - `MonetizationPreferences.UseMetica`: anchors after `SessionCount` when there is no
    `RestorePurchaseOnce`, and uses the one-argument `Preferences` constructor where that is
    all the SDK has (before 5.3.0; its `Get()` already defaults to false).
  - The `OnAdRevenuePaidEvent` main-thread dispatch is skipped, and no longer required by the
    patch step, where the event does not exist (before 5.3.0).
- Fixed: on GD SDK 5.0.0–5.3.5 the patch step wrote code that did not compile.
  `PersistRemoteToggles` subscribed to `RemoteConfigManager.OnFetchCompleteWithSuccess`, which
  only exists from 5.3.6. Before that it now subscribes to `OnFetchComplete` (no arguments)
  instead — the same event `CreateAndUpdateConfig` uses there. Found by compiling each release
  with the patches applied in Unity; the text-only anchor checks could not see it.
- One window instead of two, rebuilt with UI Toolkit to the new design (phase A):
  **GameDistrict → Metica → Metica Integration…** opens Home, which picks Ads Integration or
  Genre Creator. The old Ads Integration and Genre Creator menu items and windows are gone.
  - Header (Home, breadcrumb, GD Monetization SDK chip, ⋮ menu), stepper with done / current /
    review / skipped / locked dots (done and skipped steps can be revisited), one step per
    screen (problem line with "+N more", notes, action row with one yellow primary, Skip /
    Un-skip, Why?, review panel with the diff command), finished screen with skipped steps,
    footer (Re-check everything, Reveal backups, Reset sign-offs, the change log).
  - Step engine moved out of the window into `MeticaFlow` (no UI); `AdsFlow` and `GenreFlow`
    hold the step lists. Sign-offs are unchanged (same keys), so progress carries over.
  - The "Existing async init" dropdown moved from the window header into the patch step.
  - Steps' own controls are described, not drawn (`MeticaStep.Controls` → `StepButton`,
    `StepToggle`, `StepChoice`) and the window renders them in the theme: secondary
    buttons, a switch, a dropdown. `DrawBody` and IMGUI are gone from the steps.
  - "Change target version…" shows only until the Metica SDK is imported.
  - The review panel's diff command and Copy button are hidden for now
    (`ShowDiffCommand`, kept, not removed).
  - New tab icon: a black bolt on a yellow tile — the wide logo was unreadable at 16 px.
- The Metica key steps now take the keys in the step instead of leaving the asset empty:
  - Metica ads config (standalone): App ID and API Key fields, written into
    `MeticaAdsConfig.asset` on create; the MAX SDK key is copied from AppLovinSettings.
  - Metica settings asset (GD SDK): Android App ID / API Key, plus iOS when Enable iOS is on,
    written into `MeticaSettings.asset` on create.
  - After creating, the fields show the asset's values. The Create action disappears once
    the asset exists, and **Save keys** only shows while a field differs from the asset
    (re-checked as you type).
  - "Open …" buttons renamed **Select MeticaAdsConfig / MeticaSettings / AdUnitsSettings**;
    they select the asset and ping it in the Project window.
  - `MeticaAdsConfig.MeticaSdkLogging` now defaults to on (Metica's own SDK logs).
  - Blank keys show one warning line ("App ID and API Key are empty — fill them in before
    you build.") and never block the step. New `VerifyResult.Warning`, `StepText`,
    `AssetKeyFields`.
- New first step **AppLovin MAX version**, only while MAX is missing or below 8.1.0
  (`MeticaStep.Applies` leaves a step out of the run when it has nothing to do). Mandatory —
  the old "my Metica version supports this MAX" tick is gone.
  - Installs the MAX version in `MeticaTargetVersion.asset` (new `maxVersion`, 8.1.0 by
    default): AppLovin's Unity plugin package from their GitHub releases.
  - Two actions, like the Metica SDK: **Remove MAX x** first — keeping
    `Assets/MaxSdk/Mediation` (adapters) and `AppLovinSettings.asset` (SDK key) — then
    **Download and import MAX 8.1.0**, so each is its own change to review and commit.
- New last step **Dependencies & troubleshooting** replaces "Dependencies and Moloco version",
  "Gradle 8.6 or later" and "Kotlin in the base Gradle template" in both Ads runs. One optional
  checklist that never blocks; each row is green or red and opens to its fix (`StepItem`):
  - Moloco — only if the project has it; fix each platform's adapter to 4.3.1.0.
  - Gradle 8.6 — **Download Gradle 8.6…** picks a folder, downloads `gradle-8.6-all.zip`, unzips
    it and sets it in External Tools with "Gradle installed with Unity" off. On Gradle 8+,
    **Fix dexing property** changes MAX's `android.enableDexingArtifactTransform` (still in
    MAX 8.1.0 and 8.2.0) to `android.useFullClasspathForDexingTransform`.
  - JDK 17, Kotlin (added on its own now, `GradleTemplateEditor.AddKotlin`), AGP 8.4.0
    (`GradleTemplateEditor.BumpAgp`).
  - The Genre Creator flow keeps its separate Gradle / JDK / Kotlin steps until its rework.
- Resolving Android libraries is now part of each SDK step, not a step of its own ("Resolve
  libraries" removed). New `AndroidDependencies`: reads every `*Dependencies.xml` in Assets
  (Metica, MAX, mediation networks, Firebase…) and checks each declared `group:artifact` reached
  `mainTemplate.gradle` — generic, nothing hardcoded per SDK.
  - The **Metica SDK** and **AppLovin MAX** steps don't pass until every declared library is
    resolved; after an import their action becomes **Resolve Android dependencies** (EDM Force
    Resolve), turning Custom Main Gradle Template on first if it is off.
  - Metica SDK step also takes over **Enable iOS** and the AndroidX / Jetifier checks.
  - The MAX step stays in the run after an upgrade (until done), so the resolve happens there.
  - The troubleshooting step's Moloco row gains a Resolve button.
- `OnAdRevenuePaidEvent` stays invoked directly — the patch step no longer wraps it in
  `ThreadDispatcher.Enqueue`, and undoes that wrap where an earlier run added it (live lines only;
  a commented-out copy is left alone).
- Fixed: "Download Gradle 8.6…" unzipped Gradle but did not set it — the path was written through
  `AndroidExternalToolsSettings`, which did not persist it. The Gradle step now reads and writes
  Unity's own preferences (`GradleUseEmbedded`, `GradlePath`) and confirms the write.
- Fixed: the JDK row accepted any folder (it showed green with "version unknown" and wrote that
  folder into `org.gradle.java.home`, which breaks the build). A folder without `bin/java` is now
  refused, a bad `java.home` shows red, and an installed JDK 17+ (JAVA_HOME, External Tools,
  Adoptium / Oracle / Corretto / Microsoft / Zulu folders) is offered as **Use JDK … at …**.
- Moloco row: green or red by the active build target's platform only.
- API Key fields are masked, with an eye button to show them.
- Fixed: after Reviewed, the window could stop refreshing for good. Deferred work used
  `EditorApplication.delayCall`, which Unity drops when any other editor code's delayCall throws,
  and a "refresh queued" flag then stayed set. It now runs on the next `EditorApplication.update`.
- Fixed: a later SDK adding libraries un-did an earlier step's sign-off — each SDK step now only
  checks the libraries declared under its own folder (`Assets/MaxSdk`, `Assets/MeticaSdk`).
- GD SDK 5.3.0 is now the minimum (`GdSdkVersion`). On an older version the Metica SDK step
  stops with "GD SDK x isn't supported — needs 5.3.0+." and the Home card says so. The
  wrapper files do not compile against the 5.0–5.2 ad-unit base classes (checked in Unity);
  5.3.0–5.5.0 all compile with the patches and wrappers. Results in `Editor/Ads/README.md`.
- Fixed: Metica ad revenue never reached Adjust. `AdjustAnalyticsNetwork.GetAdSource` maps only
  APPLOVIN and ADMOB and returns null otherwise, so every Metica revenue event went out as
  `new AdjustAdRevenue(null)` and Adjust dropped it (seen in Draw-One-Puzzle: Adjust revenue
  below actual once Metica was on). The patch step now adds
  `AdPlatforms.METICA => "applovin_max_sdk",` after the APPLOVIN line — Metica mediates through
  MAX. The line is only added to the stock shape (APPLOVIN arm ahead of the `_ =>` default);
  otherwise the step says what to add by hand. The step's check fails while METICA has no
  source; any non-null mapping a game added itself counts as done, a null one does not.
  `AdjustAnalyticsNetwork.cs` added to the stock copies (3 variants across v5.0.0–v5.5.0).
- Commit each step from the window (`StepCommit`). Under **Reviewed — next step** the review
  panel lists the step's changed files (its paths plus `.meta`), with a prefilled summary and
  description and a Commit button. Commits only those files (`git commit --only`, other
  staged work is left staged), never pushes, never skips hooks. Works when the Unity project
  sits in a subfolder of the repository. A done step revisited still offers it; once a step
  is committed it isn't offered again. Warns when `gradleTemplate.properties` holds this
  machine's `org.gradle.java.home`.
- Fixed: finishing the patch step (then leaving and re-focusing Unity) sent the run back to
  "Add the wrapper files". The window re-checked before Unity had compiled the patch, the
  wrapper step's "MeticaConfiguration compiled" check failed, and a failed check drops the
  sign-off. Checks for a compiled type now tell "not compiled yet" (`ScriptCompile.Pending`:
  Unity importing/compiling, or a script under the step's folder newer than the last compile)
  from "does not compile", and wait instead (`VerifyResult.Wait`): the step shows "Waiting for
  Unity to compile…", keeps its sign-off, and the window re-checks when any compile finishes,
  failed ones included. Applies to the wrapper, Metica SDK, Metica settings, ad units and
  standalone runtime/config checks.
- Fixed: on GD SDK v6.2.x Metica hung at init (seen in Lawn Care, v6.2.3). The wrapper step
  wrote its own `Ads/Metica/MeticaInitializer.cs`; the SDK's async `AdNetworkMetica`
  (namespace `Monetization.Runtime.Ads`) then resolved `MeticaInitializer` to it instead of
  `Analytics.MeticaInitializer`, and its Task shim `InitializeAds()` set the in-flight guard
  before calling `InitializeAdsWithCallback()`, which saw the guard and never called
  `MeticaSdk.Initialize`.
  - The tool's `MeticaInitializer` is now v5 only: skipped when the project already declares a
    `MeticaInitializer` (any namespace) or has an `AdNetworkMetica` of its own; the step says
    why. On v6.2.x the wrapper step now verifies with nothing to do.
  - `InitializeAds()` removed from both `MeticaInitializer` templates (GD SDK and standalone);
    `InitializeAdsWithCallback` is unchanged.
  - The wrapper step fails if a tool-written `MeticaInitializer` sits next to an async
    `AdNetworkMetica`, explaining the shadowing — delete the tool's file to fix a project hit
    by this.
- Compare with original GD SDK (step 1 of handling games that changed the SDK themselves).
  - The stock copies now cover every code and text file of every v5 and v6 release (23
    releases, 510 unique files, 1.7 MB), not just the 16 files the tool patches. Manifest
    format 2: path -> stored copy -> releases. `Tools~/ExportStockFiles.ps1` reads each git
    blob once.
  - New window (GameDistrict > Metica > Compare with original GD SDK..., the ⋮ menu, and a line
    on Home): changed / added / missing files with their diffs, filtered by Metica (changed
    lines mention Metica), Tool (exactly this tool's output) or All. Read-only.
  - The release compared with is the one whose declared `Version` matches; nothing else
    decides. Picked by hand only when the declared string matches no release.
  - Fixed: v6.2.x was read as GD SDK 5.5.0 - `BaseVersion = "5.5.0"` comes first and the
    version regex had no word boundary.
- Metica v1 (custom SDK and GD SDK projects):
  - The Metica SDK step now finds every other Metica before adding the target: another
    version anywhere under Assets, Metica v1 (`com.metica.unity`) or 2.x (`com.metica.sdk.unity`)
    in the Package Manager or embedded under Packages, and v1's `MeticaSdkConfiguration.asset`.
    One dialog lists everything, it is all removed, then the target is added.
    `com.metica.analytics.abstractions` and this tool are never touched (`MeticaInstalls`).
  - New step "Metica v1 code", before the Metica SDK step, only in a project that has or had
    v1: every line of game code still using the v1 API, file by file with a jump-to-line button
    and what replaces it; passes when none are left. It never edits code. Detection uses names
    that exist in v1 and nowhere in Metica 2.45.2 (checked against its source: 0 false hits
    in 68 files), ignoring comments and strings (`MeticaV1Code`).
- GD SDK 5.0.0 – 5.2.0 supported (minimum lowered from 5.3.0). The wrapper step picks, per file,
  a version that fits the project's own ad-unit classes: `Templates/Pre530/` (generated from the
  5.3.0+ templates by `Tools~/MakePre530Templates.py`; banner for 5.0.0 – 5.0.1 hand-ported from
  that SDK's ApplovinBanner). New patch on 5.0 – 5.2: `MeticaConsentSettings` added to
  `ConsentManager`'s fixed consent list (it skips until Metica is initialized; AdNetworkMetica
  applies consent right after init). Patch tests pass on all 15 v5 releases; compiled in Unity
  2022.3 batchmode with 0 errors on 5.0.0, 5.0.1, 5.0.2, 5.1.0, 5.1.1, 5.2.0, and re-checked on
  5.3.0 and 5.5.0.
- New optional first step "Compare with original GD SDK" (GD SDK flow): counts what the project
  changed, opens the Compare window, skip or sign off in one click.
- Standalone: banner and MREC start positions are now in MeticaAdsConfig ("Ad positions":
  Banner position, default Bottom; MREC position, default Center — the previous hard-coded
  values, so nothing moves until someone changes them). Applied when the units are created;
  RepositionBanner / RepositionMRec still move them at runtime. Checked by compiling the whole
  standalone runtime with the Metica 2.45.2 and MAX sources.
- Standalone: `MeticaAdsManager.LoadInterstitial()` / `LoadRewarded()` — load at a moment the game
  chooses. Optional: the runtime already loads at start, after each close and after a failed
  load. They do nothing before Metica is ready, without an ad unit id, or when an ad is
  already loaded (so a ready ad is never replaced).
- Fixed: "Reviewed — next step" (and Re-check, Skip) sometimes did nothing until the window
  was reopened. A re-check queued just before a script reload left a private "refresh queued"
  flag set — Unity keeps private fields across a reload, but not the update tick that clears
  the flag. The flag (and `_busy`) are now `[NonSerialized]` and reset in `OnEnable`, and
  "Reviewed — next step" shows the next step at once.
- Metica v1 code step: each file is now a row with its name and v1 line count, and its folder
  faded underneath. Hover a file to **Comment** out or **Remove** all its v1 statements, or open
  it and hover a single line. The whole statement is taken (multi-line calls and lambda
  subscriptions included); lines that steer code (`if` / `else` / `return` …), fields and
  members, and block headers are left for a hand edit and say so. Remove on a whole file asks
  first. The file's pre-tool copy is kept in the backup folder.
- Standalone: interstitial and rewarded revenue now reach `MeticaAdsHooks.OnAdRevenue` straight
  from Metica's callback, no longer through `ThreadDispatcher` (banner and MREC, on the game
  screen, still go through it). Interstitial and rewarded revenue arrive on Metica's
  native thread (`RevenueCallbackDelivery.NativeThread`) while the ad has Unity paused; the
  dispatcher held them until the ad closed, so a kill mid-ad lost the event — the reason for
  the native thread in the first place. Handlers keep SDK calls inline and send Unity work
  (PlayerPrefs, MonoBehaviours) through `ThreadDispatcher.Enqueue`. Documented on the hook.
- Standalone: custom MREC position — `MeticaAdsConfig.MRecOffset` shifts the MREC from its
  position by x/y dp (points on iOS), and `MeticaAdsManager.RepositionMRec(position, offset)`
  does it at runtime. The anchor is worked out from the screen size in dp (Android's exact
  density; a dpi estimate elsewhere) and placed with Metica's x/y API, the same way games
  already place a MAX MREC (FrustratingPuzzle: bottom, 140 dp up). No size option: an MREC is
  always 300 × 250 and Metica 2.45.2 cannot resize one.
- **Removed the Genre Creator**: `Editor/Genre/` (the Genre flow, `GenreCreatorWindow` and its
  codegen, `PerformanceTrackerStep`, `GenreDefinitionStep`, `MeticaSymbolInstaller`) and
  `Runtime/` (`GDMeticaAnalytics`, `AnalyticsEventData`, their asmdef). The window is Ads
  Integration only; Remove Integration Tools no longer checks for genres. Breaking for games
  with generated genres (`Assets/MeticaGenres`): they lose their base classes and the
  `METICA_ANALYTICS` define installer, so they must stay on `#v0.1.0`. The shared Gradle
  steps stay (Troubleshooting uses them).
- **Analytics Integration** flow (GD SDK below 6.2.0, or a custom SDK), on Home next to Ads —
  one step per change, each reviewed and committed on its own:
  1. Add Metica v2.45.2 — the Ads flow's install, Android libraries resolved.
  2. Add Metica Analytics Abstractions — .tgz downloaded into `Packages/`, `file:` entry in
     manifest.json; or pick a local .tgz.
  3. Add Genre Creator v2.0.0.
  4. Create genre files — game name + Excel schema (sheet dropdown only with several sheets), plus
     optional App Id / Api Key / App Token; the genre creator's own code writes the files
     (called by name — it has no public API); the step verifies the scripts, the compile and
     `<Game>Analytics.asset`, writes the filled fields to it and turns Enable Metica Logs on.
     The Create button stays disabled until the name and Excel file are valid; the name error
     shows under the field as it is typed.
  5. Connect Adjust to Metica — `muid` / external device id before `Adjust.InitSdk`, Adjust ID
     handed to the genre asset after it. GD SDK `AdjustAnalyticsNetwork.cs`, or the custom
     SDK's file.
  6. Start Metica analytics — a startup script in Assets/MeticaGenres: Initialize, install (first
     launch), sessionStart; skipped when the game's own code already does it.
  7. Set up the Android build — Gradle 8.6, JDK 17, Kotlin, AGP 8.4.0, required.
  Add Genre Creator also commits ProjectSettings.asset (it adds METICA_ANALYTICS there).
  The Troubleshooting rows moved to `AndroidBuildRows`, shared by both flows.
- Step commits: **Commit and push** next to Commit, and a **Push** button on a committed step
  while its branch has unpushed commits. Pushes the current branch only (sets origin as
  upstream the first time), never forced.
- Backups (`MeticaIntegrationBackups/`) now carry their own `.gitignore` (`*`), so the undo
  copies never show up as uncommitted changes. Existing backup folders get it on the next re-check.
- Metica SDK target is now **2.45.6** (was 2.45.2). Since 2.45.5 its minimum AppLovin MAX is 8.0.1, so the
  AppLovin MAX step now only shows below **8.0.1** (was 8.1.0) and installs 8.0.1 there. Games
  already on MAX 8.0.1+ keep their MAX. A project's own MeticaTargetVersion override still wins.
- Metica banner templates (GD SDK 5.3+, 5.0.2–5.2, standalone): banner auto-refresh is now
  turned on **after** `MeticaSdk.Ads.CreateBanner`. Before, it was started for a banner that did
  not exist yet (Metica logs `startAutoRefresh called but BANNER not found`) and, the status
  being cached, never started again. The 5.0.0–5.0.1 banner already had the right order.
  Projects that already have the wrapper files keep the old ones until they are rewritten
  (Overwrite existing files) or edited by hand.
- Dependencies & troubleshooting (and the Analytics build setup): an opened row that is not
  done now says what can go wrong without it — Moloco (dependency resolution), Gradle 8.6 and
  the MAX dexing property, JDK 17, Kotlin ("Metica SDK might not initialize without it"), AGP.
- Install from `main`: `https://github.com/CoreTeamOrganization/gd-metica-integration-tools.git`
  (no branch suffix) now gets everything that was on `v1-migration`. Package version 0.2.0.
  README: install, update (packages-lock.json) and version-override notes.
- Standalone (non-GD-SDK) Ads flow: six optional steps at the end that patch the game's own
  ads code — **Patch: start Metica or MAX** (pick script + function; `UseMetica` from the remote
  switch; MAX code → `<Function>_Max`, AdMob → `<Function>_AdMob`), **Patch: interstitial /
  rewarded / banner / MREC calls** (call-level `if (UseMetica) { Metica } else { MAX }`, the
  game's MAX close / reward handlers called from Metica's callbacks, "Max" dropped from patched
  function names when safe) and **Patch: Metica ad revenue** (`MeticaAdsHooks.OnAdRevenue` →
  an empty `OnMeticaAdRevenue(AdRevenueInfo)`). Backed up, reviewed and committed per step.
  Anything it can't place safely (brace-less ifs, `#if`, shared locals, lambda handlers) is
  reported for a hand edit instead of guessed.
- Standalone runtime: `MeticaAdsManager.ShowRewarded(placement, onComplete, onClosed)` — the new
  `onClosed` runs when the ad closes (or fails to show), reward or not.
- Compare window: **Replace with original** puts the original GD SDK file back over a changed
  one, or in place of a missing one — one file at a time, after a confirm, with the current
  file copied to `MeticaIntegrationBackups/Replaced/<time>/` first.
- Compare window: **Delete** for files the original GD SDK doesn't have (in place of Replace
  with original) — after a confirm, with the file and its .meta copied to
  `MeticaIntegrationBackups/Deleted/<time>/` first.
- Compare window: a tick on every file, and a bar above the list (tick all, count, Replace,
  Delete) to act on several at once with one confirm. An action is offered only when every
  ticked file allows it — added files only delete, changed / missing ones only replace, so a
  mix allows neither.
- Metica SDK step: when the project fails to compile for want of the analytics abstractions
  package (compile errors naming Metica's abstractions, or METICA_ANALYTICS in Player settings
  without the package — seen on GD SDK v5 games), the step says so and offers **Add analytics
  abstractions** (downloads com.metica.analytics.abstractions-1.0.0.tgz into Packages/ and adds
  it to the manifest, like Add package from tarball), **Pick the .tgz…** and **Open download
  folder**. The download tries a second Drive copy if the first fails.
- Wrapper files step (GD SDK): finds members a game added by hand to the SDK's base classes
  and interfaces (e.g. an abstract `RefershBanner()` on BannerAdUnit) that the wrapper, written
  for the original SDK, lacks — the CS0534 / CS0535 that otherwise stops the build. Running the
  step adds a compiling, do-nothing stub for each method (backed up first) and keeps warning
  until it's filled in, naming the game's own implementation to copy from. Properties and
  events are reported for a hand edit. Checked clean against every GD SDK release 5.0.0–6.2.5.
- iOS projects: Android libraries are checked and resolved only while Android is the build
  target. On iOS the Metica SDK and AppLovin MAX steps note it instead of asking for a switch to
  Android (pods resolve when Xcode builds), the gradleTemplate.properties checks and the
  Analytics flow's Android build setup are skipped the same way, and Enable iOS is always on
  (the switch is hidden). Switching to Android later asks again.
- Analytics Integration, GD SDK games: no startup script any more. **Start Metica analytics**
  initializes `<Game>Analytics` at the top of `AnalyticsManager.Initialize()` (and deletes a
  `MeticaAnalyticsStartup.cs` left by an earlier version); **Connect Adjust to Metica** sends
  install (first launch) and sessionStart inside `AdjustAnalyticsNetwork`'s `GetAdid` callback,
  right after `UpdateAdjustInfo`, so both carry the Adjust ID — and adds just those lines to a
  file wired by the earlier version. Skipped when the game's code already sends them. Custom-SDK
  games keep the startup script. Checked on every GD SDK release 5.0.0–6.0.1 (syntax).
- Create genre files: the game name starts as Player Settings' product name in one word
  (spaces and symbols dropped). Fields renamed **Metica App ID**, **Metica API Key** and
  **Adjust App Token**, and prefilled from the project — the Adjust token from GD SDK's
  AdjustConfiguration, an `AdjustConfig("…")` in code or the Adjust prefab / scene; the Metica
  keys from MeticaSettings (the build target's platform) or MeticaAdsConfig. Typing wins. Once
  the asset exists, **Fill empty fields from the game** fills any blank one.
- Secret fields: the eye icon is now a **Show** / **Hide** text button.
- Per-step commit: `git add` / `commit` / `status` run with `-c core.safecrlf=false -c
  core.longpaths=true` (this call only, the repo's config untouched), so "LF will be replaced by
  CRLF" can't block a commit and deep SDK paths (the Metica xcframework) can be staged on
  Windows. A failure now shows git's real error, not its first warning line.
- Per-step commit also takes the .meta of every folder above the step's files (e.g.
  `Assets/MeticaAds.meta` for the standalone runtime, `…/Ads/Metica.meta` for the GD wrapper) —
  a new folder's .meta was left uncommitted. Only changed ones are committed.
- Moloco row: separate floors — Android adapter 4.3.1.0, iOS adapter 4.3.0.0 (was 4.3.1 for
  both). Only the build target's fix is enabled (iOS fix off on Android, and the other way).
- New optional step **Game additions to carry over** (GD SDK flow, after Wrapper files): each
  AppLovin unit is compared with the original release, method by method, and every line the game
  added (an Adjust ad-revenue call, its own AdsManager hooks, logs) is listed with where it goes in
  the Metica unit — show → show, hidden → hidden (inside its ThreadDispatcher lambda), reward,
  revenue, loaded / failed, displayed → OnAdShowSuccess (handler and subscription added). Tick
  the lines to carry; logs are tagged and left unticked. Lines using MAX's ad info are adapted
  (`arg2.NetworkName` → `meticaAd.networkName`, a whole AdInfo → `MeticaMaxAdInfo.From(meticaAd)`,
  a new helper file) and go in with a TODO. Edited stock lines, and lines the tool can't place,
  are listed to add by hand. Only shown when the game added something; AdMob units aren't read.
- Compare: "Replace with original" on an AppLovin unit warns when its game-added lines aren't in
  the Metica unit yet.
- Home: **Commit the tool install** — while adding or updating the tool has left
  `Packages/manifest.json` / `packages-lock.json` uncommitted, Home offers a prefilled commit
  ("Add Metica Integration Tools <version> (<hash>)", or "Update … to …") with Commit / Commit and
  push. Other uncommitted package changes in those files are listed, and need a confirm to go along.
- Analytics: new optional step **Performance events (perfStats, loadTime)** — GD Performance
  Tracker in five rows: add the package (its define follows from the genre creator), put the
  GDPerfTracker prefab in the boot scene, switch it from remote config (GD SDK: patched into
  `RemoteConfigManager.CreateAndUpdateConfig`; custom SDK: copy the code), and send loadTime /
  perfStats from a function the developer picks (or copy the code). Everything goes through the
  genre asset's own calls (genre creator 2.0.0), which add the base fields.
- MainAdNetwork instead of the UseMetica bool preference, for a fair Metica vs MAX split. GD SDK:
  `MonetizationPreferences.MainAdNetwork` ("GDPrefs_MainAdNetwork": Unassigned / MAX / Metica, enum
  `MainAdNetwork`), set by PersistRemoteToggles only when the fetched AdsSettings has UseMetica;
  AdsManager reads it once at ads init (Metica only for Metica) and sends GameData { MainAdNetwork }.
  Firebase stays `UseMetica: true / false`. Projects on the bool (this tool's earlier patch, GD SDK
  6.2.1+'s own) are moved over by the patch step; every user starts Unassigned. GD SDK 6.0–6.2.0:
  the Remote Metica switch writes the same, plus the GameData event. Standalone:
  `MeticaRemoteConfig.MainAdNetwork` (new key, so users start Unassigned) and GameData through
  `MeticaAdsHooks.OnEvent` once per session — rewrite the runtime to get it. Analysis notes in the
  Ads README.
- Metica ad units: only Interstitial, Rewarded, Banner and MRec are copied from the Applovin section
  into Metica's in AdUnitsSettings. App-Open (and any other format) is left out; one already there
  from an earlier copy is reported, and the next copy takes it out.
- MainAdNetwork logs (GD SDK). AdsManager's "Using Metica / AppLovin as main AdNetwork" line now
  ends with the stored value, e.g. `(Unassigned)` — GD 6.x had it without (5.x already had it).
  PersistRemoteToggles logs `Remote Switch saved: <value> as pref`, or, for a fetch without
  UseMetica, `Remote AdsSettings has no UseMetica, MainAdNetwork stays <value>`. Already-patched
  projects get both from the patch step. Standalone: the "Remote switch stored" log no longer says
  "It takes effect next session".
- Removed the "Remove the unused async init path" step and the "Existing async init" (Callback /
  Async) choice on the patch step. The async plumbing it deleted is unused but harmless, and on
  GD SDK 6 the step could break the build (it did not check the SDK's own AdNetworkMetica).
  Async plumbing a project has is now always left alone.
- GD SDK 5.0.0 – 5.0.1 banner: when nothing in the project's AdsManager sets `IsTopPriority`
  (outside comments) — GD SDK 5.0.0-beta5 commented that loop out — the Wrapper files step writes
  `Pre530/MeticaBanner.Before502.NoPriority.cs.txt`, whose load handler calls
  `AdsManager.ShowBanner()` instead of waiting for `IsTopPriority`. The banner that waited never
  showed there. A MeticaBanner already written that way is flagged, and the step's action fixes it
  in place (the rest of the file kept).
- Metica ad units (GD SDK 6): only the build target's platform is copied and checked. An iOS
  game no longer fails on empty Android IDs (and the other way round); Metica's other-platform
  values are left as they were.
- New optional last step in both Ads runs, **Integration review**: builds
  `MeticaIntegrationReview/<time>/` (git-ignored) — scenario and GD SDK version (unknown builds
  flagged), the code shape that picked the templates, each wrapper's template, every step's own
  check, the GD SDK against its original release (diffs and originals), the git diff since before
  the integration — installs the `metica-integration-review` skill (`Skills~/`) into the game's
  `.claude/skills/`, and runs the Claude Code CLI on it (`claude -p`, read-only except the bundle
  folder). The skill traces each format, finds a writer for every value the Metica code waits
  for, compares with the game's AppLovin units, and writes `result.json`; the step lists the
  findings and passes when no blocker is left unacknowledged. Copy prompt when the CLI isn't
  installed.
- Analytics: genre creator v2.1.1 (2.1.0 added `UpdateFirebaseInfo`; an older one is flagged with Update).
  New step **Send the Firebase instance ID**, as GD SDK 6.2.6 does: once Firebase's dependencies are
  available, `GetAnalyticsInstanceIdAsync()` → Adjust global callback parameter
  `firebase_app_instance_id` (like the muid) and `UpdateFirebaseInfo` on the genre asset, so every
  Metica event carries `firebaseAppInstanceId`. GD SDK: `FirebaseAnalyticsNetwork.cs`; custom SDK: the
  file calling `FirebaseApp.CheckAndFixDependenciesAsync()`, or Copy the code.
- Standalone: `MeticaRemoteConfig.ShouldInitialize` logs the saved pref once per session when ads initialize —
  `MainAdNetwork = <Unassigned / MAX / Metica> from saved pref → <Metica / AppLovin> this session` (a warning, so it prints
  with logging off). Rewrite the runtime to get it.
- Remote switch: Firebase's `AdsSettings` now carries `"MainAdNetwork"`, a string with the same three
  words the app stores and reports — `"Unassigned"`, `"MAX"`, `"Metica"` — instead of only the
  `"UseMetica"` bool.
  - GD SDK: `PersistRemoteToggles` calls the new `RemoteConfigManager.PersistMainAdNetwork`, which
    reads the string from the fetched JSON (a fresh object per fetch: JsonUtility cannot read an enum
    by name, and `m_Configuration` keeps the last fetch's value when a later one lacks the key),
    matches it against the `MainAdNetwork` enum's names ignoring case and outer spaces, and saves the
    enum's own spelling. `"Unassigned"` is saved too — it takes a device back out of the test, which
    was not possible before. A value that is none of the three is refused: nothing saved, error log
    `Remote MainAdNetwork "…" is not one of Unassigned, MAX, Metica, MainAdNetwork stays …`.
  - **New, or keep both.** A first-time integration gets that code and nothing about `UseMetica`,
    with no question (and no `UseMetica` field on `RemoteConfiguration`). A project that has the
    old remote switch code — any earlier form of `PersistRemoteToggles`: the bool preference of GD
    SDK 6.2.1+ and this tool's first patch, this tool's `UseMetica`-only lines with or without
    logs — is asked in the patch step, never decided for: **Keep both** (one more line and a small
    `EarlierUseMetica` method, so `"UseMetica": true / false` still counts when `MainAdNetwork`
    isn't there — a game already live on it keeps working; with both keys `MainAdNetwork` wins) or
    **Implement new** (`MainAdNetwork` only). Until one is picked, Apply patches does the rest and
    leaves the remote switch alone. A project that kept both can move to Implement new later.
    Lines a game added inside `PersistRemoteToggles` stay. Compare counts either form as the tool's.
  - The "no switch" log is now `Remote AdsSettings has no MainAdNetwork, MainAdNetwork stays …`;
    Keep both logs `Remote AdsSettings has the old UseMetica key, not MainAdNetwork: …` when it
    falls back.
  - Standalone: `MeticaRemoteConfig.Apply(string)` (`"Unassigned"` / `"MAX"` / `"Metica"`, any casing;
    returns false and logs an error for anything else; empty changes nothing) and
    `ApplyAdsSettings(json)` for the same `AdsSettings` JSON, with the `UseMetica` fallback.
    `Apply(bool)` stays. Rewrite the runtime to get them.
  - Checked in Unity 2022.3 against JsonUtility: a build with the bool reads `"UseMetica":"Metica"`
    as false and stores MAX — hence a new key, never a string under `UseMetica`; such builds ignore
    `MainAdNetwork`, so both can sit in `AdsSettings` while they are live.
- Remote switch, where the value is: a new **Remote value** dropdown in the patch step — **Parameter**
  (`MainAdNetwork` is a Firebase parameter of its own, String; with Keep both, `UseMetica` too, Boolean)
  or **JSON (AdsSettings)**. Always asked before the switch is written (a first-time integration too).
  The Parameter version reads `GetRemoteValue<string>("MainAdNetwork")` and counts it only when it came
  from the fetch (`RemoteValue.Source == FetchSource.RemoteValue`, there in every release), so an in-app
  default never assigns a user; Keep both reads `GetRemoteValue<bool>("UseMetica")` the same way. Logs:
  `Remote config has no MainAdNetwork parameter, MainAdNetwork stays …`, `Remote config has the old
  UseMetica parameter, not MainAdNetwork: …`.
- Converting: once the switch is in place, both dropdowns stay in the step and show what the code has;
  picking the other option converts it — Parameter ↔ JSON, Keep both ↔ Implement new, or both — on Apply
  patches (the step says `Convert the remote switch: … Apply patches to convert, or set the dropdown
  back.` until then). A `PersistMainAdNetwork` changed by hand isn't converted, it is reported.
- The old remote switch code is also found when a game sets the `UseMetica` bool preference from a
  parameter (`MonetizationPreferences.UseMetica.Set(GetRemoteValue<bool>("UseMetica").Value)`).
