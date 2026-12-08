# Metica Integration Tool

Editor wizard that adds **Metica for ads** (Smart Floors through MAX mediation) to a game
running GD Monetization SDK **v5.3.0 or newer**, or to a game with no GD SDK at all
(standalone). See [Supported GD SDK versions](#supported-gd-sdk-versions).

Open it from **GameDistrict → Metica → Metica Integration…**, then **Ads Integration** on
the Home screen.

The wrapper sources are taken from GDSDK `v6.2.4`.

## How it behaves

- **Verification is the source of truth.** Every step is re-checked against the real
  project each time the window is focused, so it is safe to close it, let Unity recompile,
  or come back next week.
- **Steps are gated twice.** A step stays locked until the one before it both *verifies*
  and is *signed off* by you. Once a step verifies it stops and shows a review panel — what
  to look for, and a `git diff` command scoped to exactly the files it touched, copyable to
  the clipboard. Nothing else runs until you press **Reviewed**.

  Sign-offs live in `EditorPrefs`, keyed per project, so they survive a domain reload and
  closing the window. They are a review record, not a substitute for verification: if a step
  later stops verifying, its sign-off is discarded and you review it again. **Reset
  sign-offs** in the header replays the whole run without touching the project.
- **Each step can be its own commit.** Under **Reviewed — next step** the review panel has a
  commit section: the files git reports as changed under the step's paths (and their
  `.meta` files), a prefilled summary (`<flow>: <step title>`) and description, and a
  **Commit** / **Commit and push** buttons. Only those files go into the commit
  (`git commit --only`) — anything else you have staged stays staged. Hooks always run. Push
  only happens when asked: the current branch, to its upstream (or origin, set as upstream the
  first time), never forced. A done step you revisit still offers its commit; once a step is
  committed through the tool it shows a **Push** button instead while the branch has unpushed
  commits, and nothing once it is pushed (the commit hash is kept in `EditorPrefs`, cleared by **Reset
  sign-offs**). Nothing to commit, no git, or no repository: the panel says so in one line.
  Installing the tool itself is committed from Home (**Commit the tool install**), see the main README.
- **Everything is idempotent.** Each source edit is guarded by a marker, so running a step
  twice changes nothing.
- **Nothing is guessed.** When a patch anchor is not found the step reports exactly what to
  add by hand instead of editing blind.
- **Originals are backed up** to `<project>/MeticaIntegrationBackups/` before the first
  change — outside `Assets`, so Unity never imports them.
- **One problem at a time.** A step shows a one-line summary, its first problem and short
  status notes. Any further problems and the longer explanation sit under a **Why?**
  foldout that starts closed.

## Two runs

The tool looks for the GD Monetization SDK and picks a run from what it finds.

**With the GD SDK** — nine steps, below (ten while AppLovin MAX is below 8.0.1). Metica is
wired into the ads layer that is already there.

**Without it** — four steps (five with the MAX step). There is nothing to patch, no remote flag
and no async path, so those steps do not exist. Instead the tool writes a self-contained Metica
ads runtime to `Assets/MeticaAds/`:

