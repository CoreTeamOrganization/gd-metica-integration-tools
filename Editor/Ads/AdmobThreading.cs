using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using O = GameDistrict.MeticaIntegrationTools.SourcePatcher.Outcome;

namespace GameDistrict.MeticaIntegrationTools
{
    /// <summary>
    /// GD SDK: AdMob raises its events off the Unity main thread, and whatever reaches Unity or
    /// the game from them goes through ThreadDispatcher. Part of "Patch the existing SDK files".
    ///
    /// <para>AdNetworkAdmob: <c>MobileAds.RaiseAdEventsOnUnityMainThread = true</c> (GD SDK 6.x
    /// ships it so) becomes <c>false</c> — 5.x already has it. Once this tool turned it off, the
    /// init handler (<c>MobileAds.Initialize(Handler)</c>) is queued onto ThreadDispatcher too:
    /// 6.2.5's reads <c>Time.realtimeSinceStartup</c>, which throws off the main thread.</para>
    ///
    /// <para>AdmobRewarded: every call of the callbacks ShowRewarded takes (the reward, and a
    /// dismissed one where a game has it) that an AdMob event can reach — anywhere in the file
    /// except ShowRewarded's own body, where only those inside a callback count — is queued
    /// onto ThreadDispatcher, unless it already is. A handler registered for the reward (passed
    /// to <c>Show</c>, or on an event named like <c>…Reward…</c>) that neither calls one of
    /// them nor dispatches is reported, for a hand check.</para>
    /// </summary>
    internal static class AdmobThreading
    {
        internal const string Marker = "// Metica Integration Tools: AdMob events arrive off the Unity main thread";
        private const string FlagOff = "MobileAds.RaiseAdEventsOnUnityMainThread = false;";
        private const string UsingDispatcher = "using Monetization.Runtime.Utilities;";

        private static readonly Regex FlagOn =
            new Regex(@"MobileAds\.RaiseAdEventsOnUnityMainThread\s*=\s*true\s*;[^\r\n]*");
        private static readonly Regex FlagFalse =
            new Regex(@"MobileAds\.RaiseAdEventsOnUnityMainThread\s*=\s*false\s*;");
        private static readonly Regex InitByName = new Regex(@"MobileAds\.Initialize\(\s*(\w+)\s*\)\s*;");
        private static readonly Regex InitAny = new Regex(@"MobileAds\.Initialize\s*\(");

        /// <summary>A call on something named …Dispatcher…, ending where the argument list opens.</summary>
        private static readonly Regex DispatchCall = new Regex(@"\w*Dispatcher\w*(?:\s*\.\s*\w+\s*(?:\(\s*\))?)*\s*\.\s*\w+\s*$");

        // ── Apply ───────────────────────────────────────────────────────────────

        internal static void Apply(List<string> log)
        {
            PatchFlag(log);
            PatchRewarded(log);
        }

        private static void PatchFlag(List<string> log)
        {
            const string what = "AdMob events off the Unity main thread";
            var path = MeticaPaths.AdNetworkAdmob;
            if (!SourcePatcher.Exists(path))
            {
                log.Add(SourcePatcher.Describe(O.FileMissing, path, ""));
                return;
            }

            var text = SourcePatcher.ReadAll(path);
            var masked = Mask(text);

            var on = FlagOn.Matches(masked).Cast<Match>().ToList();
            if (on.Count > 0)
            {
                // Last to first, so earlier positions stay put.
                for (var i = on.Count - 1; i >= 0; i--)
                    text = text.Substring(0, on[i].Index) + FlagOff + " " + Marker + "; Unity work goes through ThreadDispatcher." +
                           text.Substring(on[i].Index + on[i].Length);
                SourcePatcher.WriteWithBackup(path, text);
                log.Add($"{what}: {path} — RaiseAdEventsOnUnityMainThread set to false");
            }
            else
            {
                log.Add($"{what}: {path} already has RaiseAdEventsOnUnityMainThread " +
                        (FlagFalse.IsMatch(masked) ? "false" : "unset (AdMob's default, false)"));
            }

            PatchInit(log, path);
        }

