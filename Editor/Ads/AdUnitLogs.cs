using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

namespace GameDistrict.MeticaIntegrationTools
{
    /// <summary>
    /// GD SDK: the AdMob and AppLovin ad-unit scripts (AdmobRewarded, ApplovinInterstitial, …)
    /// log when an ad loads, when it is shown and when it pays revenue — so a QA log of a MAX
    /// or AdMob session reads like a Metica one. Part of "Patch the existing SDK files".
    ///
    /// <para>Only what is missing is added: a show function, loaded callback or revenue
    /// callback that already logs is left alone. The revenue log has the Metica units' form —
    /// <c>"&lt;Ad type&gt; revenue paid - AdUnit: …, Revenue: …, Network: …"</c>, plus
    /// <c>", Placement: …"</c> for interstitials and rewarded — with the values the callback
    /// already passes to AdRevenueInfo. A revenue log in another form is reworded to it.
    /// AppLovin rewarded has no loaded callback in the GD SDK; one that only logs is added.</para>
    ///
    /// <para>Everything goes through <see cref="SourcePatcher"/>, so it runs on disk or in
    /// memory alike. A function this tool can't find is listed to check by hand.</para>
    /// </summary>
    internal static class AdUnitLogs
    {
        private const string UsingLogger = "using Monetization.Runtime.Logger;";

        internal enum Spot { Show, Loaded, Revenue }

        internal sealed class Unit
        {
            public string File;
            public bool Admob;
            /// <summary>The show function is Show + this: Interstitial, Rewarded, Banner, MRec, AppOpen.</summary>
            public string Kind;
            /// <summary>The ad type the revenue log starts with, as the Metica units write it.</summary>
            public string Label;
            /// <summary>The revenue log ends with the placement, as Metica's interstitial and rewarded do.</summary>
            public bool Placement;
            /// <summary>The show log; {P} is the placement parameter. Without one, <see cref="ShowPlain"/>.</summary>
            public string Show;
            public string ShowPlain;
            public string Loaded;

            public string Tag => Admob ? "Admob" : "Applovin";
            public string Path => MeticaPaths.Combine(MeticaPaths.RuntimeScripts, File);
            public string Name => System.IO.Path.GetFileNameWithoutExtension(File);
        }

        internal static readonly Unit[] Units =
        {
            new Unit { File = "Ads/Admob/AdmobInterstitial.cs", Admob = true, Kind = "Interstitial", Label = "Interstitial", Placement = true,
                Show = "Interstitial ad showing - Placement: {P}", ShowPlain = "Interstitial ad showing", Loaded = "Interstitial ad loaded" },
            new Unit { File = "Ads/Admob/AdmobRewarded.cs", Admob = true, Kind = "Rewarded", Label = "Rewarded", Placement = true,
                Show = "Rewarded ad showing - Placement: {P}", ShowPlain = "Rewarded ad showing", Loaded = "Rewarded ad loaded" },
            new Unit { File = "Ads/Admob/AdmobBanner.cs", Admob = true, Kind = "Banner", Label = "Banner",
                Show = "Banner is showing", ShowPlain = "Banner is showing", Loaded = "Banner ad loaded" },
            new Unit { File = "Ads/Admob/AdmobCollapsibleBanner.cs", Admob = true, Kind = "Banner", Label = "CollapsibleBanner",
                Show = "CollapsibleBanner is showing", ShowPlain = "CollapsibleBanner is showing", Loaded = "CollapsibleBanner loaded" },
            new Unit { File = "Ads/Admob/AdmobMRec.cs", Admob = true, Kind = "MRec", Label = "MRec",
                Show = "MRec is showing", ShowPlain = "MRec is showing", Loaded = "MRec ad loaded" },
            new Unit { File = "Ads/Admob/AdmobAppOpen.cs", Admob = true, Kind = "AppOpen", Label = "Appopen",
                Show = "Appopen Showed: {P}", ShowPlain = "Appopen Showed", Loaded = "Appopen loaded" },
            new Unit { File = "Ads/Applovin/ApplovinInterstitial.cs", Kind = "Interstitial", Label = "Interstitial", Placement = true,
                Show = "Interstitial showing - Placement: {P}", ShowPlain = "Interstitial showing", Loaded = "Interstitial loaded" },
            new Unit { File = "Ads/Applovin/ApplovinRewarded.cs", Kind = "Rewarded", Label = "Rewarded", Placement = true,
                Show = "Rewarded ad showing - Placement: {P}", ShowPlain = "Rewarded ad showing", Loaded = "Rewarded ad loaded" },
            new Unit { File = "Ads/Applovin/ApplovinBanner.cs", Kind = "Banner", Label = "Banner",
                Show = "BANNER IS SHOWING", ShowPlain = "BANNER IS SHOWING", Loaded = "Banner loaded" },
            new Unit { File = "Ads/Applovin/ApplovinMRec.cs", Kind = "MRec", Label = "MRec",
                Show = "MRec IS SHOWING", ShowPlain = "MRec IS SHOWING", Loaded = "MRec IS LOADED" },
            new Unit { File = "Ads/Applovin/ApplovinAppopen.cs", Kind = "AppOpen", Label = "Appopen",
                Show = "Appopen Showed: {P}", ShowPlain = "Appopen Showed", Loaded = "Appopen loaded" }
        };

