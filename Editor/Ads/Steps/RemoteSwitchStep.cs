using System;
using System.Collections.Generic;
using System.Linq;
using UnityEditor;
using O = GameDistrict.MeticaIntegrationTools.SourcePatcher.Outcome;

namespace GameDistrict.MeticaIntegrationTools
{
    /// <summary>
    /// The Metica remote switch, all of it: what decides each device's ad network, and
    /// AdsManager picking the network from it at ads init. Two ways, one per game ("Decided by"):
    ///
    /// <para><b>Firebase MainAdNetwork</b> (the default): Firebase's "MainAdNetwork" (Unassigned /
    /// MAX / Metica) saved after each fetch — the MainAdNetwork enum and preference, the remote
    /// switch in RemoteConfigManager (<see cref="RemoteSwitchPatch"/>: its two dropdowns, Keep both
    /// / New MainAdNetwork and Parameter / JSON (the defaults: New MainAdNetwork, JSON)), RemoteConfiguration's empty field (JSON), and
    /// AdsManager reading MainAdNetwork.</para>
    ///
    /// <para><b>AB Assignment library</b>: Metica's package (com.abassignment.unity) decides from
    /// the Firebase parameter "metica_assignment" — the package, MeticaABAssignment.cs next to the
    /// SDK's Metica code, AdsManager picking through it, and the placement tags
    /// (<see cref="ABAssignmentPatch"/>).</para>
    ///
    /// <para>Either way AdsManager's pick replaces v5's placeholder from the patch step, the
    /// build-time flag on v6.0.0–v6.2.0 (whose dead SDKConfiguration field goes too), or the
    /// UseMetica bool on v6.2.1+, and keeps the GameData event and the "which network" log. Once
    /// in place, picking the other way converts it. The patch step before puts in the Metica
    /// network itself; the Remote Switch window runs this same code.</para>
    /// </summary>
    public sealed class RemoteSwitchStep : MeticaStep
    {
        public override string Title => "Remote Metica switch";

        public override string Summary =>
            "Pick what decides each user's ad network: Firebase MainAdNetwork (Unassigned / MAX / Metica) or Metica's AB Assignment library.";

        public override string Why =>
            "Decided by — Firebase MainAdNetwork (the default) or the AB Assignment library; one per game, and picking " +
            "the other converts it. Firebase MainAdNetwork: Firebase carries \"MainAdNetwork\": \"Unassigned\", \"MAX\" " +
            "or \"Metica\" (any casing), saved after each fetch and read at the next ads init — ads start before the " +
            "fetch lands, so a change applies from the next launch. \"Unassigned\" takes a device back out of the test; " +
            "a value that is none of the three is refused with an error log; without it nothing is saved. Metica only " +
            "for Metica — MAX and Unassigned both get AppLovin. This adds the MainAdNetwork enum and preference, the " +
            "switch in RemoteConfigManager, and AdsManager reading it. Remote value: a Parameter of its own, or a field " +
            "of the AdsSettings JSON (the default); with the JSON, RemoteConfiguration also gets an empty " +
            "MainAdNetwork field. A project with the old code (it reads only \"UseMetica\") gets New MainAdNetwork " +
            "unless Keep both is picked. AB Assignment library: Metica's package (" + ABAssignmentLibrary.PackageName + ") splits " +
            "devices into Metica / Baseline from the Firebase JSON parameter \"metica_assignment\" and keeps each " +
            "device's group; it sends its own events to Metica. This installs the package, writes " +
            "MeticaABAssignment.cs (Metica keys from MeticaConfiguration, every fetch reported, the group decided at " +
            "ads init, MAX given the user id Metica gets — SystemInfo.deviceUniqueIdentifier — and linked with " +
            "ReportCustomId), makes AdsManager pick through it, and tags interstitial and rewarded placements with the " +
            "group. A value that lands before ads init applies this session. Either way AdsManager replaces the " +
            "build-time flag (6.0.0–6.2.0) or the UseMetica bool (6.2.1+), and sends the network in GameData (to " +
            "Firebase, AppMetrica and Metica) with the \"which network\" log.";

