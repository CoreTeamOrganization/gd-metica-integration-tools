using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using UnityEditor.PackageManager;
using O = GameDistrict.MeticaIntegrationTools.SourcePatcher.Outcome;

namespace GameDistrict.MeticaIntegrationTools
{
    /// <summary>What decides, per device, whether ads run through Metica or MAX. One per game.</summary>
    internal enum MeticaSplit
    {
        /// <summary>Firebase's "MainAdNetwork" (Unassigned / MAX / Metica), saved after each fetch — the tool's own switch.</summary>
        MainAdNetwork,

        /// <summary>Metica's AB Assignment library (com.abassignment.unity), from the Firebase parameter "metica_assignment".</summary>
        ABAssignment
    }

    /// <summary>
    /// Metica's AB Assignment library: the package, and the runtime file the tool writes next to
    /// it (MeticaABAssignment.cs — GD SDK: in the SDK's Ads/Metica folder; standalone: next to
    /// the Metica ads runtime).
    ///
    /// <para>The library decides the group on the device from one Firebase JSON parameter,
    /// "metica_assignment" ({"experiment_id":…,"metica_percentage":…,"enabled":…}), and sends its
    /// own events to Metica ingestion. The tool's runtime file hooks it into the game:
    /// Initialize with the Metica keys, the fetch outcome, the group at ads init, the ads-init
    /// outcome, the user id link, and the placement tag.</para>
    /// </summary>
    internal static class ABAssignmentLibrary
    {
        public const string PackageName = "com.abassignment.unity";
        public const string DefaultVersion = "2.3.0";
        public const string AssemblyName = "AB.Assignment";
        public const string RemoteKey = "metica_assignment";
        public const string Repository = "https://github.com/meticalabs/ab-assignment-unity";

        public const string LibraryLabel = "AB Assignment library";
        public const string MainAdNetworkLabel = "Firebase MainAdNetwork";

        public const string Summary =
            "AB Assignment library: Metica's package splits devices into Metica / Baseline (MAX) from the Firebase JSON " +
            "parameter \"metica_assignment\", keeps each device's group, and sends its own events to Metica.";

        public const string MainAdNetworkSummary =
            "Firebase MainAdNetwork: the tool's switch — Firebase says Unassigned, MAX or Metica per device (your own split, " +
            "e.g. a Firebase A/B test).";

        public const string FirebaseExample =
            "{\"experiment_id\":\"<studio>_<game>-<YYYYMMDD>-50\",\"metica_percentage\":50,\"enabled\":true}";

        public static string Label(MeticaSplit split) => split == MeticaSplit.ABAssignment ? LibraryLabel : MainAdNetworkLabel;

        public static string GitUrl(string version) =>
            Repository + ".git?path=/Packages/" + PackageName + "#v" + version;

        public static string TargetVersion => TargetVersions.ABAssignment;

        // ── The package ────────────────────────────────────────────────────────

        /// <summary>Its Packages/manifest.json entry, or null.</summary>
        public static string ManifestValue => ManifestDependencies.Value(PackageName);

        /// <summary>The version the manifest's git URL pins ("#v2.3.0"), or null.</summary>
        public static string PinnedVersion
        {
            get
            {
                var value = ManifestValue;
                if (value == null) return null;
                var match = Regex.Match(value, "#v?([^#]+)$");
                return match.Success ? match.Groups[1].Value : null;
            }
        }

        public static bool IsLoaded => AnalyticsAbstractions.AssemblyLoaded(AssemblyName);

        /// <summary>What the package still needs, in a few words; empty when it is in at the target version.</summary>
        public static List<string> PackageMissing()
        {
            var missing = new List<string>();
            if (ManifestValue == null)
                missing.Add($"the {LibraryLabel} ({PackageName} {TargetVersion}) in Packages/manifest.json");
            else if (PinnedVersion != null && PinnedVersion != TargetVersion)
                missing.Add($"the {LibraryLabel} at {TargetVersion} (the manifest pins {PinnedVersion})");
            return missing;
        }

        /// <summary>
        /// Adds (or moves) the package to the target version through Package Manager; then
        /// <paramref name="done"/> runs with whether it worked. Needs git on the PATH.
        /// </summary>
        public static void Install(string logTitle, Action<bool> done)
        {
            var url = GitUrl(TargetVersion);
            MeticaIntegrationLog.Record(logTitle, $"Adding the {LibraryLabel} {TargetVersion} from {url}");
            PackageRequests.Track(Client.Add(url), $"Adding the {LibraryLabel}", request =>
            {
                var ok = request.Status == StatusCode.Success;
                MeticaIntegrationLog.Record(logTitle, ok
                    ? $"Added the {LibraryLabel} {TargetVersion}"
                    : $"Couldn't add the {LibraryLabel}: {request.Error?.message} — Unity needs git on the PATH and access to {Repository}.");
                done?.Invoke(ok);
            });
        }