        /// <summary>The scripts as project paths, for the step's TouchedPaths.</summary>
        internal static IEnumerable<string> Paths => Units.Select(u => u.Path);

        // ── Apply ───────────────────────────────────────────────────────────────

        internal static void Apply(List<string> log)
        {
            const string what = "Ad-unit logs";
            foreach (var unit in Units)
            {
                var path = unit.Path;
                if (path == null || !SourcePatcher.Exists(path)) continue; // e.g. no AdmobMRec before 5.3.0

                var before = SourcePatcher.ReadAll(path);
                var text = before;
                var done = new List<string>();
                var byHand = new List<string>();

                text = PatchRevenue(unit, text, done, byHand);
                text = PatchLoaded(unit, text, done, byHand);
                text = PatchShow(unit, text, done, byHand);

                if (text != before)
                {
                    SourcePatcher.WriteWithBackup(path, text);
                    SourcePatcher.EnsureUsing(path, UsingLogger);
                    log.Add($"{what}: {path} — {string.Join(", ", done)}");
                }
                else if (byHand.Count == 0)
                {
                    log.Add($"{what}: {path} already logs load, show and revenue");
                }

                foreach (var hand in byHand)
                    log.Add($"{what}: {path} — check by hand: {hand}");
            }
        }

        // ── Verify ──────────────────────────────────────────────────────────────

        /// <summary>The scripts the check looks at: those the project has.</summary>
        internal static int Present() => Units.Count(u => u.Path != null && SourcePatcher.Exists(u.Path));

        /// <summary>What is still missing, one line per script; empty when every script logs.</summary>
        internal static List<string> Missing()
        {
            var missing = new List<string>();
            foreach (var unit in Units)
            {
                if (unit.Path == null || !SourcePatcher.Exists(unit.Path)) continue;
                var gaps = Gaps(unit, SourcePatcher.ReadAll(unit.Path), out _);
                if (gaps.Count > 0) missing.Add($"{unit.Name} logs — {string.Join(", ", gaps)}");
            }

            return missing;
        }

        /// <summary>Functions this tool can't find, to check by hand; not counted as missing.</summary>
        internal static List<string> ToCheckByHand()
        {
            var result = new List<string>();
            foreach (var unit in Units)
            {
                if (unit.Path == null || !SourcePatcher.Exists(unit.Path)) continue;
                Gaps(unit, SourcePatcher.ReadAll(unit.Path), out var byHand);
                result.AddRange(byHand.Select(hand => $"{unit.Name}: {hand}"));
            }

            return result;
        }

        /// <summary>What Apply would add or reword in <paramref name="text"/>; what it can't find goes in <paramref name="byHand"/>.</summary>
        private static List<string> Gaps(Unit unit, string text, out List<string> byHand)
        {
            var done = new List<string>();
            byHand = new List<string>();
            PatchRevenue(unit, text, done, byHand);
            PatchLoaded(unit, text, done, byHand);
            PatchShow(unit, text, done, byHand);
            return done.Select(d => d.Contains(" reworded")
                    ? "revenue log not in the Metica form"
                    : "no " + d.Substring(0, d.IndexOf(" added", System.StringComparison.Ordinal)))
                .ToList();
        }