        public override string ActionLabel => "Apply the remote switch";

        public override IEnumerable<string> TouchedPaths => new[]
        {
            MeticaPaths.Preferences,
            MeticaPaths.RemoteConfigManager,
            MeticaPaths.RemoteConfiguration,
            MeticaPaths.AdsManager,
            SdkConfiguration,
            ABAssignmentPatch.BridgePath,
            MeticaPaths.PackagesManifest,
            "Packages/packages-lock.json"
        };

        public override string ReviewHint =>
            "MainAdNetwork: MonetizationPreferences gets MainAdNetwork; RemoteConfigManager saves it after each fetch; " +
            "AdsManager reads it once at ads init and sends it in GameData. AB Assignment: the package in manifest.json, " +
            "MeticaABAssignment.cs, AdsManager's one-line pick and the two placement tags. Nothing else changes.";

        // ── Marker strings ─────────────────────────────────────────────────────

        private const string MarkerPreference = "GDPrefs_MainAdNetwork";
        private const string MarkerEnum = "enum MainAdNetwork";

        /// <summary>What AdsManager reads, once, at ads init.</summary>
        internal const string MainAdNetworkRead = "MonetizationPreferences.MainAdNetwork.Get()";
        private const string MarkerGameData = "{ \"MainAdNetwork\", mainAdNetwork }";

        // The UseMetica bool preference: GD SDK 6.2.1+'s own, and this tool's earlier patch.
        internal const string OldAdsManagerRead = "var useMetica = MonetizationPreferences.UseMetica.Get();";
        private const string OldGameData = "{ \"UseMetica\", useMetica }";

        /// <summary>The two names the build-time flag went by on v6.0.0–v6.2.0.</summary>
        private static readonly string[] LegacyFlags = { "sdkConfig.UseMeticaForAds", "sdkConfig.UseMetica" };

        /// <summary>
        /// v5: what the patch step writes where the network is picked, so AdsManager compiles
        /// before this step — AppLovin, until this step makes it read the switch.
        /// </summary>
        internal const string PendingRead =
            "var useMetica = false; // Metica Integration Tools: the \"Remote Metica switch\" step makes this read MainAdNetwork.";

        // AdsManager's "which network" log: GD 6.x's stock form (and the patch step's on v5), and with the stored value.
        internal const string OldMainNetworkLog = " as main AdNetwork\");";
        private const string MarkerMainNetworkLog = " as main AdNetwork (\" + mainAdNetwork + \")\");";

        private const string Indent = "            ";

        private static string SdkConfiguration => MeticaPaths.Combine(MeticaPaths.RuntimeScripts, "Configurations/SDKConfiguration.cs");

        /// <summary>The build-time flag AdsManager still reads (v6.0.0–v6.2.0), or null.</summary>
        internal static string LegacyFlag() =>
            LegacyFlags.FirstOrDefault(flag => SourcePatcher.Contains(MeticaPaths.AdsManager, flag));

        // ── The dropdowns ──────────────────────────────────────────────────────

        /// <summary>"Decided by" as picked; null while it shows what the code has.</summary>
        private MeticaSplit? _split;

        /// <summary>"Remote switch" — Keep both or New MainAdNetwork — as picked; null: the default, or what the code has.</summary>
        private RemoteSwitchForm? _remoteSwitch;

        /// <summary>"Remote value" — Parameter or JSON — as picked; null while it shows what the code has.</summary>
        private RemoteSwitchSource? _remoteSource;

        internal override IEnumerable<StepControl> Controls(VerifyResult result) =>
            Blocker() == null
                ? Choices(_split, _remoteSwitch, _remoteSource,
                    split => _split = split, form => _remoteSwitch = form, source => _remoteSource = source)
                : Enumerable.Empty<StepControl>();