        /// <summary>Once this tool turned the flag off: the init handler runs through ThreadDispatcher.</summary>
        private static void PatchInit(List<string> log, string path)
        {
            const string what = "AdMob init handler on the main thread";
            var text = SourcePatcher.ReadAll(path);
            if (!text.Contains(Marker)) return; // the game's own setting; its init is as it was built

            var masked = Mask(text);
            if (!InitAny.IsMatch(masked) || InitDispatched(masked)) return;

            var byName = InitByName.Match(masked);
            if (!byName.Success)
            {
                log.Add($"{what}: {path} — MobileAds.Initialize doesn't take a method by name. By hand: run its " +
                        "callback's Unity work inside ThreadDispatcher.Enqueue(() => …).");
                return;
            }

            var handler = byName.Groups[1].Value;
            text = text.Substring(0, byName.Index) +
                   $"MobileAds.Initialize(status => ThreadDispatcher.Enqueue(() => {handler}(status)));" +
                   text.Substring(byName.Index + byName.Length);
            SourcePatcher.WriteWithBackup(path, text);
            SourcePatcher.EnsureUsing(path, UsingDispatcher);
            log.Add($"{what}: {path} — {handler} queued onto ThreadDispatcher");
        }

        private static void PatchRewarded(List<string> log)
        {
            const string what = "AdmobRewarded callbacks on the main thread";
            var path = MeticaPaths.AdmobRewarded;
            if (!SourcePatcher.Exists(path))
            {
                log.Add(SourcePatcher.Describe(O.FileMissing, path, ""));
                return;
            }

            var text = SourcePatcher.ReadAll(path);
            var calls = Undispatched(text);
            if (calls.Count > 0)
            {
                foreach (var call in calls.OrderByDescending(c => c.Index))
                    text = text.Substring(0, call.Index) +
                           $"ThreadDispatcher.Enqueue(delegate {{ {call.Field}?.Invoke({call.Args}); }})" + (call.Statement ? ";" : "") +
                           text.Substring(call.Index + call.Length);
                SourcePatcher.WriteWithBackup(path, text);
                SourcePatcher.EnsureUsing(path, UsingDispatcher);
                log.Add($"{what}: {path} — " + string.Join(", ", calls.Select(c => $"{c.Field} (line {c.Line})")) +
                        " now queued onto ThreadDispatcher");
            }
            else
            {
                log.Add($"{what}: {path} already queues them onto ThreadDispatcher");
            }

            foreach (var handler in UncheckedHandlers(SourcePatcher.ReadAll(path)))
                log.Add($"{what}: {path} — check by hand: {handler} handles the reward but doesn't call the reward " +
                        "callback or ThreadDispatcher; wherever the reward is given, it has to reach the game inside ThreadDispatcher.Enqueue(() => …).");
        }

        // ── Verify ──────────────────────────────────────────────────────────────

        /// <summary>What is still missing, one line per file; empty when all is in place.</summary>
        internal static List<string> Missing()
        {
            var missing = new List<string>();

            var admob = MeticaPaths.AdNetworkAdmob;
            if (SourcePatcher.Exists(admob))
            {
                var masked = Mask(SourcePatcher.ReadAll(admob));
                if (FlagOn.IsMatch(masked))
                    missing.Add("AdNetworkAdmob sets MobileAds.RaiseAdEventsOnUnityMainThread = true — it has to be false");
                else if (SourcePatcher.Contains(admob, Marker) && InitAny.IsMatch(masked) && !InitDispatched(masked))
                    missing.Add("AdNetworkAdmob's MobileAds.Initialize callback isn't queued onto ThreadDispatcher");
            }

            var rewarded = MeticaPaths.AdmobRewarded;
            if (SourcePatcher.Exists(rewarded))
            {
                var text = SourcePatcher.ReadAll(rewarded);
                var calls = Undispatched(text);
                if (calls.Count > 0)
                    missing.Add("AdmobRewarded calls " +
                                string.Join(", ", calls.Select(c => $"{c.Field} (line {c.Line})")) +
                                " off the Unity main thread — it has to go through ThreadDispatcher");
            }

            return missing;
        }

        /// <summary>
        /// Reward handlers this tool can't follow (they neither call a callback field nor
        /// dispatch) — for a hand check, not counted as missing: the reward may well be given
        /// elsewhere, e.g. on close.
        /// </summary>
        internal static List<string> ToCheckByHand() =>
            SourcePatcher.Exists(MeticaPaths.AdmobRewarded)
                ? UncheckedHandlers(SourcePatcher.ReadAll(MeticaPaths.AdmobRewarded))
                    .Select(handler => $"AdmobRewarded: {handler} handles the reward but doesn't call the reward callback or ThreadDispatcher — make sure the reward reaches the game through ThreadDispatcher")
                    .ToList()
                : new List<string>();

        // ── AdmobRewarded analysis ──────────────────────────────────────────────

        internal sealed class Call
        {
            public int Index, Length, Line;
            public string Field, Args;
            /// <summary>A whole statement (ends in ;) — else a lambda's expression body.</summary>
            public bool Statement;
        }