        // ── The three spots ─────────────────────────────────────────────────────

        private static string PatchShow(Unit unit, string text, List<string> done, List<string> byHand)
        {
            var masked = AdmobThreading.Mask(text);
            var name = "Show" + unit.Kind;
            var show = Regex.Match(masked, @"\boverride\s+void\s+" + name + @"\s*\(([^)]*)\)\s*\{");
            if (!show.Success) show = Regex.Match(masked, @"\bvoid\s+" + name + @"\s*\(([^)]*)\)\s*\{");
            if (!show.Success)
            {
                byHand.Add($"no {name} found — log when the ad is shown");
                return text;
            }

            var open = show.Index + show.Length - 1;
            var close = Close(masked, open, '{', '}');
            if (close < 0 || HasLog(masked.Substring(open, close - open))) return text;

            var parameter = Regex.Match(show.Groups[1].Value, @"\bstring\s+(\w+)");
            var message = parameter.Success
                ? "$\"" + unit.Show.Replace("{P}", "{" + parameter.Groups[1].Value + "}") + "\""
                : "\"" + unit.ShowPlain + "\"";

            done.Add($"show log added ({name})");
            return InsertAtTop(text, masked, open, close, $"Message.Log(Tag.{unit.Tag}, {message});");
        }

        private static string PatchLoaded(Unit unit, string text, List<string> done, List<string> byHand)
        {
            var masked = AdmobThreading.Mask(text);
            var line = $"Message.Log(Tag.{unit.Tag}, \"{unit.Loaded}\");";

            // AppLovin: the handler on MaxSdkCallbacks.<Format>.OnAdLoadedEvent — added when there is none.
            if (!unit.Admob)
            {
                var loaded = Regex.Match(masked, @"\bMaxSdkCallbacks\s*\.\s*\w+\s*\.\s*OnAdLoadedEvent\s*\+=\s*(\w+)\s*;");
                if (!loaded.Success) return AddMaxLoadedHandler(unit, text, done, byHand);
                return LogAtTopOf(text, masked, loaded.Groups[1].Value, line, "loaded", done, byHand);
            }

            // AdMob banner and MRec: the OnBannerAdLoaded handler.
            var bannerLoaded = Regex.Match(masked, @"\.\s*OnBannerAdLoaded\s*\+=\s*(\w+)\s*;");
            if (bannerLoaded.Success)
                return LogAtTopOf(text, masked, bannerLoaded.Groups[1].Value, line, "loaded", done, byHand);

            // AdMob interstitial, rewarded and app open: the callback passed to <Ad>.Load(…),
            // inside its success branch (error == null && ad != null).
            var load = Regex.Match(masked, @"\b(?:InterstitialAd|RewardedAd|RewardedInterstitialAd|AppOpenAd)\s*\.\s*Load\s*\([^;]*?,\s*(\w+)\s*\)\s*;");
            if (!load.Success)
            {
                byHand.Add("no load callback found — log when the ad has loaded");
                return text;
            }

            var callback = load.Groups[1].Value;
            var method = MethodOpen(masked, callback);
            if (method < 0)
            {
                byHand.Add($"{callback} not found — log when the ad has loaded");
                return text;
            }

            var end = Close(masked, method, '{', '}');
            var body = masked.Substring(method, end - method);
            foreach (Match branch in Regex.Matches(body, @"\bif\s*\("))
            {
                var parenOpen = method + branch.Index + branch.Length - 1;
                var parenClose = Close(masked, parenOpen, '(', ')');
                if (parenClose < 0) continue;
                var condition = masked.Substring(parenOpen, parenClose - parenOpen);
                if (!Regex.IsMatch(condition, @"\w+\s*==\s*null") || !Regex.IsMatch(condition, @"\w+\s*!=\s*null")) continue;

                var after = Regex.Match(masked.Substring(parenClose + 1), @"^\s*\{");
                if (!after.Success) break;
                var open = parenClose + after.Length;
                var close = Close(masked, open, '{', '}');
                if (close < 0) break;
                if (HasLog(masked.Substring(open, close - open))) return text;

                done.Add($"loaded log added ({callback})");
                return InsertAtTop(text, masked, open, close, line);
            }

            byHand.Add($"no success branch (error == null && ad != null) in {callback} — log when the ad has loaded");
            return text;
        }