        /// <summary>
        /// "Decided by" first; then, for Firebase MainAdNetwork, the remote switch's two
        /// dropdowns. The step's and the Remote Switch window's.
        /// </summary>
        internal static IEnumerable<StepChoice> Choices(MeticaSplit? pickedSplit, RemoteSwitchForm? pickedForm,
            RemoteSwitchSource? pickedSource, Action<MeticaSplit?> pickSplit, Action<RemoteSwitchForm?> pickForm,
            Action<RemoteSwitchSource?> pickSource)
        {
            var current = ABAssignmentPatch.Current();
            var split = pickedSplit ?? current;

            yield return new StepChoice("Decided by",
                new[] { ABAssignmentLibrary.MainAdNetworkLabel, ABAssignmentLibrary.LibraryLabel },
                split == MeticaSplit.ABAssignment ? 1 : 0,
                index =>
                {
                    var chosen = index == 1 ? MeticaSplit.ABAssignment : MeticaSplit.MainAdNetwork;
                    pickSplit(chosen == current ? (MeticaSplit?)null : chosen);
                },
                ABAssignmentLibrary.MainAdNetworkSummary + "\n" + ABAssignmentLibrary.Summary);

            if (split == MeticaSplit.MainAdNetwork)
                foreach (var choice in RemoteSwitchPatch.Choices(pickedForm, pickedSource, pickForm, pickSource))
                    yield return choice;
        }

        // ── Verify ─────────────────────────────────────────────────────────────

        public override VerifyResult Verify()
        {
            var result = new VerifyResult();

            var blocker = Blocker();
            if (blocker != null)
            {
                result.Problem(blocker);
                return result.Seal();
            }

            var split = _split ?? ABAssignmentPatch.Current();
            var missing = Missing(_remoteSwitch, _remoteSource, _split);
            var todo = Todo(_split, _remoteSwitch, _remoteSource, ActionLabel);

            if (split == MeticaSplit.ABAssignment)
            {
                foreach (var copy in ABAssignmentLibrary.ExtraNewtonsoft())
                    result.Problem($"Remove {copy}: the {ABAssignmentLibrary.LibraryLabel} uses Unity's Newtonsoft package, " +
                                   "and a second copy makes Unity report a duplicate assembly.");
                if (GdSdkVersion.Reported() is string version && version.StartsWith("6.0"))
                    result.Warning("GD SDK 6.0.x gives Metica no user id, so Metica makes its own: Metica-route revenue " +
                                   "can't be joined to the group. Agree a fix with Metica (pass MeticaABAssignment.UserId).");
            }

            if (missing.Count == 0 && todo == null)
            {
                result.Note("Remote switch: " + Describe().TrimEnd('.'));
                if (split == MeticaSplit.ABAssignment)
                    result.Note($"In Firebase: the JSON parameter \"{ABAssignmentLibrary.RemoteKey}\", e.g. " +
                                $"{ABAssignmentLibrary.FirebaseExample} — no in-app default, and stop any other Firebase test " +
                                $"that decides Metica. Setup and its CLI: {ABAssignmentLibrary.Repository}");
                return result.Seal();
            }

            if (todo != null) result.Problem(todo);
            foreach (var what in missing) result.Problem("Missing: " + what);
            return result.Seal();
        }

        /// <summary>What the project's switch is now, in a few words.</summary>
        internal static string Describe() =>
            ABAssignmentPatch.Current() == MeticaSplit.ABAssignment
                ? $"{ABAssignmentLibrary.LibraryLabel} — Firebase's \"{ABAssignmentLibrary.RemoteKey}\"."
                : "MainAdNetwork: " + RemoteSwitchPatch.Describe();

        /// <summary>
        /// The one line the developer has to act on: the conversion "Decided by" asks for, or
        /// (Firebase MainAdNetwork) what to pick. Null when there is nothing.
        /// </summary>
        internal static string Todo(MeticaSplit? pickedSplit, RemoteSwitchForm? pickedForm, RemoteSwitchSource? pickedSource,
            string action)
        {
            var current = ABAssignmentPatch.Current();
            var split = pickedSplit ?? current;
            var convert = split != current
                ? $"Convert the remote switch: {ABAssignmentLibrary.Label(current)} → {ABAssignmentLibrary.Label(split)}. "
                : null;

            if (split == MeticaSplit.ABAssignment)
                return convert == null ? null : convert + $"{action} to convert, or set the dropdown back.";

            var pick = RemoteSwitchPatch.Todo(pickedForm, pickedSource, action);
            if (convert == null) return pick;
            return pick != null ? convert + pick : convert + $"{action} to convert, or set the dropdown back.";
        }