        /// <summary>
        /// The callback fields ShowRewarded fills from its Action parameters — onRewardComplete
        /// in the GD SDK, plus e.g. a dismissed-without-reward one a game added.
        /// </summary>
        internal static List<string> CallbackFields(string masked)
        {
            var fields = new List<string> { "onRewardComplete" };

            var header = Regex.Match(masked, @"\bShowRewarded\s*\(([^)]*)\)\s*\{");
            if (!header.Success) return fields;

            var parameters = Regex.Matches(header.Groups[1].Value, @"\bAction(?:\s*<[^>]*>)?\s+(\w+)")
                .Cast<Match>().Select(m => m.Groups[1].Value).ToList();
            var body = Body(masked, header.Index + header.Length - 1);

            foreach (var parameter in parameters)
            foreach (Match assign in Regex.Matches(body, @"(?:\bthis\s*\.\s*)?\b(\w+)\s*=\s*" + parameter + @"\s*;"))
                if (!fields.Contains(assign.Groups[1].Value)) fields.Add(assign.Groups[1].Value);

            return fields;
        }

        /// <summary>
        /// Every call of a callback field — a statement, or a lambda's expression body — that an
        /// AdMob event can reach and that is not already inside a dispatcher call.
        /// </summary>
        internal static List<Call> Undispatched(string text)
        {
            var masked = Mask(text);
            var calls = new List<Call>();

            var show = Regex.Match(masked, @"\bShowRewarded\s*\([^)]*\)\s*\{");
            int showOpen = -1, showClose = -1;
            if (show.Success)
            {
                showOpen = show.Index + show.Length - 1;
                showClose = Close(masked, showOpen);
            }

            foreach (var field in CallbackFields(masked))
            {
                var pattern = new Regex(@"(?<![\w.])" + Regex.Escape(field) +
                                        @"\s*(?:\?\s*\.\s*Invoke|\.\s*Invoke)?\s*\((?<args>[^;()]*)\)(?:(?<semi>\s*;)|(?=\s*[),]))");
                foreach (Match match in pattern.Matches(masked))
                {
                    if (Dispatched(masked, match.Index)) continue;

                    // Not a statement: only a lambda's body (x => field()) is taken.
                    var statement = match.Groups["semi"].Success;
                    if (!statement && !masked.Substring(0, match.Index).TrimEnd().EndsWith("=>")) continue;

                    // ShowRewarded runs on the main thread; only a callback inside it doesn't.
                    var inShow = showOpen >= 0 && match.Index > showOpen && match.Index < showClose;
                    if (inShow && !InsideLambda(masked, showOpen, match.Index)) continue;

                    var args = match.Groups["args"];
                    calls.Add(new Call
                    {
                        Index = match.Index,
                        Length = match.Length,
                        Line = masked.Take(match.Index).Count(c => c == '\n') + 1,
                        Field = field,
                        Args = text.Substring(args.Index, args.Length).Trim(),
                        Statement = statement
                    });
                }
            }

            return calls;
        }

        /// <summary>
        /// Handlers that get the reward — passed to Show, or added to an event named like
        /// …Reward… — whose body (or a method of this file it calls) neither calls a callback
        /// field nor dispatches. Lambdas too, by "Show(lambda)".
        /// </summary>
        internal static List<string> UncheckedHandlers(string text)
        {
            var masked = Mask(text);
            var fields = CallbackFields(masked);
            var handlers = new List<string>();

            foreach (Match show in Regex.Matches(masked, @"\.\s*Show\s*\(\s*(\w+)\s*\)"))
                handlers.Add(show.Groups[1].Value);
            foreach (Match add in Regex.Matches(masked, @"\.\s*(?:On)?\w*Reward\w*\s*\+=\s*(\w+)\s*;"))
                handlers.Add(add.Groups[1].Value);

            var result = new List<string>();
            foreach (var handler in handlers.Distinct())
            {
                var body = MethodBody(masked, handler);
                if (body == null || Handles(masked, body, fields, 1)) continue;
                result.Add(handler);
            }

            foreach (Match show in Regex.Matches(masked, @"\.\s*Show\s*\((?=[^;]*(?:=>|\bdelegate\b))"))
            {
                var open = show.Index + show.Length - 1;
                var close = CloseParen(masked, open);
                if (close < 0) continue;
                if (!Regex.IsMatch(masked.Substring(open, close - open), @"\w*Dispatcher\w*"))
                    result.Add("the callback passed to Show");
            }

            return result;
        }