        private static string PatchRevenue(Unit unit, string text, List<string> done, List<string> byHand)
        {
            var masked = AdmobThreading.Mask(text);
            var subscription = Regex.Match(masked,
                unit.Admob ? @"\.\s*OnAdPaid\s*\+=\s*(\w+)\s*;" : @"\.\s*OnAdRevenuePaidEvent\s*\+=\s*(\w+)\s*;");
            if (!subscription.Success)
            {
                byHand.Add("no revenue callback found — log the revenue");
                return text;
            }

            var handler = subscription.Groups[1].Value;
            var open = MethodOpen(masked, handler);
            var close = open < 0 ? -1 : Close(masked, open, '{', '}');
            if (close < 0)
            {
                byHand.Add($"{handler} not found — log the revenue");
                return text;
            }

            var message = RevenueMessage(unit, text, masked, open, close);
            if (message == null)
            {
                byHand.Add($"{handler} builds no AdRevenueInfo this tool can read — log the revenue");
                return text;
            }

            // A revenue log already there: kept in the Metica form, or reworded to it.
            foreach (Match call in Regex.Matches(masked.Substring(open, close - open), @"\bMessage\s*\.\s*Log\s*\("))
            {
                var argsOpen = open + call.Index + call.Length - 1;
                var argsClose = Close(masked, argsOpen, '(', ')');
                if (argsClose < 0) continue;
                var args = text.Substring(argsOpen + 1, argsClose - argsOpen - 1);
                if (args.IndexOf("revenue", System.StringComparison.OrdinalIgnoreCase) < 0) continue;

                var comma = TopLevelCommas(masked.Substring(argsOpen + 1, argsClose - argsOpen - 1)).FirstOrDefault();
                if (comma <= 0) return text; // not Message.Log(tag, message): the game's own, left alone
                var messageStart = argsOpen + 1 + comma + 1;
                var current = text.Substring(messageStart, argsClose - messageStart);
                if (MeticaForm(unit).IsMatch(current.Trim())) return text;

                var lead = current.Substring(0, current.Length - current.TrimStart().Length);
                done.Add($"revenue log reworded to the Metica form ({handler})");
                return text.Substring(0, messageStart) + lead + message + text.Substring(argsClose);
            }

            // None: before AnalyticsManager.ReportAdRevenue, as the Metica units have it.
            var logLine = $"Message.Log(Tag.{unit.Tag}, {message});";
            var report = Regex.Match(masked.Substring(open, close - open), @"\bAnalyticsManager\s*\.\s*ReportAdRevenue\s*\(");
            done.Add($"revenue log added ({handler})");
            if (report.Success)
                return InsertLineBefore(text, open + report.Index, logLine);

            var ctor = Regex.Match(masked.Substring(open, close - open), @"\bnew\s+AdRevenueInfo\s*\(");
            var semicolon = masked.IndexOf(';', Close(masked, open + ctor.Index + ctor.Length - 1, '(', ')'));
            return InsertLineAfter(text, open + ctor.Index, semicolon, logLine);
        }

        /// <summary>
        /// The revenue log's message, from the AdRevenueInfo the callback builds: its network,
        /// ad unit, revenue and (interstitial, rewarded) placement arguments. Null when there is none.
        /// </summary>
        private static string RevenueMessage(Unit unit, string text, string masked, int open, int close)
        {
            var ctor = Regex.Match(masked.Substring(open, close - open), @"\bnew\s+AdRevenueInfo\s*\(");
            if (!ctor.Success) return null;

            var argsOpen = open + ctor.Index + ctor.Length - 1;
            var argsClose = Close(masked, argsOpen, '(', ')');
            if (argsClose < 0) return null;

            var inner = masked.Substring(argsOpen + 1, argsClose - argsOpen - 1);
            var cuts = new List<int> { -1 };
            cuts.AddRange(TopLevelCommas(inner));
            cuts.Add(inner.Length);
            var args = new List<string>();
            for (var i = 0; i + 1 < cuts.Count; i++)
                args.Add(text.Substring(argsOpen + 1 + cuts[i] + 1, cuts[i + 1] - cuts[i] - 1).Trim());
            // (format, platform, network, adUnit, currency, revenue, placement[, payload])
            if (args.Count < 7 || args.Any(a => a.Contains("\n"))) return null;

            var message = $"{unit.Label} revenue paid - AdUnit: {Hole(args[3])}, Revenue: {Hole(args[5])}, Network: {Hole(args[2])}";
            if (unit.Placement) message += $", Placement: {Hole(args[6])}";
            return "$\"" + message + "\"";
        }