        /// <summary>True when what has to be asked is picked, so Apply would write the switch.</summary>
        internal static bool Picked(MeticaSplit? pickedSplit, RemoteSwitchForm? pickedForm, RemoteSwitchSource? pickedSource) =>
            (pickedSplit ?? ABAssignmentPatch.Current()) == MeticaSplit.ABAssignment
            || RemoteSwitchPatch.Picked(pickedForm, pickedSource);

        /// <summary>
        /// Why the switch can't go in yet, or null when it can: it needs the Metica network in
        /// AdsManager (stock on 6.x, the patch step's on v5), picked in a way the tool knows.
        /// </summary>
        internal static string Blocker()
        {
            if (MeticaPaths.RuntimeScripts == null) return "GD SDK not found.";
            if (!RemoteSwitchPatch.Present) return "RemoteConfigManager.cs not found in the GD SDK.";
            if (!SourcePatcher.Exists(MeticaPaths.Preferences)) return "MonetizationPreferences.cs not found in the GD SDK.";

            var ads = MeticaPaths.AdsManager;
            if (!SourcePatcher.Exists(ads)) return "AdsManager.cs not found in the GD SDK.";
            if (!SourcePatcher.Contains(ads, PatchCoreFilesStep.MarkerAdsManager))
                return "AdsManager has no Metica network yet — run \"Patch the existing SDK files\" first.";

            var known = SourcePatcher.Contains(ads, MainAdNetworkRead) || SourcePatcher.Contains(ads, ABAssignmentPatch.Read)
                        || SourcePatcher.Contains(ads, PendingRead) || SourcePatcher.Contains(ads, OldAdsManagerRead)
                        || LegacyFlag() != null;
            return known
                ? null
                : "AdsManager picks the ad network in a way this tool doesn't know (changed by hand?) — " +
                  "make it read MonetizationPreferences.MainAdNetwork by hand, or restore the original AdsManager.cs.";
        }

        /// <summary>
        /// What the switch still needs, with the dropdowns as picked (null: as the code has it).
        /// <paramref name="split"/> null: what decides now.
        /// </summary>
        internal static List<string> Missing(RemoteSwitchForm? remoteSwitch, RemoteSwitchSource? remoteSource,
            MeticaSplit? split = null)
        {
            var missing = new List<string>();
            var ads = MeticaPaths.AdsManager;
            var target = split ?? ABAssignmentPatch.Current();
            var library = target == MeticaSplit.ABAssignment;
            var pick = library ? "picks the network through the AB Assignment library" : "reads MainAdNetwork";

            if (!library)
            {
                if (!SourcePatcher.Contains(MeticaPaths.Preferences, MarkerPreference))
                    missing.Add("MonetizationPreferences.MainAdNetwork — where the switch's value is saved");
                if (!SourcePatcher.Contains(MeticaPaths.Preferences, MarkerEnum))
                    missing.Add("the MainAdNetwork enum (Unassigned / MAX / Metica)");

                missing.AddRange(RemoteSwitchPatch.Missing(remoteSwitch, remoteSource));
            }

            missing.AddRange(ABAssignmentPatch.Missing(target));

            var legacy = LegacyFlag();
            if (legacy != null)
                missing.Add($"AdsManager {pick} in place of the build-time {legacy}, and sends it in GameData");
            else if (SourcePatcher.Contains(ads, PendingRead))
                missing.Add($"AdsManager {pick} (it still picks AppLovin), and sends it in GameData");
            else if (SourcePatcher.Contains(ads, OldAdsManagerRead))
                missing.Add($"AdsManager {pick} in place of the UseMetica bool");
            else if (library && SourcePatcher.Contains(ads, MainAdNetworkRead))
                missing.Add($"AdsManager {pick} in place of MainAdNetwork");
            else if (!library && SourcePatcher.Contains(ads, ABAssignmentPatch.Read))
                missing.Add($"AdsManager {pick} in place of the AB Assignment library");

            if (SourcePatcher.Contains(ads, OldGameData))
                missing.Add("AdsManager's GameData event sends MainAdNetwork in place of UseMetica");

            // The stock log, without the value. It counts only while the new form is absent —
            // the rule Apply uses — so a hand-added log doesn't leave this failing.
            if (SourcePatcher.Contains(ads, OldMainNetworkLog) && !SourcePatcher.Contains(ads, MarkerMainNetworkLog))
                missing.Add("AdsManager's \"as main AdNetwork\" log shows MainAdNetwork");

            return missing;
        }