        /// <summary>
        /// Newtonsoft.Json.dll copies under Assets: the library uses Unity's Newtonsoft package,
        /// and a second copy makes Unity report a duplicate assembly.
        /// </summary>
        public static List<string> ExtraNewtonsoft()
        {
            var assets = MeticaPaths.ToAbsolute("Assets");
            if (!Directory.Exists(assets)) return new List<string>();
            try
            {
                return Directory.GetFiles(assets, "Newtonsoft.Json.dll", SearchOption.AllDirectories)
                    .Select(path => "Assets" + path.Substring(assets.Length).Replace('\\', '/'))
                    .ToList();
            }
            catch (Exception)
            {
                return new List<string>();
            }
        }

        // ── The runtime file ───────────────────────────────────────────────────

        internal const string GdSdkTemplate = "ABAssignment/MeticaABAssignment.cs.txt";
        internal const string StandaloneTemplate = "Standalone/MeticaABAssignment.cs.txt";

        public static string StandalonePath => MeticaPaths.StandaloneRoot + "/MeticaABAssignment.cs";

        internal static string TemplateText(string name)
        {
            if (MeticaPaths.TemplatesRoot == null) return null;
            var path = MeticaPaths.ToAbsolute(MeticaPaths.TemplatesRoot + "/" + name);
            return File.Exists(path) ? File.ReadAllText(path) : null;
        }

        /// <summary>The standalone runtime file is there.</summary>
        public static bool StandaloneWritten => MeticaPaths.FileExists(StandalonePath);

        /// <summary>The standalone runtime file is this tool's current version.</summary>
        public static bool StandaloneCurrent =>
            StandaloneWritten && TemplateText(StandaloneTemplate) is string template
                              && FileText.Same(File.ReadAllText(MeticaPaths.ToAbsolute(StandalonePath)), template);
    }

    /// <summary>
    /// GD SDK: the AB Assignment library in place of MainAdNetwork — what the "Remote Metica
    /// switch" step writes when the game picks it.
    ///
    /// <para>AdsManager's network pick becomes one line, <see cref="Read"/> — MeticaABAssignment
    /// decides the group and gives back the same <c>useMetica</c> and <c>mainAdNetwork</c>
    /// (Metica / MAX / Unassigned) the GameData event and the log already use — and
    /// ShowInterstitial / ShowRewarded tag their placement with the group first. Everything
    /// else lives in MeticaABAssignment.cs, which the tool rewrites from its template. The
    /// MainAdNetwork preference and RemoteConfigManager's switch, when already there, stay
    /// unused, so going back is one Apply; going back also takes the runtime file and the
    /// tags out, so nothing of the library runs.</para>
    /// </summary>
    internal static class ABAssignmentPatch
    {
        /// <summary>AdsManager's pick with the library: the marker of this form.</summary>
        public const string Read = "var useMetica = MeticaABAssignment.StartAds(out var mainAdNetwork);";

        private const string ReadComment =
            " // Metica Integration Tools: Metica's AB Assignment library picks the network (see MeticaABAssignment.cs).";

        public static string ReadLine => Read + ReadComment;

        private const string TagMarker = "MeticaABAssignment.TagPlacement(placementName)";

        private const string TagLine =
            "placementName = " + TagMarker + "; // Metica Integration Tools: the AB group in front of the placement";

        private static readonly (string declaration, string what)[] ShowMethods =
        {
            ("public static void ShowInterstitial(string placementName", "ShowInterstitial"),
            ("public static void ShowRewarded(string placementName", "ShowRewarded")
        };

        public static string BridgePath => MeticaPaths.Combine(MeticaPaths.AdsMeticaFolder, "MeticaABAssignment.cs");

        /// <summary>Which decides in this project now, read from AdsManager.</summary>
        public static MeticaSplit Current() =>
            SourcePatcher.Contains(MeticaPaths.AdsManager, Read) ? MeticaSplit.ABAssignment : MeticaSplit.MainAdNetwork;

        /// <summary>MeticaABAssignment.cs for this GD SDK: the fetch event it has. Null without the template.</summary>
        public static string BridgeText()
        {
            var template = ABAssignmentLibrary.TemplateText(ABAssignmentLibrary.GdSdkTemplate);
            if (template == null) return null;

            // OnFetchCompleteWithSuccess arrived in v5.3.6; before, OnFetchComplete fires on success only.
            var subscribe = SourcePatcher.Contains(MeticaPaths.RemoteConfigManager, "OnFetchCompleteWithSuccess")
                ? "RemoteConfigManager.OnFetchCompleteWithSuccess += OnFetchComplete;"
                : "RemoteConfigManager.OnFetchComplete += OnFetchSucceeded;";
            return template.Replace("{{FETCH_SUBSCRIBE}}", subscribe);
        }

        /// <summary>MeticaABAssignment.cs is there and is this tool's current version.</summary>
        public static bool BridgeCurrent()
        {
            if (!SourcePatcher.Exists(BridgePath)) return false;
            var text = BridgeText();
            return text == null || FileText.Same(SourcePatcher.ReadAll(BridgePath), text);
        }