        /// <summary>
        /// The Metica form of a revenue log's message: "&lt;Ad type&gt; revenue paid - AdUnit: {…},
        /// Revenue: {…}, Network: …" and, for interstitials and rewarded, ", Placement: {…}".
        /// </summary>
        private static Regex MeticaForm(Unit unit) =>
            new Regex("^\\$\"" + Regex.Escape(unit.Label) +
                      @" revenue paid - AdUnit: \{[^}]+\}, Revenue: \{[^}]+\}, Network: (?:\{[^}]+\}|[^,{}""]+)" +
                      (unit.Placement ? @", Placement: \{[^}]+\}" : @"(?:, Placement: \{[^}]+\})?") + "\"$");

        /// <summary>An argument as part of an interpolated string: a plain literal as its text, anything else as a hole.</summary>
        private static string Hole(string expression)
        {
            var literal = Regex.Match(expression, "^\"([^\"\\\\{}]*)\"$");
            if (literal.Success) return literal.Groups[1].Value;
            return Regex.IsMatch(expression, @"^[\w.]+$") ? "{" + expression + "}" : "{(" + expression + ")}";
        }

        /// <summary>
        /// AppLovin rewarded (in the GD SDK) has no loaded callback: one that only logs, on
        /// MaxSdkCallbacks.&lt;Format&gt;.OnAdLoadedEvent next to the load-failed one.
        /// </summary>
        private static string AddMaxLoadedHandler(Unit unit, string text, List<string> done, List<string> byHand)
        {
            var masked = AdmobThreading.Mask(text);
            var failed = Regex.Match(masked, @"\bMaxSdkCallbacks\s*\.\s*(\w+)\s*\.\s*OnAdLoadFailedEvent\s*\+=\s*(\w+)\s*;");
            if (!failed.Success)
            {
                byHand.Add("no OnAdLoadedEvent or OnAdLoadFailedEvent handler found — log when the ad has loaded");
                return text;
            }

            var format = failed.Groups[1].Value;
            var handler = format + "_OnAdLoadedEvent";
            var declaration = Regex.Match(masked, @"\b(?:void|bool|IEnumerator)\s+" + Regex.Escape(failed.Groups[2].Value) + @"\s*\(");
            if (!declaration.Success || Regex.IsMatch(masked, @"\b" + handler + @"\b"))
            {
                byHand.Add($"can't add {handler} — log when the ad has loaded");
                return text;
            }

            var newline = text.Contains("\r\n") ? "\r\n" : "\n";

            // The method, right before the load-failed handler (later in the file, so first).
            var declLine = LineStart(text, declaration.Index);
            var indent = Indent(text, declLine);
            var method =
                indent + $"private void {handler}(string arg1, MaxSdkBase.AdInfo arg2)" + newline +
                indent + "{" + newline +
                indent + $"    Message.Log(Tag.{unit.Tag}, \"{unit.Loaded}\");" + newline +
                indent + "}" + newline + newline;
            text = text.Substring(0, declLine) + method + text.Substring(declLine);

            // The subscription, after the load-failed one.
            var subscription = $"MaxSdkCallbacks.{format}.OnAdLoadedEvent += {handler};";
            text = InsertLineAfter(text, failed.Index, failed.Index + failed.Length - 1, subscription);

            done.Add($"loaded log added ({handler}, on OnAdLoadedEvent)");
            return text;
        }