        // ── Apply ──────────────────────────────────────────────────────────────

        public override void Apply()
        {
            var split = _split;
            var form = _remoteSwitch;
            var source = _remoteSource;
            _split = null;
            _remoteSwitch = null;
            _remoteSource = null;

            ApplyWithPackage(split, form, source, Title, log =>
            {
                AssetDatabase.Refresh();
                MeticaIntegrationWindow.RefreshOpenWindows();
            });
        }

        /// <summary>
        /// On disk: for the AB Assignment library, the package first (Package Manager, async —
        /// MeticaABAssignment.cs can't compile without it), then <see cref="ApplyPatches"/>.
        /// Records the log under <paramref name="logTitle"/> and hands it to <paramref name="done"/>.
        /// </summary>
        internal static void ApplyWithPackage(MeticaSplit? split, RemoteSwitchForm? form, RemoteSwitchSource? source,
            string logTitle, Action<List<string>> done)
        {
            var target = split ?? ABAssignmentPatch.Current();
            if (target == MeticaSplit.ABAssignment && Blocker() == null && ABAssignmentLibrary.PackageMissing().Count > 0)
            {
                ABAssignmentLibrary.Install(logTitle, ok =>
                {
                    var log = ok
                        ? ApplyPatches(form, source, split)
                        : new List<string> { $"Nothing else changed: the code needs the {ABAssignmentLibrary.LibraryLabel} to compile." };
                    MeticaIntegrationLog.Record(logTitle, log);
                    done(log);
                });
                return;
            }

            var patched = ApplyPatches(form, source, split);
            MeticaIntegrationLog.Record(logTitle, patched);
            done(patched);
        }

        /// <summary>
        /// Every edit of the switch, through <see cref="SourcePatcher"/> only (on disk or in
        /// memory). Nothing changes until what has to be asked is picked — the whole switch
        /// goes in together, or not at all. The library's package is the caller's
        /// (<see cref="ApplyWithPackage"/>).
        /// </summary>
        /// <param name="remoteSwitch">Keep both or New MainAdNetwork, as picked; null: the default, or as the code has it.</param>
        /// <param name="remoteSource">Parameter or JSON, as picked; null: as the code has it.</param>
        /// <param name="split">Firebase MainAdNetwork or the AB Assignment library, as picked; null: as the code has it.</param>
        internal static List<string> ApplyPatches(RemoteSwitchForm? remoteSwitch, RemoteSwitchSource? remoteSource,
            MeticaSplit? split = null)
        {
            var log = new List<string>();

            var blocker = Blocker();
            if (blocker != null)
            {
                log.Add(blocker);
                return log;
            }

            if (!Picked(split, remoteSwitch, remoteSource))
            {
                log.Add(RemoteSwitchPatch.Todo(remoteSwitch, remoteSource, "apply again") ?? "Pick the remote switch's options first.");
                return log;
            }

            var target = split ?? ABAssignmentPatch.Current();
            if (target == MeticaSplit.ABAssignment)
            {
                ABAssignmentPatch.WriteBridge(log);
                PatchAdsManager(log, target);
                ABAssignmentPatch.Tags(log, true);
                return log;
            }

            PatchPreferences(log);
            RemoteSwitchPatch.Apply(log, remoteSwitch, remoteSource);
            PatchAdsManager(log, target);
            ABAssignmentPatch.Tags(log, false);
            ABAssignmentPatch.RemoveBridge(log);
            return log;
        }