        /// <summary>
        /// What the library still needs (<paramref name="split"/> = ABAssignment), or what of it
        /// still has to go (MainAdNetwork). AdsManager's pick itself is the step's.
        /// </summary>
        public static List<string> Missing(MeticaSplit split)
        {
            var missing = new List<string>();
            var ads = MeticaPaths.AdsManager;

            if (split == MeticaSplit.ABAssignment)
            {
                missing.AddRange(ABAssignmentLibrary.PackageMissing());

                if (!SourcePatcher.Exists(BridgePath))
                    missing.Add("MeticaABAssignment.cs — hooks the library into the GD SDK (keys, fetch, ads init, user id)");
                else if (!BridgeCurrent())
                    missing.Add("MeticaABAssignment.cs as this tool writes it (older, or edited by hand — Apply rewrites it, with a backup)");

                foreach (var (_, what) in ShowMethods)
                    if (SourcePatcher.Exists(ads) && !TagIn(what))
                        missing.Add($"AdsManager.{what} tags its placement with the AB group");
                return missing;
            }

            if (SourcePatcher.Exists(BridgePath))
                missing.Add("MeticaABAssignment.cs removed — it would keep sending AB Assignment events");
            if (SourcePatcher.Contains(ads, TagMarker))
                missing.Add("AdsManager no longer tags placements with the AB group");
            return missing;
        }

        private static bool TagIn(string method)
        {
            var body = Body(method);
            return body != null && body.Contains(TagMarker);
        }

        /// <summary>The body of AdsManager's ShowInterstitial / ShowRewarded, or null.</summary>
        private static string Body(string method)
        {
            var path = MeticaPaths.AdsManager;
            if (!SourcePatcher.Exists(path)) return null;

            var declaration = ShowMethods.First(m => m.what == method).declaration;
            var lines = SourcePatcher.ReadAll(path).Replace("\r\n", "\n").Split('\n').ToList();
            var at = lines.FindIndex(line => line.Contains(declaration));
            if (at < 0 || !SourcePatcher.TryFindBlock(lines, at, out var open, out var close)) return null;
            return string.Join("\n", lines.GetRange(open, close - open + 1));
        }

        /// <summary>The placement tags in AdsManager: in (<paramref name="add"/>) or out.</summary>
        public static void Tags(List<string> log, bool add)
        {
            var path = MeticaPaths.AdsManager;
            if (!SourcePatcher.Exists(path)) return;

            if (!add)
            {
                var removed = SourcePatcher.RemoveLinesContaining(path, TagMarker);
                if (removed > 0) log.Add($"{path}: placements no longer tagged with the AB group");
                return;
            }

            foreach (var (declaration, what) in ShowMethods)
            {
                if (TagIn(what))
                {
                    log.Add($"{path}: {what} already tags its placement");
                    continue;
                }

                var text = SourcePatcher.ReadAll(path);
                var newline = text.Contains("\r\n") ? "\r\n" : "\n";
                var lines = text.Replace("\r\n", "\n").Split('\n').ToList();
                var at = lines.FindIndex(line => line.Contains(declaration));
                if (at < 0 || !SourcePatcher.TryFindBlock(lines, at, out var open, out _))
                {
                    log.Add($"{what}: not found in {path}. Apply by hand — first line of AdsManager.{what}: {TagLine}");
                    continue;
                }

                var indent = lines[open].Substring(0, lines[open].Length - lines[open].TrimStart().Length) + "    ";
                lines.Insert(open + 1, indent + TagLine);
                SourcePatcher.WriteWithBackup(path, string.Join(newline, lines));
                log.Add($"{path}: {what} tags its placement with the AB group");
            }
        }

        /// <summary>MeticaABAssignment.cs written (or brought up to date).</summary>
        public static void WriteBridge(List<string> log)
        {
            var text = BridgeText();
            if (text == null)
            {
                log.Add("This tool's MeticaABAssignment template is missing.");
                return;
            }

            if (BridgeCurrent())
            {
                log.Add($"{BridgePath} is up to date");
                return;
            }

            var existed = SourcePatcher.Exists(BridgePath);
            SourcePatcher.WriteWithBackup(BridgePath, PatchCoreFilesStep.Lines(MeticaPaths.AdsManager, text.Replace("\r\n", "\n")));
            log.Add(existed ? $"Rewrote {BridgePath} to this tool's version (backup in MeticaIntegrationBackups/)" : $"Wrote {BridgePath}");
        }

        /// <summary>MeticaABAssignment.cs deleted, so nothing of the library runs.</summary>
        public static void RemoveBridge(List<string> log)
        {
            if (SourcePatcher.Delete(BridgePath))
                log.Add($"Removed {BridgePath} (backup in MeticaIntegrationBackups/) — the {ABAssignmentLibrary.PackageName} " +
                        "package stays installed; remove it in Package Manager if nothing else uses it");
        }

        public static void Run(List<string> log, string what, O outcome, string path, string manualHint) =>
            log.Add(outcome == O.AnchorNotFound
                ? $"{what}: anchor not found in {path}. Apply by hand — {manualHint}."
                : SourcePatcher.Describe(outcome, path, manualHint));
    }
}