        private static string LogAtTopOf(string text, string masked, string method, string line, string what,
            List<string> done, List<string> byHand)
        {
            var open = MethodOpen(masked, method);
            var close = open < 0 ? -1 : Close(masked, open, '{', '}');
            if (close < 0)
            {
                byHand.Add($"{method} not found — log when the ad has {what}");
                return text;
            }

            if (HasLog(masked.Substring(open, close - open))) return text;
            done.Add($"{what} log added ({method})");
            return InsertAtTop(text, masked, open, close, line);
        }

        // ── Text helpers ────────────────────────────────────────────────────────

        private static readonly Regex LogCall = new Regex(@"\b(?:Message|Debug)\s*\.\s*Log\w*\s*\(");

        private static bool HasLog(string maskedBody) => LogCall.IsMatch(maskedBody);

        /// <summary>The position of the opening brace of the method named <paramref name="name"/>, or -1.</summary>
        private static int MethodOpen(string masked, string name)
        {
            var declaration = Regex.Match(masked, @"\b(?:void|bool|IEnumerator)\s+" + Regex.Escape(name) + @"\s*\([^)]*\)\s*\{");
            return declaration.Success ? declaration.Index + declaration.Length - 1 : -1;
        }

        private static int Close(string masked, int open, char opening, char closing)
        {
            var depth = 0;
            for (var i = open; i < masked.Length; i++)
            {
                if (masked[i] == opening) depth++;
                else if (masked[i] == closing && --depth == 0) return i;
            }

            return -1;
        }

        /// <summary>Positions of the commas in <paramref name="masked"/> outside any brackets.</summary>
        private static List<int> TopLevelCommas(string masked)
        {
            var commas = new List<int>();
            var depth = 0;
            for (var i = 0; i < masked.Length; i++)
            {
                var c = masked[i];
                if (c == '(' || c == '[' || c == '{') depth++;
                else if (c == ')' || c == ']' || c == '}') depth--;
                else if (c == ',' && depth == 0) commas.Add(i);
            }

            return commas;
        }

        /// <summary><paramref name="line"/> as the first line inside the block from <paramref name="open"/> to <paramref name="close"/>.</summary>
        private static string InsertAtTop(string text, string masked, int open, int close, string line)
        {
            var newline = text.Contains("\r\n") ? "\r\n" : "\n";
            var lineEnd = text.IndexOf('\n', open);
            if (lineEnd < 0 || lineEnd > close) return text; // a one-line block: left alone

            // The indentation of the block's first statement, else the brace's plus four.
            var next = lineEnd + 1;
            var nextLine = text.Substring(next, System.Math.Max(0, (text.IndexOf('\n', next) < 0 ? text.Length : text.IndexOf('\n', next)) - next));
            var indent = nextLine.Trim().Length > 0 && !nextLine.TrimStart().StartsWith("}") && next < close
                ? nextLine.Substring(0, nextLine.Length - nextLine.TrimStart().Length)
                : Indent(text, LineStart(text, open)) + "    ";
            return text.Substring(0, next) + indent + line + newline + text.Substring(next);
        }

        /// <summary><paramref name="line"/> on its own line before the line holding <paramref name="position"/>, same indentation.</summary>
        private static string InsertLineBefore(string text, int position, string line)
        {
            var newline = text.Contains("\r\n") ? "\r\n" : "\n";
            var start = LineStart(text, position);
            return text.Substring(0, start) + Indent(text, start) + line + newline + text.Substring(start);
        }

        /// <summary>
        /// <paramref name="line"/> after the line holding <paramref name="end"/>, indented like the
        /// line holding <paramref name="start"/>.
        /// </summary>
        private static string InsertLineAfter(string text, int start, int end, string line)
        {
            var newline = text.Contains("\r\n") ? "\r\n" : "\n";
            var indent = Indent(text, LineStart(text, start));
            var lineEnd = text.IndexOf('\n', end);
            if (lineEnd < 0) return text + newline + indent + line;
            return text.Substring(0, lineEnd + 1) + indent + line + newline + text.Substring(lineEnd + 1);
        }

        private static int LineStart(string text, int position) => text.LastIndexOf('\n', System.Math.Max(0, position - 1)) + 1;

        private static string Indent(string text, int lineStart)
        {
            var i = lineStart;
            while (i < text.Length && (text[i] == ' ' || text[i] == '\t')) i++;
            return text.Substring(lineStart, i - lineStart);
        }
    }
}