        private static bool Handles(string masked, string body, List<string> fields, int depth)
        {
            if (Regex.IsMatch(body, @"\w*Dispatcher\w*")) return true;
            if (fields.Any(f => Regex.IsMatch(body, @"(?<![\w.])" + Regex.Escape(f) + @"\s*(?:\?\s*\.\s*Invoke|\.\s*Invoke)?\s*\("))) return true;
            if (depth == 0) return false;

            foreach (Match call in Regex.Matches(body, @"(?<![\w.])(\w+)\s*\("))
            {
                var callee = MethodBody(masked, call.Groups[1].Value);
                if (callee != null && callee != body && Handles(masked, callee, fields, depth - 1)) return true;
            }

            return false;
        }

        // ── Text helpers (all on masked text: comments and literals blanked, same length) ──

        private static readonly Regex Blankable =
            new Regex(@"/\*.*?\*/|//[^\n]*|@""(?:""""|[^""])*""|""(?:\\.|[^""\\\n])*""|'(?:\\.|[^'\\\n])+'", RegexOptions.Singleline);

        /// <summary>Comments and string/char literals turned to spaces, newlines kept: positions match.</summary>
        internal static string Mask(string code) =>
            Blankable.Replace(code, m => new string(m.Value.Select(c => c == '\n' || c == '\r' ? c : ' ').ToArray()));

        /// <summary>MobileAds.Initialize's argument goes through a dispatcher.</summary>
        private static bool InitDispatched(string masked)
        {
            var init = InitAny.Match(masked);
            var open = init.Index + init.Length - 1;
            var close = CloseParen(masked, open);
            return close > open && Regex.IsMatch(masked.Substring(open, close - open), @"\w*Dispatcher\w*");
        }

        /// <summary>The position is inside the argument list of a …Dispatcher….X( call.</summary>
        internal static bool Dispatched(string masked, int position)
        {
            var depth = 0;
            for (var i = position - 1; i >= 0; i--)
            {
                var c = masked[i];
                if (c == ')') depth++;
                else if (c == '(')
                {
                    if (depth > 0) { depth--; continue; }
                    if (DispatchCall.IsMatch(masked.Substring(System.Math.Max(0, i - 200), i - System.Math.Max(0, i - 200))))
                        return true;
                }
            }

            return false;
        }

        /// <summary>Inside a lambda or anonymous method that starts after <paramref name="from"/>.</summary>
        private static bool InsideLambda(string masked, int from, int position)
        {
            if (Regex.IsMatch(masked.Substring(from, position - from), @"=>\s*$")) return true;

            int parens = 0, braces = 0;
            for (var i = position - 1; i > from; i--)
            {
                var c = masked[i];
                if (c == ')') parens++;
                else if (c == '}') braces++;
                else if (c == '(')
                {
                    if (parens > 0) { parens--; continue; }
                    if (Regex.IsMatch(masked.Substring(i, position - i), @"=>|\bdelegate\b")) return true;
                }
                else if (c == '{')
                {
                    if (braces > 0) { braces--; continue; }
                    var before = masked.Substring(from, i - from).TrimEnd();
                    if (before.EndsWith("=>") || Regex.IsMatch(before, @"\bdelegate\s*(?:\([^)]*\))?$")) return true;
                }
            }

            return false;
        }

        /// <summary>The body text of the method named <paramref name="name"/> in this file, or null.</summary>
        private static string MethodBody(string masked, string name)
        {
            var declaration = Regex.Match(masked,
                @"\b(?:void|Task|bool|async\s+void|async\s+Task)\s+" + Regex.Escape(name) + @"\s*\([^)]*\)\s*(\{|=>)");
            if (!declaration.Success) return null;

            var start = declaration.Groups[1].Index;
            if (masked[start] == '{') return Body(masked, start);

            var end = masked.IndexOf(';', start);
            return end < 0 ? null : masked.Substring(start, end - start);
        }

        private static string Body(string masked, int open)
        {
            var close = Close(masked, open);
            return close < 0 ? masked.Substring(open) : masked.Substring(open, close - open + 1);
        }

        private static int Close(string masked, int open) => Match(masked, open, '{', '}');
        private static int CloseParen(string masked, int open) => Match(masked, open, '(', ')');

        private static int Match(string masked, int open, char opening, char closing)
        {
            var depth = 0;
            for (var i = open; i < masked.Length; i++)
            {
                if (masked[i] == opening) depth++;
                else if (masked[i] == closing && --depth == 0) return i;
            }

            return -1;
        }
    }
}