        // ── MonetizationPreferences ────────────────────────────────────────────

        /// <summary>
        /// MainAdNetwork, a string preference: "Unassigned" until a fetch that carries the switch
        /// lands, then what it says — "MAX", "Metica", or "Unassigned" again; the enum names the
        /// three, and is the list a remote value has to match. Before v5.3.0 there is no
        /// RestorePurchaseOnce to sit after, and Preferences takes only a key — Get() then gives
        /// null for an unset string, which AdsManager reads as Unassigned.
        ///
        /// <para>A UseMetica bool preference already there (GD SDK 6.2.1+'s own, or this tool's
        /// earlier patch) stays declared, in case game code reads it, but nothing writes it any
        /// more. Its value isn't carried over: every user starts Unassigned.</para>
        /// </summary>
        private static void PatchPreferences(List<string> log)
        {
            var path = MeticaPaths.Preferences;
            var modern = SourcePatcher.Contains(path, "RestorePurchaseOnce");
            var takesDefault = SourcePatcher.Contains(path, "public Preferences(string key, T defaultValue)");

            Run(log, "MonetizationPreferences.MainAdNetwork",
                SourcePatcher.InsertAfterLine(path, MarkerPreference,
                    SourcePatcher.Contains(path, "GDPrefs_UseMetica") ? "GDPrefs_UseMetica"
                    : modern ? "RestorePurchaseOnce" : "Preferences<int> SessionCount",
                    takesDefault
                        ? "    public static readonly Preferences<string> MainAdNetwork = new Preferences<string>(\"GDPrefs_MainAdNetwork\", global::MainAdNetwork.Unassigned.ToString());"
                        : "    public static readonly Preferences<string> MainAdNetwork = new Preferences<string>(\"GDPrefs_MainAdNetwork\");"),
                path,
                "add a MainAdNetwork string preference keyed \"GDPrefs_MainAdNetwork\"");

            Run(log, "MainAdNetwork enum",
                AppendToFile(path, MarkerEnum,
                    EnumComment + "\n" +
                    "public enum MainAdNetwork\n" +
                    "{\n" +
                    "    Unassigned,\n" +
                    "    MAX,\n" +
                    "    Metica\n" +
                    "}"),
                path, "add at the end of the file: public enum MainAdNetwork { Unassigned, MAX, Metica }");

            // The enum's comment from before remote config carried these names.
            if (SourcePatcher.Contains(path, OldEnumComment))
                SourcePatcher.ReplaceFirst(path, EnumComment, OldEnumComment, EnumComment);
        }

        private const string EnumComment =
            "/// <summary>The network that serves this user's ads: the values remote config's \"MainAdNetwork\" may carry, and how it is stored. Unassigned until a fetch says otherwise.</summary>";

        private const string OldEnumComment =
            "/// <summary>The network that serves this user's ads, from remote config — stored by name. Unassigned until a fetch carrying UseMetica lands.</summary>";

        /// <summary>Appends <paramref name="block"/> at the end of the file, unless <paramref name="marker"/> is there.</summary>
        private static O AppendToFile(string path, string marker, string block)
        {
            if (!SourcePatcher.Exists(path)) return O.FileMissing;
            var text = SourcePatcher.ReadAll(path);
            if (text.Contains(marker)) return O.AlreadyApplied;

            SourcePatcher.WriteWithBackup(path, text.TrimEnd() + PatchCoreFilesStep.Lines(path, "\n\n" + block + "\n"));
            return O.Applied;
        }

        // ── AdsManager ─────────────────────────────────────────────────────────