| # | Step | What it does |
|---|---|---|
| – | AppLovin MAX version | as below — only while MAX is below 8.0.1 |
| – | Metica v1 code | as below — only in a project that has or had Metica v1 |
| 1 | Metica SDK | as below, including resolving its Android libraries |
| 2 | Metica ads runtime | Writes fourteen files to `Assets/MeticaAds/` and waits for them to compile |
| 3 | Metica ads config | Creates `Resources/MeticaAdsConfig.asset` with the App ID and API Key typed into the step; the MAX SDK key is copied from AppLovinSettings |
| 4 | Dependencies & troubleshooting | as below |
| 5 | Patch: start Metica or MAX | Optional. Pick the script and the function that start AppLovin MAX. Adds `public static bool UseMetica` to that class, set first thing from `MeticaRemoteConfig.ShouldInitialize(MeticaAdsConfig.Load())`; the function's MAX statements move to `<Function>_Max()`, its AdMob statements to `<Function>_AdMob()`, and in their place `if (UseMetica) { MeticaAdsManager.Initialize(); <Function>_AdMob(); } else { <Function>_Max(); <Function>_AdMob(); }`. Everything else stays. A local used only by MAX code moves with it; code inside `#if`, a non-void or coroutine function, or a local shared by both sides is left for a hand edit |
| 6 – 9 | Patch: interstitial / rewarded / banner / MREC calls | Optional, one step per format. Lists every game function that makes the format's MAX calls (untick to leave one on MAX). Ready checks become `(UseMetica ? MeticaAdsManager.HasX(false) : MaxSdk.IsXReady(id))`; each run of MAX calls becomes `if (UseMetica) { Metica } else { MAX }` — the game's checks around it stay. Metica's close / reward callbacks call the game's own MAX `OnAdHiddenEvent` / `OnAdReceivedRewardEvent` handlers (rewarded: `ShowRewarded(placement, onComplete, onClosed)`). Create / destroy / position / refresh calls stay MAX-only. Load, display and click callbacks are not mapped. Patched functions with "Max" in the name are renamed with every call (`ShowMaxInterstitial` → `ShowInterstitial`), unless the name is taken, used by another class, or wired in a scene / prefab — then it is reported. Warns about flags like `isMaxInitialized` guarding a patched call |
| 10 | Patch: Metica ad revenue | Optional. `MeticaAdsHooks.OnAdRevenue += OnMeticaAdRevenue;` right before `MeticaAdsManager.Initialize()`, and an empty `OnMeticaAdRevenue(AdRevenueInfo info)` with a TODO for the game's own reporting |
| 11 | Integration review | Optional, as in the GD SDK run — see [Integration review](#integration-review) |

The ad units, ad network and initializer are the GD SDK's, unchanged in everything that
faces Metica. What they leaned on the SDK for — the ad unit base classes, the logger,
`AdRevenueInfo`, the thread dispatcher — is written alongside as small stand-ins under the
same names, so the code reads the same in both places.

A game calls one class:

```csharp
MeticaAdsManager.Initialize();
MeticaAdsManager.ShowInterstitial("level_end");
MeticaAdsManager.ShowRewarded("double_coins", ok => { if (ok) Grant(); });
MeticaAdsManager.ShowBanner();
```

and edits one, `MeticaAdsHooks`, to plug its own analytics and consent in:

```csharp
MeticaAdsHooks.OnAdRevenue    = info => MyAnalytics.LogAdRevenue(info);
MeticaAdsHooks.HasUserConsent = () => MyConsent.PersonalizedAdsAllowed;
```

Both are optional — leave them unset and ads still serve.

`OnAdRevenue` is **not always on the main thread**: interstitial and rewarded revenue arrive
on Metica's native thread as the ad pays (Unity is paused then), so the event is sent even if
the app dies before the ad closes. Banner and MREC revenue (on the game screen) comes on the
main thread, through `ThreadDispatcher`. Analytics SDK calls (Firebase, Adjust, AppMetrica) are
fine there; anything touching Unity (PlayerPrefs, MonoBehaviours) goes through
`ThreadDispatcher.Enqueue(() => …)`.

Banner and MREC start where `MeticaAdsConfig` says (**Ad positions**: banner Bottom, MREC
Center by default); `MeticaAdsManager.RepositionBanner` / `RepositionMRec` move them at runtime.
**MRec Offset** shifts the MREC from its position in dp (points on iOS), x right, y down —
Bottom with (0, -140) puts it 140 dp above the bottom edge, and `RepositionMRec(position, offset)`
does the same at runtime. An MREC is always 300 × 250: Metica 2.45.2 has no MREC size API.

**Metica is off by default.** `MeticaRemoteConfig` is the remote on/off switch: the config
asset is created with **Use Remote Switch** on and **Default Use Metica** off, so Metica
stays off until the game calls `MeticaRemoteConfig.Apply("Metica")`. Feed it from whatever remote
config the game already has, after each fetch:

```csharp
// The same AdsSettings JSON GD SDK games use: {"MainAdNetwork":"Metica"}
MeticaRemoteConfig.ApplyAdsSettings(FirebaseRemoteConfig.DefaultInstance.GetValue("AdsSettings").StringValue);

// Or a value of your own: "Unassigned", "MAX" or "Metica". Empty (no such key) changes nothing.
MeticaRemoteConfig.Apply(myRemoteConfig.GetString("MainAdNetwork"));
```

The value is one of three words, in any casing: `Metica`, `MAX`, or `Unassigned` (which takes the
device back out of the test). Anything else is refused — nothing is stored, and an error is logged
with the three valid values. `ApplyAdsSettings` also still reads the earlier `{"UseMetica":true}`
when `MainAdNetwork` isn't there, and `Apply(bool)` is still there for a remote config with a
true / false flag.

The value applies from the **next** session — Metica initializes long before a remote fetch
returns, so the network is persisted and read at boot, the same trade the GD SDK makes with
`MonetizationPreferences.MainAdNetwork`. So a first install runs its first session without
Metica. Unticking **Use Remote Switch** makes Metica always on. What is stored is the main ad
network, `MeticaRemoteConfig.MainAdNetwork`: `Unassigned` until `Apply` is called, then what remote
config said; at the first ads start of a session it is reported through `MeticaAdsHooks.OnEvent` as
`GameData` { `MainAdNetwork` } — wire `OnEvent` before ads start.

> **Warning:** if the game never calls `MeticaRemoteConfig.Apply`, Metica never runs.

## Reading the Metica vs MAX test (MainAdNetwork)

Every session sends `GameData` with `MainAdNetwork` — `Unassigned`, `MAX` or `Metica` — read once
when ads start, so it always names the network that served that session. (GD SDK: AppMetrica, and
Firebase from 5.3; standalone: `MeticaAdsHooks.OnEvent`.) The stored value changes only when a
fetch carries the switch, and takes effect the session after.

**The switch in Firebase.** `"MainAdNetwork"`, a string with the same three words the app stores and
reports — either a **parameter** of its own (type String), or a field of the **`AdsSettings` JSON**,
as picked in the Remote Metica switch step (below):

| Firebase says | The device stores | Next session |
|---|---|---|
| `Metica` (parameter `MainAdNetwork` = `Metica`, or `{"MainAdNetwork":"Metica"}`) | `Metica` | Metica |
| `MAX` | `MAX` | AppLovin MAX |
| `Unassigned` | `Unassigned` — back out of the test | AppLovin MAX, reported as `Unassigned` |
| nothing (no such parameter / key; an in-app default doesn't count) | nothing — it keeps what it has | as before |
| a value that is none of the three (`Mettica`, `true`, `2`) | nothing, and an error log naming the three | as before |

- Casing and outer spaces don't matter (`metica`, `Max`, ` MAX `); the app stores the enum's own
  spelling, so nothing else ever reaches the preference or `GameData`. Paste the value, don't type
  it: Firebase catches broken JSON, not a misspelt word.
- A test: baseline `MAX`, variant `Metica`. Everyone else: nothing, or `Unassigned`.

**The two dropdowns (GD SDK: the Remote Metica switch step).**

| Dropdown | Options | Asked |
|---|---|---|
| **Remote value** | **Parameter** — `MainAdNetwork` is a Firebase parameter of its own (String); with Keep both, `UseMetica` too (Boolean). **JSON (AdsSettings)** (the default) — they are fields of the `AdsSettings` JSON | Always; starts on JSON (AdsSettings) |
| **Remote switch** | **Keep both** — reads `MainAdNetwork`, and the old `UseMetica` when it's missing (one more line and a small `EarlierUseMetica` method; with both, `MainAdNetwork` wins): for a game already live on `UseMetica`. **New MainAdNetwork** (the default) — `MainAdNetwork` only: switch Firebase to it, and keep `UseMetica` there while older builds are live | Only where old remote switch code is found — it reads only `UseMetica`: this tool's earlier patch, GD SDK 6.2.1+'s own, or a game's own line setting that bool preference; starts on New MainAdNetwork. A first-time integration gets New MainAdNetwork |

Nothing is decided from the code: the dropdowns start on the defaults — **Firebase MainAdNetwork**,
**New MainAdNetwork**, **JSON (AdsSettings)** — and Apply writes what they show; pick Keep both or
Parameter first if the game needs them. The
whole switch (preference, `RemoteConfigManager`, `AdsManager`) goes in together. Lines a game added inside `PersistRemoteToggles` stay where
they are.

**Converting.** Once the switch is in place, both dropdowns stay in the step and show what the code
has. Pick the other option — Parameter ↔ JSON, Keep both ↔ New MainAdNetwork, or both at once — and the
step says `Convert the remote switch: JSON (AdsSettings) → Parameter. Apply the remote switch to
convert, or set the dropdown back.`; Apply converts it. A `PersistMainAdNetwork` changed by hand isn't converted
— it is reported, to change by hand. Switching Firebase over is up to the game: convert, ship, then
move the value in Firebase (keep the old one too while older builds are live).

- A build from before this change only knows `UseMetica` and ignores `MainAdNetwork`. While such
  builds are live, Firebase can carry both. Never put a string under `UseMetica`: those builds read
  it as false and switch to MAX.
- Stock GD SDK 6.2.1+ (not patched by this tool) reads only `UseMetica`, from the `AdsSettings` JSON.

**DefaultRemoteSettings (JSON only).** With **JSON (AdsSettings)**, `RemoteConfiguration` also gets an
empty `public string MainAdNetwork;` (with a tooltip), right after `UseMetica` when that is there. So
`DefaultRemoteSettings` shows the field, and **GameDistrict → Monetization → Firebase → Remote →
ClipboardJson** copies `"MainAdNetwork":""` — fill it in Firebase, not in the asset. Leave it empty:
`DefaultRemoteSettings` is the in-app `AdsSettings`, used when Firebase has none, and the switch
doesn't check where `AdsSettings` came from — a value in the asset would be saved after every such
fetch. Empty reads as "no MainAdNetwork", so nothing changes. Converting to **Parameter** removes the
field; a JSON project patched before this shows it as missing, and Apply adds it.

**The remote switch on its own.** The **Remote Switch** card on Home, **GameDistrict → Metica →
Remote Switch…**, or **Remote switch…** in the window's ⋮ menu opens a small window for just this,
without walking the Ads integration:

- **GD SDK games:** the Ads integration's **Remote Metica switch** step, on its own — the same two
  dropdowns and the very same edits (the `MainAdNetwork` enum and preference, the switch in
  `RemoteConfigManager`, `AdsManager` reading it and sending it in `GameData`), and nothing else.
  So stock GD SDK 6.x (Metica already in, the network from a build-time flag or, on 6.2.1+, the
  `UseMetica` bool) gets the switch without the rest of the Ads integration. Every user starts
  `Unassigned` (AppLovin) until a fetch carrying the switch lands; it applies from the next launch.
  It needs the Metica network in `AdsManager` — stock on 6.x; on v5 the Ads integration's patch
  step — and an `AdsManager` the tool knows; otherwise it says why and changes nothing.
- Both get **Decided by** too: the [AB Assignment library](#ab-assignment-library) instead of MainAdNetwork.
- **Custom SDK games:** the game's own fetch code calls `MeticaRemoteConfig`, and the tool never
  edits it. The window brings `Assets/MeticaAds/MeticaRemoteConfig.cs` up to this tool's version
  (after a confirm, with a backup in `MeticaIntegrationBackups/`) and, for the picked **Remote value**
  (JSON by default; for a Parameter, **Keep both** or **New MainAdNetwork**), gives the lines to paste into the fetch
  handler, with a Copy button. Firebase is shown; only a value that came from the fetch counts.

- **Compare per session, not per user**: a user's first session (or the one before a fetch lands)
  is `Unassigned`, later ones `MAX` / `Metica`.
- **Leave `Unassigned` out.** They are served by MAX, but counting them as MAX would grow the MAX
  group with users the test never reached (no network, fetch too late, outside the exposure).
- **Filter by install date** from the test start (e.g. installs 18 Oct – 30 Oct), as before.
- Games on the earlier `UseMetica` bool start every user at `Unassigned` after the update — the
  first sessions after it are not part of either group.

On device (GD SDK, tag SDK): `Using Metica as main AdNetwork (Metica)` once at ads init — or
`Using AppLovin as main AdNetwork (MAX)` / `(Unassigned)`; and after each fetch one of:
`Remote Switch saved: Metica as pref`, `Remote AdsSettings has no MainAdNetwork, MainAdNetwork stays
Unassigned` (Parameter: `Remote config has no MainAdNetwork parameter, MainAdNetwork stays Unassigned`),
or the error `Remote MainAdNetwork "Mettica" is not one of Unassigned, MAX, Metica, MainAdNetwork stays
Unassigned`. A project that kept both also logs `Remote AdsSettings has the old UseMetica key, not
MainAdNetwork: Metica` (Parameter: `Remote config has the old UseMetica parameter, not MainAdNetwork:
Metica`) right before the saved line, when that is what it read.
Standalone: `[Metica] MainAdNetwork = Metica from saved pref → Metica this session` once per session when ads initialize (or `Unassigned` / `MAX … → AppLovin`; with Use Remote Switch off it adds `(remote switch off: Metica always)`), and when a fetch is applied `[Metica] Remote switch stored: MainAdNetwork = Metica` (or `unchanged`), `[Metica] Remote AdsSettings has no MainAdNetwork, MainAdNetwork stays …`, or the same "is not one of" error.

**If the tool will not do it**, `Documentation/Metica-Standalone/` in the
`Monetization-SDK-Unity` repo has the same files as ordinary `.cs` (outside `Assets/`, so
Unity ignores them until you copy them in) next to a runbook for doing the whole standalone
integration by hand.

## AB Assignment library

The other way to decide Metica or MAX: Metica's **AB Assignment** package
(`com.abassignment.unity`, [meticalabs/ab-assignment-unity](https://github.com/meticalabs/ab-assignment-unity)).
It splits devices into **Metica** and **Baseline** (MAX) from one Firebase JSON parameter,
`metica_assignment` — `{"experiment_id":"<studio>_<game>-<YYYYMMDD>-50","metica_percentage":50,"enabled":true}`
— keeps each device's group, and sends its own events (`upliftAssignment`, `upliftConfigFetch`,
`upliftAdsInit`, `upliftCustomIdMapping`) straight to Metica. One per game: **Decided by** in the
Remote Metica switch step (and the Remote Switch window) is **Firebase MainAdNetwork** (the default,
above) or **AB Assignment library**; picking the other converts it.

**GD SDK games** — Apply:

- adds the package to `Packages/manifest.json` through Package Manager, pinned to the version in
  `MeticaTargetVersion.asset` (**2.3.0** by default; needs git). The code waits for it: nothing
  else changes if it can't be added;
- writes `Runtime/Scripts/Ads/Metica/MeticaABAssignment.cs` (rewritten from the tool's template
  whenever it differs, with a backup). At app start it calls `ABAssignment.Initialize` with the
  Metica App ID / API Key of `MeticaConfiguration` (this platform's), links the user id both SDKs get
  (`SystemInfo.deviceUniqueIdentifier`) with `ReportCustomId(…, "sdk_user_id")`, and reports every
  `RemoteConfigManager` fetch (`OnFetchCompleteWithSuccess`; before 5.3.6 `OnFetchComplete`, success
  only) — a value counts only when it came from the server;
- makes `AdsManager` pick through it, one line:
  `var useMetica = MeticaABAssignment.StartAds(out var mainAdNetwork);` — it decides the group,
  gives MAX the same user id (`MaxSdk.SetUserId`, before MAX starts) on the MAX route, and reports
  the network's start and outcome (MAX's init event; on the Metica route `AdNetworkMetica.GetUserGroup`,
  `HOLDOUT_WITH_ERROR` as a forced holdout; `SkippedLowMemory` when the SDK skips MAX on 2 GB
  devices). `mainAdNetwork` is the group as `Metica` / `MAX` (Baseline) / `Unassigned`, so the
  `GameData` event and the log stay as they are. The pick replaces v5's placeholder, the build-time
  flag (6.0.0–6.2.0) or the `UseMetica` bool (6.2.1+), like the MainAdNetwork read;
- tags `AdsManager.ShowInterstitial` / `ShowRewarded`'s placement with the group first
  (`metica|level_end`, `baseline|…`, `unassigned|…`) — unchanged before ads init. Banner and MREC
  placements are not tagged.

`MonetizationPreferences`, `RemoteConfigManager` and `RemoteConfiguration` are not touched; a
MainAdNetwork switch already there stays, unused, so going back is one Apply. Going back to
MainAdNetwork deletes `MeticaABAssignment.cs` and the tags (nothing of the library runs); the
package stays installed. The modified-file check knows this form of `AdsManager` too.

The step blocks on a `Newtonsoft.Json.dll` copy under `Assets` (the package uses Unity's Newtonsoft
package — two copies are a duplicate assembly), and warns on GD SDK 6.0.x, which gives Metica no user
id (Metica makes its own, so Metica-route revenue can't be joined to the group).

**Standalone games** — in the Remote Switch window: **Set up the AB Assignment library** adds the
package and writes `Assets/MeticaAds/MeticaABAssignment.cs`. It plugs into `MeticaRemoteConfig`
(`ExternalSwitch`, `PlacementTagger` — update `MeticaRemoteConfig.cs` and `MeticaAdsManager.cs` from
the window first): `ShouldInitialize` asks the library instead of the stored MainAdNetwork (keep
**Use Remote Switch** ticked), and `MeticaAdsManager` tags Metica's placements. The game's part,
shown with Copy: call `MeticaABAssignment.ReportRemoteConfig(true, value-or-null)` after every fetch
(and `(false, null, "…")` when it fails), tag its own MAX calls with
`MeticaRemoteConfig.TagPlacement(placement)`, call `ShouldInitialize` before `MaxSdk.InitializeSdk`,
and set no other MAX user id. **Remove MeticaABAssignment.cs** goes back to MainAdNetwork.

**In Firebase**: the `metica_assignment` parameter (JSON), no in-app default, and no other Firebase
test deciding Metica. The library's CLI (`tools/` in its repo) builds, checks and publishes the value,
and has `disable` / `enable` for the kill switch (`"enabled": false`: everyone on MAX, groups kept).
A new value applies this session if it lands before ads init, else from the next.

On device: `AB Assignment: group metica, route Metica, experiment "…", source remote_this_session`
at ads init (tag SDK; standalone `[Metica] AB Assignment: …`), then `Using Metica as main AdNetwork
(Metica)`; the library's own lines start with `[ABAssignment]` (`Sent 3 event(s) to Metica (HTTP 202,
route ga)`).

## The steps

| # | Step | What it does |
|---|---|---|
| – | AppLovin MAX version | **Only while MAX is missing or below 8.0.1**, which Metica 2.45.5+ needs; mandatory. Installs the MAX version set in `MeticaTargetVersion.asset` (**8.0.1** by default): AppLovin's own Unity plugin package from their GitHub releases. The old MAX is removed first, like the Metica SDK, keeping `Mediation/` (your adapters) and `AppLovinSettings.asset` (SDK key). Integration Manager as a fallback |
| – | Metica v1 code | **Only in a project that has or had Metica v1.** Lists every line of game code that still uses the v1 API — by names that exist in v1 and nowhere in Metica 2.x (`Metica.ADS`, `using Metica.SDK`, `IsMeticaAdsEnabled`, `InitializeWithResultAsync`, `NotifyAd*`, `ToMeticaAd` / `ToAdInfo`, `MeticaSdk.CurrentUserId`; `MeticaAds` / `MeticaAdsCallbacks` / `MeticaSdk` only in a file that uses a v1 namespace), ignoring comments and strings — with what replaces each. Passes when none are left. Each file is a row (name, count, folder); hover it, or one of its lines, to **Comment** out or **Remove** the v1 statements — the whole statement, multi-line calls and `+= … => { … };` subscriptions included. Lines that steer code (`if` / `else` / `return` …), fields and members, and block headers are left for a hand edit. Done while v1 is still installed, so compile errors point straight at anything left. Also warns about v1's `MeticaSdk` scene object. GD SDK projects get a link to Compare with original GD SDK |
| 1 | Metica SDK | Downloads and imports the **pinned target version** from `meticalabs/metica-unity-package`. Any other Metica is removed first, wherever it is: another version in Assets, Metica v1 or 2.x from the Package Manager (`com.metica.unity` / `com.metica.sdk.unity`, also embedded), v1's `Assets/Metica/Data/MeticaSdkConfiguration.asset` — one dialog lists it all. `com.metica.analytics.abstractions` and this tool are never touched. A project already on it is left alone; any other version is **removed first**, since importing over it leaves the old files behind. Then resolves: External Dependency Manager's Force Resolve pulls every Android library the project's SDKs declare into `mainTemplate.gradle` (turning Custom Main Gradle Template on if needed), and the step only passes once all of them are there. **Enable iOS** also enables the xcframework for iOS |
| 2 | Wrapper files | Writes `AdNetworkMetica` (plain `IAdNetworkService`), `MeticaInitializer` (callback-based init), the four ad units, `MeticaConfiguration`, `MeticaConsentSettings` |
| – | Game additions to carry over | **Only when the game added lines to its AppLovin units**; optional. Compares each AppLovin unit with the original release, method by method (comments, whitespace, usings and Metica v1 code ignored), and lists every added line with where it goes in the Metica unit: show → show, hidden → hidden, reward → reward, revenue → revenue, loaded / failed → loaded / failed, displayed → `OnAdShowSuccess` (the handler and its subscription are added). A tick box per line, unticked; log lines tagged. Lines using MAX's ad info are adapted — `arg2.NetworkName` → `meticaAd.networkName`, a whole `AdInfo` → `MeticaMaxAdInfo.From(meticaAd)` (written next to the units when needed) — and go in with a TODO. A stock line the game edited, a line in a method or block the Metica unit lacks, or one using MAX-only names, is listed to add by hand. Every carried line is marked; the Metica units are backed up; the AppLovin and AdMob units are untouched. Passes when the ticked lines are in and nothing but logs is left; skip it when Metica needs none |
| 3 | Patch the existing SDK files | The Metica plumbing: `AdPlatforms.METICA`, `Tag.Metica`, the settings resource path, `AdRevenueInfo.RevenuePayload`, `AdUnitsConfiguration.Metica`, on v5 the Metica network in `AdsManager` (AppLovin still chosen until step 4 — 6.x ships it, and this step leaves its `AdsManager` alone), and a `METICA` case in `AdjustAnalyticsNetwork.GetAdSource` (`"applovin_max_sdk"`), without which Adjust drops Metica revenue. Nothing about which network serves a user — that is all step 4. And AdMob off the Unity main thread: `AdNetworkAdmob`'s `MobileAds.RaiseAdEventsOnUnityMainThread` goes to `false` (6.x ships `true`; 5.x already has `false`), and where the tool turned it off its `MobileAds.Initialize` handler is queued onto `ThreadDispatcher` (6.2.5's reads `Time.realtimeSinceStartup`, which throws off the main thread); in `AdmobRewarded` every call of the reward callback — and of a dismissed one a game added to `ShowRewarded` — that an AdMob event reaches (the `Show` handler, a close or `…Reward…` event handler, a lambda) goes inside `ThreadDispatcher.Enqueue` unless it already is. A reward handler it can't follow (it calls neither) is listed to check by hand. And the AdMob and AppLovin ad-unit scripts (`AdmobInterstitial`, `AdmobRewarded`, `AdmobBanner`, `AdmobCollapsibleBanner`, `AdmobMRec`, `AdmobAppOpen`, `ApplovinInterstitial`, `ApplovinRewarded`, `ApplovinBanner`, `ApplovinMRec`, `ApplovinAppopen`) log load, show and revenue: a log goes in only where the loaded callback, show function or revenue callback has none, and the revenue log has the Metica units' form — `Rewarded revenue paid - AdUnit: …, Revenue: …, Network: …, Placement: …` (placement for interstitial and rewarded only), with the values the callback passes to `AdRevenueInfo`; a revenue log in another form is reworded to it. AppLovin rewarded has no loaded callback in the GD SDK, so it gets an `OnAdLoadedEvent` handler that only logs. `AdNetworkController` and `AdNetworkAppLovin` are untouched |
| 4 | Remote Metica switch | **Decided by**: Firebase MainAdNetwork or the [AB Assignment library](#ab-assignment-library) — one per game, picking the other converts it. With MainAdNetwork, everything about the switch, on every version, reviewed and committed on its own: the `MainAdNetwork` enum and preference; `RemoteConfigManager.PersistMainAdNetwork`, called after every fetch, saving the remote `"MainAdNetwork"` (`"Unassigned"` / `"MAX"` / `"Metica"`, any casing; a value that is none of the three is refused with an error log; without it nothing is saved — see [the switch in Firebase](#reading-the-metica-vs-max-test-mainadnetwork)), read from a **Parameter** or the **AdsSettings JSON**, as picked in the step — JSON by default (a project with the old `UseMetica` remote code also gets **Keep both** or **New MainAdNetwork**, the default; once in place, either dropdown converts it); and `AdsManager` reading it once at ads init — Metica only for `Metica` — and sending `GameData` { `MainAdNetwork` }, in place of v5's placeholder, the build-time flag on 6.0.0–6.2.0 (its dead `SDKConfiguration` field goes), or the `UseMetica` bool on 6.2.1+. The dropdowns start on the defaults, so Apply works with nothing picked |
| 5 | Metica settings asset | Creates `MeticaSettings.asset` with the App ID and API Key typed into the step — Android, plus iOS when Enable iOS is on. Blank keys are a warning, never a block |
| 6 | Metica ad units | Copies the Applovin App Key and the Interstitial, Rewarded, Banner and MRec ad unit IDs into the Metica section — Metica runs through MAX, so they are the same values. App-Open, and any other format, is left out (Metica serves only those four); one an earlier copy put there is flagged and taken out on the next copy. GD SDK 6 keeps Android and iOS values: only the build target's are copied and checked |
| 7 | Finish up | Teaches the Remove SDK menu about Metica. The Metica on/off switch stays on remote config — there is no local override |
| 8 | Dependencies & troubleshooting | One optional checklist, see below. Never blocks |
| 9 | Integration review | Optional. Claude reviews every change the integration made, see [Integration review](#integration-review) |

### Dependencies & troubleshooting

The Android build fixes Metica can need, one row each. A row is green when set and red when
not; click it for the controls that set it. None of them block the run — many projects build
without them.

| Row | Shows | Fix |
|---|---|---|
| Moloco | only if the project has Moloco | Fix Android adapter → 4.3.1.0, Fix iOS adapter → 4.3.0.0 (rewrites `Dependencies.xml`; Resolve libraries fetches Android, Xcode's CocoaPods iOS). Only the build target's fix is on |
| Gradle 8.6 | always | **Download Gradle 8.6…**: pick a folder, the tool downloads `gradle-8.6-all.zip`, unzips it and points Unity at it with "Gradle installed with Unity" off. Or choose an existing folder. On Gradle 8+, also **Fix dexing property**: MAX 8.0.1 – 8.2.0 write `android.enableDexingArtifactTransform`, which Gradle 8 removed; it becomes `android.useFullClasspathForDexingTransform` (MAX 8.2.1+ already has it) |
| JDK 17 | always | Choose a JDK folder — `org.gradle.java.home` in `gradleTemplate.properties` |
| Kotlin | always | Add the Kotlin plugin and a matching AGP classpath to `baseProjectTemplate.gradle`, turning on Custom Base Gradle Template if needed |
| AGP 8.4.0 | always | Bump `com.android.application` / `library` to 8.4.0 (and an existing buildscript classpath with them) |

Gradle and JDK are editor preferences, per machine; nothing is committed for them.
An optional step has a **Skip this step** button that unlocks the next one without the step
verifying. The skip is remembered, reversible from the same button, and cleared by **Reset
sign-offs**. A step you have finished or skipped stays open: expand it any time to see
where it stands now and run its action again.

## Integration review

The steps check what they know to look for. A build can pass all of them and still not
work: GD SDK 5.0.0-beta5 (a withdrawn release) had the `AdsManager` loop that sets
`IsTopPriority` commented out, so a Metica banner waiting for it compiled, verified, and never
showed. (The Wrapper files step now catches that one: see below.) The optional last step has
Claude read everything instead.

1. **Build bundle and run review** writes `MeticaIntegrationReview/<time>/` at the project root
   (git-ignored, like the backups):
   - `review.md` — the index: scenario, GD SDK version (an **unknown build** — beta, fork,
     withdrawn release — is called out), the base-class shape that picked the templates, the
     template each wrapper came from, every step's own check and the files it touches;
   - `facts.json` — the same as data;
   - `sdk-diffs/`, `sdk-original/` — every GD SDK file that differs from its original release,
     marked "by tool" or not;
   - `git-diff.patch`, `git-log.txt` — the working tree against the commit before the
     integration (the tool's install commit, else the parent of the first commit that added a
     tool-written file, or a commit typed into the step), C#, asmdefs and the ads settings assets;
     untracked C# files are listed.
2. It installs the `metica-integration-review` skill (shipped in `Skills~/`) into the game's
   `.claude/skills/`, and runs `claude -p` in the project folder. Claude may read anything and
   run `git diff / log / show / blame`, and write only inside `MeticaIntegrationReview/`.
3. The skill picks the scenario file (5.0.0–5.0.1, 5.0.2–5.2, 5.3–5.5, 6.0–6.2.0, 6.2.1+,
   standalone, unknown), traces each format end to end, finds the code that **writes** every
   value the Metica code **reads** (nothing writes it → blocker), compares the Metica units with
   the game's own AppLovin units, and writes `result.json` (blockers, warnings, info, each with
   file:line, evidence and fix).
4. The step lists the findings. It passes when there are no blockers, or each one is ticked
   **Acknowledged** (kept per bundle). Without the CLI, **Build bundle only** copies the prompt
   to paste into Claude Code in the project folder; the step picks up `result.json` the same way.

The run is a separate process: it survives a recompile, and **Stop the review** ends it.

### The 5.0.0 – 5.0.1 banner without IsTopPriority

`Pre530/MeticaBanner.Before502.cs.txt` shows on load only `if (IsTopPriority)`, which stock
5.0.0 – 5.0.1 set in `AdsManager.ShowBanner`. When nothing in the project's `AdsManager`
assigns `IsTopPriority` outside comments, the step writes
`Pre530/MeticaBanner.Before502.NoPriority.cs.txt` instead: on load, if the banner is wanted, it
calls `AdsManager.ShowBanner()`, so the game's own `ShowBanner` picks it, shows it and hides the
others (and runs whatever the game added there). An existing `MeticaBanner.cs` that still waits
for `IsTopPriority` in such a project is a problem on the step; running it swaps just that
block.

## Supported GD SDK versions

**5.0.0 and newer.** 5.3.0 – 5.5.0 use the wrapper files in `Templates/`. 5.0.0 – 5.2.0 get
the versions in `Templates/Pre530/` (generated by `Tools~/MakePre530Templates.py`, plus a
hand-ported banner for 5.0.0 – 5.0.1) and one more patch: `MeticaConsentSettings` in
`ConsentManager`'s fixed consent list. The wrapper step picks them by reading the project's
own ad-unit classes, not the version number. On 5.0 – 5.2 the Metica banner / MREC cannot be
repositioned at runtime and the interstitial has no close callback — as that SDK's own
AppLovin units.

How that was checked, on every non-beta v5 release (stock copies in `Stock/`):

| GD SDK | Patches apply (in memory) | Compiles in Unity with the patches + wrapper files |
|---|---|---|
| 5.3.0 – 5.5.0 | ✅ all | ✅ 5.3.0, 5.3.1, 5.3.2, 5.3.3, 5.3.4, 5.3.5, 5.3.6, 5.4.0, 5.5.0 (5.3.0 and 5.5.0 re-checked with the Pre530 change) |
| 5.0.0 – 5.2.0 | ✅ all, plus the consent patch | ✅ 5.0.0, 5.0.1, 5.0.2, 5.1.0, 5.1.1, 5.2.0 — with the `Pre530` wrapper files |

- **Patches apply**: every patch finds its anchor, the patch step's own check passes, and a
  second run changes nothing. Run by the real patch code on the stock copies, in memory.
- **Compiles**: each release exported from its tag, the patches and the GD wrapper files
  applied, Metica SDK 2.45.2 added, then compiled in Unity 2022.3.62f2 batchmode.
- **What differs before 5.3.0** (why 5.0 – 5.2 get the `Pre530` files): no interstitial
  close callback (`ShowInterstitial(string, Action)`), no banner / MREC reposition, no
  `MRecPosition` (the MREC position is a `BannerPosition`), no
  `ConsentManager.AddAndUpdateConsentService`, and `DelayedActionManager.Add` needs an
  `ignoreTimeScale` argument. 5.0.0 – 5.0.1 also have a different banner model (per-unit
  `bannerStatus`, priorities, a private `AdsManager.BannerStatus`), hence the hand-ported
  banner. The current wrappers do not compile there — found by the same Unity compile.

Version differences the patches handle on their own:

| Patch | Before | Instead |
|---|---|---|
| `PersistRemoteToggles` subscription | 5.3.6 | `OnFetchComplete` (no arguments) instead of `OnFetchCompleteWithSuccess` |
| MeticaSettings resource path | 5.1.0 | anchored after `AppMetrica`, since there is no `InApps` |
| `MonetizationPreferences.MainAdNetwork` | 5.3.0 | anchored after `SessionCount`, one-argument `Preferences` constructor (an unset string reads as null, taken as `Unassigned`) |
| `OnAdRevenuePaidEvent` invoked directly (an older `ThreadDispatcher` wrap is undone) | 5.3.0 | nothing to check — the event does not exist |
| Remove SDK menu (Finish up) | 5.2.0 | skipped — `MonetizationRemover.cs` does not exist |

## Getting the Metica SDK

Step 1 installs exactly one version: the one pinned in `MeticaTargetVersion.asset`. The
package ships a default. **Change target version…** copies it to
`Assets/MeticaIntegrationToolsSettings/` as a per-project override, since a git package
install is read-only.

The target has to be among the ten most recent releases at
`https://api.github.com/repos/meticalabs/metica-unity-package/releases?per_page=10`. Asset
names are not assumed — the first file ending in `.unitypackage` is downloaded and imported
interactively, so its contents are visible before anything is written.

The installed version comes from `Assets/MeticaSdk/package.json`. If it is not the target —
older or newer — step 1 refuses to import over it and offers to delete `Assets/MeticaSdk`
first: Unity merges a package import rather than replacing, so files dropped between
versions would survive and still compile.

## The tool never writes async

Metica's callback API matches `IAdNetworkService.Initialize(string, Action)`, so that is all
the tool ever writes. `IAsyncAdNetworkService` only existed because Metica shipped
`InitializeAsync` alone at first, and nothing needs it *added*:

| Project | Has Metica | Has async | Metica switch | What it needs |
|---|---|---|---|---|
| v5.0.0 – v5.5.0 | no | no | — | the full install (steps 1–3, 5–8) |
| v6.0.0 – v6.2.0 | yes | yes | build-time | the remote switch (step 4) |
| v6.2.1 – v6.2.5 | yes | yes | remote (`UseMetica` bool) | the remote switch (step 4): `AdsManager` moved to `MainAdNetwork` |

For only the remote switch on these, the **Remote Switch** window runs step 4 on its own (see "The
remote switch on its own").

The tool's `MeticaInitializer` is for v5 only: the wrapper step skips it when the project
already declares a `MeticaInitializer` (v6.2.x ships `Analytics.MeticaInitializer`) or has an
`AdNetworkMetica` of its own (v6.0.x initializes inline), and fails if a tool-written one sits
next to an async `AdNetworkMetica`, which it would shadow.

Nothing routes on a version number. Each step reads the project and decides for itself, so a
fork sitting between two releases still lands in the right place.

Async plumbing a project already has (`IAsyncAdNetworkService`, the `AdNetworkController`
overload for it) is left alone: unused, but harmless.

## Ads only

Nothing this tool writes or edits is an analytics file. No abstractions assembly, no
analytics network, no genre code, and the `METICA_ANALYTICS` define is never added — for
an ads-only integration it has to stay off.

That matters because the Metica SDK's own analytics code is gated on `METICA_ANALYTICS` and
needs the `MeticaAnalyticsAbstractions` assembly, which an ads-only install does not have.
Turning the define on there stops the Metica SDK compiling, so this tool never adds it.

**Metica analytics** needs the `AnalyticsNetworkSO`, Genre and Bootstrap architectures
introduced in `v6.1`/`v6.2`, which a v5 project does not have — a full upgrade, not a port.
Afterwards, `Assets/GDMonetization/METICA_INTEGRATION.md` in `v6.2.x` is the guide.

## Where it lives

In the `com.gamedistrict.metica-integration-tools` package, under `Editor/Ads/`, compiled
into the package's **Editor-only** assembly (`GameDistrict.MeticaIntegrationTools.Editor`,
`autoReferenced` off), so it never reaches a build.

The Ads flow has no compile-time dependency on the GD SDK or the Metica SDK. Everything it
knows about GDMonetization it reads from disk or through `SerializedObject`, which is why
the package can be added long before the SDK is in the state it expects. It finds the SDK
by locating `Runtime/Scripts/Ads/Core/AdsManager.cs`, and finds its own `Templates/` through
`PackageInfo.FindForAssembly`, so neither folder is hardcoded.

## Comparing with the original GD SDK

**GameDistrict › Metica › Compare with original GD SDK…** (also in the window's ⋮ menu, and
the line under the Ads card on Home) shows how the project's GD SDK code differs from the
original release. Read-only: nothing in the project changes from there.

- **Which release:** the one whose `Version` string the project's
  `MonetizationInitializeOnLoad.cs` declares — nothing else decides it. v6.2.x also declares
  `BaseVersion` (the non-Metica SDK it is built on); it is shown, never used to choose. When
  the declared string matches no release, pick one from the dropdown (saved per project).
- **What:** the code and text files (`.cs`, `.asmdef`, `.java`, `.xml`, `.json`, `.md`, …)
  under the GD SDK root and `Monetization/Scripts/Services` next to it, if the project has
  it. Assets, prefabs and scenes hold each game's own ids and settings, so they are left out.
  Line endings and trailing spaces never count as a change.
- **Filters:** *Metica* — files whose changed lines mention Metica (this tool's, or an earlier
  integration's); *Tool* — files that are exactly what this tool's patches or templates
  produce (an older tool version's using order counts too); *All*.
- Each file opens to its diff; **Open original** writes the stock copy to the project's
  `Temp/MeticaStock/` (outside Assets, so it never compiles) and opens it.

The originals of every v5 and v6 release ship in `Stock/` — 23 releases, 510 unique files,
1.7 MB of text — so nothing is downloaded and it works offline. Adding a release: tag it in
`Monetization-SDK-Unity`, then re-run `Tools~/ExportStockFiles.ps1`.

## Removing the tool

**GameDistrict → Metica → Remove Integration Tools…**, or the same item in the window's ⋮
menu. It removes the package through Package Manager and deletes
`Assets/MeticaIntegrationToolsSettings/`. Everything the Ads flow wrote stays in the
project and needs nothing from the package at runtime.

## Layout

```
AdsFlow.cs                   the two step lists (GD SDK / standalone)
MeticaPatchSet.cs            every GD SDK edit, in step order (runs on disk or in memory)
ABAssignmentLibrary.cs       Metica's AB Assignment library: the package, MeticaABAssignment.cs, AdsManager's pick and tags (GD SDK)
AdmobThreading.cs            AdMob off the Unity main thread: the flag, the init handler, AdmobRewarded's callbacks (GD SDK)
AdUnitLogs.cs                load, show and revenue logs in the AdMob and AppLovin ad-unit scripts (GD SDK)
RemoteSwitchPatch.cs         the remote switch in RemoteConfigManager: Keep both / New MainAdNetwork × Parameter / JSON, and conversions;
                             its two dropdowns, shared by the Remote Metica switch step and the Remote Switch window (UI/RemoteSwitchWindow.cs)
ModifiedFileCheck.cs         stock / patched / modified / missing, per patched file
SdkCompare.cs                the whole GD SDK against its original release (Compare window)
StockFiles.cs                reads Stock/ (the untouched GD SDK copies, every v5 and v6 release)
Stock/                       exported by Tools~/ExportStockFiles.ps1, .txt so they never compile
Steps/                       one file per step
Review/                      the integration review: bundle, Claude Code run, result.json
Templates/                   wrapper sources, .cs.txt so they never compile from here (ABAssignment/: the GD SDK's MeticaABAssignment)
```n
The review skill lives at the package root, in `Skills~/metica-integration-review/` (`~` so
Unity never imports it): `SKILL.md` plus `references/` — one file per scenario, a shared
checklist and the `result.json` format.

The window (`Editor/UI/`), the flow engine, `MeticaStep`, `MeticaPaths`, `SourcePatcher`,
`TemplateWriter` and the log live in `Editor/Shared/` and `Editor/UI/`.

`Templates/AdNetworkMetica.cs.txt` and `Templates/MeticaInitializer.cs.txt` are the two
templates that differ from `v6.2.4`. That release predates Metica's callback-based init and
uses `MeticaSdk.InitializeAsync`, which is what forced `IAsyncAdNetworkService` and a second
`AdNetworkController` constructor into the SDK. These call
`MeticaSdk.Initialize(config, mediationInfo, callback)` instead, so `AdNetworkMetica`
implements the plain `IAdNetworkService` that Admob and AppLovin already use and the
initialization plumbing stays as it was.

`MeticaInitializer` has one ads entry point, `InitializeAdsWithCallback`, behind a guard, so
Metica is initialized exactly once per session. It has no Task-based `InitializeAds`: nothing
in v5 awaits one, and in v6 the SDK's own `MeticaInitializer` is the one to use.

## Running it on a project that already has Metica

Every step simply reports as already done. Nothing is overwritten.

## Background

`Documentation/Metica-Integration-For-GDSDK-v5.md` explains each step, and what to do when
an anchor does not match in a fork.

Metica's own requirements page, the source for the step 8 version floors:
<https://docs.metica.com/api/unity-sdk/unity-sdk-2>
