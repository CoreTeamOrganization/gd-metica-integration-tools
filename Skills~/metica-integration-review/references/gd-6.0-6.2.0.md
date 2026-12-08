# GD SDK 6.0.0 – 6.2.0

These releases ship Metica themselves: the SDK's own `AdNetworkMetica` (async,
`IAsyncAdNetworkService`, `MeticaSdk.InitializeAsync`), its own Metica units, the Metica section
in `AdUnitsConfiguration` (per-platform: `AndroidAppKey` / `iOSAppKey`, unit `Android` / `iOS`),
and `MeticaSettings`. The switch, though, is **build-time**: a `UseMetica` flag on
`SDKConfiguration`.

## What the tool does here

- **Remote Metica switch** step (all of the switch, in one commit): the `MainAdNetwork`
  preference and the remote switch (`PersistRemoteToggles` calling `PersistMainAdNetwork`, which
  reads `"MainAdNetwork"`) as in 5.x — see `gd-5.3-5.5.md` — and `AdsManager` pointed at
  `MonetizationPreferences.MainAdNetwork` (read once at ads init, Metica only for `Metica`), with
  the `GameData { MainAdNetwork }` event, the `(mainAdNetwork)` in the "as main AdNetwork" log,
  and the dead `SDKConfiguration` field dropped. The patch step doesn't touch `AdsManager` here.
  These releases have no remote `UseMetica`
  of their own, so a first-time game here is in the New state.
- **Patch** step, AdMob: these releases ship `RaiseAdEventsOnUnityMainThread = true; // MUST be
  true`; the tool sets it to `false` (with its own comment) and queues the init handler onto
  `ThreadDispatcher` (`MobileAds.Initialize(status => ThreadDispatcher.Enqueue(() =>
  HandleInitCompleteAction(status)))`). The stock AdMob handlers already dispatch; see
  `gd-5.3-5.5.md` for the rewarded check.
- The tool's `MeticaInitializer` must **not** exist next to the SDK's async `AdNetworkMetica` —
  it would shadow `Analytics.MeticaInitializer` (6.2.x) or is unused (6.0.x initializes inline).
  The wrapper step skips it and fails if one is there.
- Wrapper files are not written over the SDK's own units.

## What to check

- Nothing still reads the build-time flag (`SDKConfiguration.UseMetica`,
  `m_SdkConfiguration.UseMetica`) — every reader moved to the stored `MainAdNetwork`.
- Only one `AdNetworkMetica` / `MeticaInitializer` type is reachable from `AdsManager` (no
  tool-written copy in `Monetization.Runtime.Ads` shadowing the SDK's).
- The async init path the SDK uses completes and the units are created after it (the SDK's own
  design — check the game didn't change `AdNetworkController` or the async overload).
- AdUnitsSettings: the Metica section's **build target** platform fields set.
- The SDK's Metica units against the game's AppLovin units: game additions to the AppLovin
  units that the SDK's Metica units lack.

## With the AB Assignment library

As in `gd-5.3-5.5.md` ("With the AB Assignment library").