        /// <summary>
        /// AdsManager picks the network once at ads init — through MainAdNetwork or the AB
        /// Assignment library, as <paramref name="split"/> says — and sends it in GameData,
        /// whatever picked it before: v5's placeholder, the build-time flag (6.0.0–6.2.0), the
        /// UseMetica bool (6.2.1+), or the other way. Then the "which network" log.
        /// </summary>
        private static void PatchAdsManager(List<string> log, MeticaSplit split)
        {
            var path = MeticaPaths.AdsManager;
            SourcePatcher.EnsureUsing(path, "using System.Collections.Generic;");

            var library = split == MeticaSplit.ABAssignment;
            var marker = library ? ABAssignmentPatch.Read : MainAdNetworkRead;
            var read = library ? ABAssignmentPatch.ReadLine : ReadMainAdNetwork(Indent);
            var what = library ? "AdsManager picks through the AB Assignment library" : "AdsManager reads MainAdNetwork";

            // 6.0.0–6.2.0: the build-time flag. The SDKConfiguration load exists only to read it;
            // in its place, the pick and the GameData event these releases don't send yet.
            var legacy = LegacyFlag();
            if (legacy != null)
            {
                var load = SourcePatcher.ReplaceFirst(path, marker,
                    "var sdkConfig = Resources.Load<SDKConfiguration>(MonetizationConfigurationsPath.SDK);",
                    PatchCoreFilesStep.Lines(path, read + "\n" +
                        Indent + "AnalyticsManager.SendEvent(\"GameData\", new Dictionary<string, object> { " + MarkerGameData + " });"));

                if (SourcePatcher.IsSatisfied(load))
                {
                    log.Add(what + ", and sends it in GameData");

                    // Then every use of the old flag becomes the local — only once it exists.
                    var replaced = SourcePatcher.ReplaceEvery(path, legacy, "useMetica");
                    if (replaced > 0) log.Add($"Replaced {replaced} use(s) of {legacy} with useMetica");

                    // The field it pointed at is dead weight now: left there, someone toggles it
                    // and wonders why nothing happens.
                    var name = legacy.Substring("sdkConfig.".Length);
                    if (SourcePatcher.RemoveLinesContaining(SdkConfiguration, $"public bool {name}") > 0)
                        log.Add($"Removed the dead {name} field from SDKConfiguration");
                }
                else
                {
                    log.Add($"Could not find the SDKConfiguration load in {path} — AdsManager still reads {legacy}. " +
                            "Replace the load by hand with: " + (library ? ABAssignmentPatch.ReadLine : ReadMainAdNetwork("")) +
                            " — then the uses of the flag with useMetica.");
                }
            }

            // v5: the patch step's placeholder becomes the pick, and GameData goes after it.
            if (SourcePatcher.Contains(path, PendingRead))
            {
                Run(log, what,
                    SourcePatcher.ReplaceFirst(path, marker, PendingRead, PatchCoreFilesStep.Lines(path, read)),
                    path, $"replace {PendingRead} with: {read.Replace("\n", " ").Replace(Indent, "")}");

                if (SourcePatcher.Contains(path, marker))
                    Run(log, "AdsManager sends the network in GameData",
                        SourcePatcher.InsertAfterLine(path, MarkerGameData, ": new AdNetworkController[] { applovin, admob };",
                            "\n" +
                            Indent + "AnalyticsManager.SendEvent(\"GameData\", new Dictionary<string, object>\n" +
                            Indent + "{\n" +
                            Indent + "    " + MarkerGameData + "\n" +
                            Indent + "});"),
                        path, "after adNetworks is set, send AnalyticsManager.SendEvent(\"GameData\", …) with " + MarkerGameData);
            }

            // The bool (6.2.1+, or this tool's earlier patch).
            if (SourcePatcher.Contains(path, OldAdsManagerRead))
                Run(log, what,
                    SourcePatcher.ReplaceFirst(path, marker, OldAdsManagerRead, PatchCoreFilesStep.Lines(path, read)),
                    path, $"replace {OldAdsManagerRead} with: {read.Replace("\n", " ").Replace(Indent, "")}");
            if (SourcePatcher.Contains(path, OldGameData))
                Run(log, "GameData sends MainAdNetwork",
                    SourcePatcher.ReplaceFirst(path, MarkerGameData, OldGameData, MarkerGameData),
                    path, $"in the GameData event, replace {OldGameData} with {MarkerGameData}");

            // The other way: MainAdNetwork ↔ the library.
            if (library) ConvertToLibrary(log, path);
            else ConvertToMainAdNetwork(log, path);

            // The "which network" log, with the value now that there is one.
            if (SourcePatcher.Contains(path, marker) && SourcePatcher.Contains(path, OldMainNetworkLog))
                Run(log, "AdsManager logs MainAdNetwork",
                    SourcePatcher.ReplaceFirst(path, MarkerMainNetworkLog, OldMainNetworkLog, MarkerMainNetworkLog),
                    path, "end the \"as main AdNetwork\" log with (\" + mainAdNetwork + \")");
        }

        /// <summary>The MainAdNetwork read, exactly as this tool writes it, becomes the library's one line.</summary>
        private static void ConvertToLibrary(List<string> log, string path)
        {
            if (!SourcePatcher.Contains(path, MainAdNetworkRead) || SourcePatcher.Contains(path, ABAssignmentPatch.Read)) return;

            var block = PatchCoreFilesStep.Lines(path, ReadMainAdNetwork(Indent));
            if (!SourcePatcher.Contains(path, block))
            {
                log.Add($"AdsManager's MainAdNetwork read in {path} isn't as the tool wrote it (changed by hand?), so it isn't " +
                        $"converted. Replace it by hand with: {ABAssignmentPatch.ReadLine}");
                return;
            }

            SourcePatcher.ReplaceFirst(path, ABAssignmentPatch.Read, block, ABAssignmentPatch.ReadLine);
            log.Add($"{path}: AdsManager now picks through the AB Assignment library (was MainAdNetwork) — " +
                    "the MainAdNetwork preference and RemoteConfigManager's switch stay, unused");
        }

        /// <summary>The library's line becomes the MainAdNetwork read.</summary>
        private static void ConvertToMainAdNetwork(List<string> log, string path)
        {
            if (!SourcePatcher.Contains(path, ABAssignmentPatch.Read) || SourcePatcher.Contains(path, MainAdNetworkRead)) return;

            var text = SourcePatcher.ReadAll(path);
            var newline = text.Contains("\r\n") ? "\r\n" : "\n";
            var lines = text.Replace("\r\n", "\n").Split('\n').ToList();
            var at = lines.FindIndex(line => line.Contains(ABAssignmentPatch.Read));
            var indent = lines[at].Substring(0, lines[at].Length - lines[at].TrimStart().Length);
            lines[at] = indent + ReadMainAdNetwork(indent);

            var joined = string.Join("\n", lines);
            SourcePatcher.WriteWithBackup(path, newline == "\n" ? joined : joined.Replace("\n", newline));
            log.Add($"{path}: AdsManager reads MainAdNetwork again (was the AB Assignment library)");
        }

        /// <summary>
        /// The preference read, once, at ads init: Unassigned when never fetched (null before
        /// v5.3.0), and Metica only for Metica — MAX and Unassigned both get AppLovin.
        /// <c>useMetica</c> stays, so the rest of AdsManager reads as before. The first line
        /// goes where the indent already is.
        /// </summary>
        internal static string ReadMainAdNetwork(string indent) =>
            "var mainAdNetwork = MonetizationPreferences.MainAdNetwork.Get();\n" +
            $"{indent}if (string.IsNullOrEmpty(mainAdNetwork)) mainAdNetwork = MainAdNetwork.Unassigned.ToString();\n" +
            $"{indent}var useMetica = mainAdNetwork == MainAdNetwork.Metica.ToString();";

        private static void Run(List<string> log, string what, O outcome, string path, string manualHint)
        {
            log.Add(outcome == O.AnchorNotFound
                ? $"{what}: anchor not found in {path}. Apply by hand — {manualHint}."
                : SourcePatcher.Describe(outcome, path, manualHint));
        }
    }
}
