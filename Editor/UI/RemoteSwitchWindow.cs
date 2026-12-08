using System;
using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEngine;
using UnityEngine.UIElements;
using static GameDistrict.MeticaIntegrationTools.MeticaIntegrationWindow;

namespace GameDistrict.MeticaIntegrationTools
{
    /// <summary>
    /// The remote switch on its own, without walking the Ads integration: what decides each
    /// device's ad network — Firebase's "MainAdNetwork" (Unassigned / MAX / Metica), or Metica's
    /// AB Assignment library ("metica_assignment"). One per game ("Decided by").
    ///
    /// <para><b>GD SDK games:</b> the Ads integration's "Remote Metica switch" step
    /// (<see cref="RemoteSwitchStep"/>) — the same dropdowns and the very same edits — and
    /// nothing else. It needs the Metica network in AdsManager (stock on 6.x; on v5 the Ads
    /// integration's patch step); without it, it says so and changes nothing.</para>
    ///
    /// <para><b>Custom SDK games:</b> the game's own fetch code calls MeticaRemoteConfig (or,
    /// with the library, MeticaABAssignment), and the tool never edits it. This brings the
    /// runtime files up to the tool's version (after a confirm, with a backup), sets up the
    /// library when picked, and gives the lines to paste into the fetch handler.</para>
    /// </summary>
    public sealed class RemoteSwitchWindow : EditorWindow
    {
        private const string LogTitle = "Remote switch";

        private static string UiRoot => MeticaPaths.ToolRoot + "/Editor/UI";

        // GD SDK: the dropdowns as picked; null while they show what the code has.
        private MeticaSplit? _split;
        private RemoteSwitchForm? _form;
        private RemoteSwitchSource? _source;

        // Custom SDK: what the snippet is for. -1: as the project has it.
        [SerializeField] private int _customSplit = -1;
        [SerializeField] private int _customSource = (int)RemoteSwitchPatch.DefaultSource;
        [SerializeField] private bool _customKeepBoth;

        /// <summary>What the last Apply did, shown under the button.</summary>
        private List<string> _lastLog = new List<string>();

        private VisualElement _root;
        private ScrollView _scroll;
        private VisualElement _content;

        [MenuItem("GameDistrict/Metica/Remote Switch...", false, 12)]
        public static void Open()
        {
            var window = GetWindow<RemoteSwitchWindow>();
            window.titleContent = new GUIContent("Remote Switch");
            window.minSize = new Vector2(520, 420);
            window.Show();
            window.Rebuild();
        }

        private void OnFocus() => Rebuild();

        /// <summary>The Home card's check line: where this project stands, and whether the window can act on it.</summary>
        internal static (string text, bool ok) HomeCheck()
        {
            if (!MeticaPaths.HasGDSdk)
                return MeticaPaths.FileExists(RemoteConfigPath)
                    ? (ABAssignmentLibrary.StandaloneWritten
                        ? "Custom SDK — decided by the AB Assignment library"
                        : "Custom SDK — MeticaRemoteConfig and the lines for your fetch handler", true)
                    : ("Custom SDK — needs the Metica ads runtime first (Ads integration)", false);

            var sdk = "GD Monetization SDK " + (GdSdkVersion.Reported() is string v ? v + " " : "");
            if (RemoteSwitchStep.Blocker() != null)
                return (sdk + "— needs the Ads integration's patch step first", false);

            var complete = RemoteSwitchStep.Missing(null, null).Count == 0;
            var library = ABAssignmentPatch.Current() == MeticaSplit.ABAssignment;
            return (sdk + "— remote switch: " + (complete
                ? RemoteSwitchStep.Describe().TrimEnd('.')
                : !library && RemoteSwitchPatch.Form() == RemoteSwitchForm.None ? "not in place yet" : "not complete — open to finish"), true);
        }

        public void CreateGUI()
        {
            _root = rootVisualElement;
            var theme = AssetDatabase.LoadAssetAtPath<StyleSheet>(UiRoot + "/MeticaTheme.uss");
            if (theme != null) _root.styleSheets.Add(theme);
            _root.AddToClassList("mi-root");

            _scroll = new ScrollView(ScrollViewMode.Vertical);
            _scroll.AddToClassList("mi-scroll");
            _content = El("mi-content");
            _scroll.Add(_content);
            _root.Add(_scroll);

            Rebuild();
        }

        private void Rebuild()
        {
            if (_content == null) return;
            _content.Clear();

            var head = El();
            head.Add(Text("Remote switch", "mi-title"));
            head.Add(Text("What decides each user's ad network: Firebase MainAdNetwork (Unassigned, MAX or Metica), or " +
                          "Metica's AB Assignment library. Only the switch and what it needs — nothing else in the project changes.",
                "mi-summary"));
            _content.Add(head);

            try
            {
                MeticaPaths.ForgetCache();
                if (MeticaPaths.HasGDSdk) BuildGdSdk();
                else BuildCustomSdk();
            }
            catch (Exception e)
            {
                Debug.LogException(e);
                _content.Add(Box("mi-problem", MiIcon.Kind.Error, "Couldn't read the project — see the Console.", "mi-problem__text"));
            }
        }

        // ── GD SDK ─────────────────────────────────────────────────────────────

        private void BuildGdSdk()
        {
            var blocker = RemoteSwitchStep.Blocker();
            if (blocker != null)
            {
                _content.Add(Box("mi-warning", MiIcon.Kind.Error, blocker));
                _content.Add(OpenIntegrationButton());
                return;
            }

            _content.Add(Line("Now: " + RemoteSwitchStep.Describe()));

            var controls = El("mi-controls");
            foreach (var choice in RemoteSwitchStep.Choices(_split, _form, _source,
                         split => _split = split, form => _form = form, source => _source = source))
                controls.Add(Choice(choice));
            _content.Add(controls);

            var library = (_split ?? ABAssignmentPatch.Current()) == MeticaSplit.ABAssignment;
            var todo = RemoteSwitchStep.Todo(_split, _form, _source, "Apply");
            var missing = RemoteSwitchStep.Missing(_form, _source, _split);
            var picked = RemoteSwitchStep.Picked(_split, _form, _source);

            if (library)
                foreach (var copy in ABAssignmentLibrary.ExtraNewtonsoft())
                    _content.Add(Box("mi-warning", MiIcon.Kind.Error,
                        $"Remove {copy}: the AB Assignment library uses Unity's Newtonsoft package, and a second copy " +
                        "makes Unity report a duplicate assembly."));

            if (todo != null)
                _content.Add(Box("mi-warning", MiIcon.Kind.Error, todo));
            else if (missing.Count == 0)
                _content.Add(Box("mi-success", MiIcon.Kind.Check, "Remote switch in place."));

            if (missing.Count > 0 && picked)
            {
                var list = El();
                foreach (var what in missing) list.Add(Text("• " + what, "mi-caption"));
                _content.Add(list);
                _content.Add(Text(library
                    ? $"Apply adds {ABAssignmentLibrary.PackageName} {ABAssignmentLibrary.TargetVersion} (Package Manager — needs git), " +
                      "writes MeticaABAssignment.cs next to the SDK's Metica code, and edits AdsManager.cs (the pick and two " +
                      "placement tags; SDKConfiguration.cs on 6.0–6.2.0) — originals are backed up to MeticaIntegrationBackups/."
                    : "Apply edits only MonetizationPreferences.cs, RemoteConfigManager.cs, AdsManager.cs, and " +
                      "RemoteConfiguration.cs (JSON) / SDKConfiguration.cs (6.0–6.2.0) — originals are backed up to " +
                      "MeticaIntegrationBackups/. Every user starts Unassigned (AppLovin) until a fetch carrying the " +
                      "switch lands; it applies from the next launch.", "mi-caption"));
            }

            var buttons = El("mi-row");
            var apply = IconTextButton(MiIcon.Kind.Check, "Apply", ApplyGdSdk, "mi-btn--primary");
            apply.SetEnabled((missing.Count > 0 || todo != null) && picked);
            buttons.Add(apply);
            buttons.Add(OpenIntegrationButton());
            _content.Add(buttons);

            ShowLastLog();

            _content.Add(Text(library
                ? $"In Firebase: the JSON parameter \"{ABAssignmentLibrary.RemoteKey}\", e.g. {ABAssignmentLibrary.FirebaseExample} " +
                  $"(no in-app default; setup and its CLI: {ABAssignmentLibrary.Repository}). Check on a device: " +
                  "\"AB Assignment: group metica, route Metica…\" at ads init, then \"Using Metica as main AdNetwork (Metica)\"; " +
                  "the library's own lines start with [ABAssignment]."
                : "Check on a device: the logs show \"Remote Switch saved: Metica as pref\" after the fetch, " +
                  "then \"Using Metica as main AdNetwork (Metica)\" at ads init.", "mi-caption"));
        }

        private void ApplyGdSdk()
        {
            var split = _split;
            var form = _form;
            var source = _source;
            NextTick(() =>
            {
                try
                {
                    RemoteSwitchStep.ApplyWithPackage(split, form, source, LogTitle, log =>
                    {
                        AssetDatabase.Refresh();
                        Finish(log);
                    });
                }
                catch (Exception e)
                {
                    Debug.LogException(e);
                    Finish(new List<string> { "Failed — see the Console: " + e.Message });
                }
            });
        }

        // ── Custom SDK ─────────────────────────────────────────────────────────

        private static string RemoteConfigPath => MeticaPaths.StandaloneRoot + "/MeticaRemoteConfig.cs";
        private static string AdsManagerPath => MeticaPaths.StandaloneRoot + "/MeticaAdsManager.cs";
        private const string RemoteConfigTemplate = "Standalone/MeticaRemoteConfig.cs.txt";
        private const string AdsManagerTemplate = "Standalone/MeticaAdsManager.cs.txt";

        private void BuildCustomSdk()
        {
            _content.Add(Line("No GD SDK here: your own fetch code reports to the Metica runtime. The tool keeps the " +
                              "runtime files up to date and gives you the lines to paste."));

            if (!MeticaPaths.FileExists(RemoteConfigPath))
            {
                _content.Add(Box("mi-warning", MiIcon.Kind.Error,
                    $"No {RemoteConfigPath} — write the Metica ads runtime first (Ads integration)."));
                _content.Add(OpenIntegrationButton());
                return;
            }

            var hasLibrary = ABAssignmentLibrary.StandaloneWritten;
            var library = _customSplit < 0 ? hasLibrary : _customSplit == 1;

            var controls = El("mi-controls");
            controls.Add(Choice(new StepChoice("Decided by",
                new[] { ABAssignmentLibrary.MainAdNetworkLabel, ABAssignmentLibrary.LibraryLabel },
                library ? 1 : 0,
                index => _customSplit = index,
                ABAssignmentLibrary.MainAdNetworkSummary + "\n" + ABAssignmentLibrary.Summary)));
            _content.Add(controls);

            // 1. The runtime files, as this tool writes them.
            UpToDate(RemoteConfigPath, RemoteConfigTemplate, "MeticaRemoteConfig.cs");
            if (library) UpToDate(AdsManagerPath, AdsManagerTemplate, "MeticaAdsManager.cs");

            if (library) BuildCustomLibrary(hasLibrary);
            else BuildCustomMainAdNetwork(hasLibrary);
        }

        /// <summary>The file is this tool's version, or a box saying so with an Update button.</summary>
        private void UpToDate(string path, string template, string name)
        {
            var text = TemplateText(template);
            if (text == null)
                _content.Add(Box("mi-warning", MiIcon.Kind.Error, $"This tool's {name} template is missing."));
            else if (!MeticaPaths.FileExists(path))
                _content.Add(Box("mi-warning", MiIcon.Kind.Error, $"No {path} — write the Metica ads runtime first (Ads integration)."));
            else if (FileText.Same(File.ReadAllText(MeticaPaths.ToAbsolute(path)), text))
                _content.Add(Box("mi-success", MiIcon.Kind.Check, $"{name} is up to date."));
            else
            {
                _content.Add(Box("mi-warning", MiIcon.Kind.Error, $"{name} isn't this tool's version — older, or edited by hand."));
                var update = El("mi-row");
                update.Add(IconTextButton(MiIcon.Kind.Refresh, $"Update {name}", () => UpdateFile(path, template, name), "mi-btn--primary"));
                _content.Add(update);
            }
        }

        private void BuildCustomMainAdNetwork(bool hasLibrary)
        {
            if (hasLibrary)
            {
                _content.Add(Box("mi-warning", MiIcon.Kind.Error,
                    $"{ABAssignmentLibrary.StandalonePath} is there, so the AB Assignment library decides. Remove it to go back " +
                    "to MainAdNetwork, and the library's report line from your fetch handler."));
                var row = El("mi-row");
                row.Add(IconTextButton(MiIcon.Kind.Trash, "Remove MeticaABAssignment.cs", RemoveStandaloneLibrary, "mi-btn--primary"));
                _content.Add(row);
            }

            ShowLastLog();

            // The line for the game's fetch handler. A window saved before the defaults had -1.
            if (_customSource < 0) _customSource = (int)RemoteSwitchPatch.DefaultSource;
            var controls = El("mi-controls");
            controls.Add(Choice(new StepChoice("Remote value",
                new[] { RemoteSwitchPatch.ParameterLabel, RemoteSwitchPatch.JsonLabel },
                _customSource == (int)RemoteSwitchSource.Parameter ? 0 : 1,
                index => _customSource = index,
                RemoteSwitchPatch.ParameterSummary + "\n" + RemoteSwitchPatch.JsonSummary)));

            if (_customSource == (int)RemoteSwitchSource.Parameter)
                controls.Add(Choice(new StepChoice("Remote switch",
                    new[] { RemoteSwitchPatch.KeepBothLabel, RemoteSwitchPatch.NewLabel },
                    _customKeepBoth ? 0 : 1,
                    index => _customKeepBoth = index == 0,
                    RemoteSwitchPatch.KeepBothSummary + "\n" + RemoteSwitchPatch.NewSummary)));
            _content.Add(controls);


            AddSnippet(Snippet((RemoteSwitchSource)_customSource, _customKeepBoth),
                "Paste into your Remote Config fetch handler, after the fetch is activated " +
                "(Firebase shown — needs using Firebase.RemoteConfig;)." +
                (_customSource == (int)RemoteSwitchSource.Json
                    ? " ApplyAdsSettings also reads the old UseMetica key when MainAdNetwork is missing. " +
                      "Use your own parameter name if it isn't AdsSettings."
                    : ""));

            _content.Add(Text("Check on a device: \"Remote switch stored: MainAdNetwork = Metica\" after the fetch, " +
                              "then \"MainAdNetwork = Metica from saved pref → Metica this session\" at ads init.", "mi-caption"));
        }

        private void BuildCustomLibrary(bool hasLibrary)
        {
            foreach (var copy in ABAssignmentLibrary.ExtraNewtonsoft())
                _content.Add(Box("mi-warning", MiIcon.Kind.Error,
                    $"Remove {copy}: the AB Assignment library uses Unity's Newtonsoft package, and a second copy makes Unity " +
                    "report a duplicate assembly."));

            // MeticaABAssignment.cs plugs into these two — it can't compile against older copies.
            var hooksIn = MeticaPaths.FileExists(RemoteConfigPath)
                          && File.ReadAllText(MeticaPaths.ToAbsolute(RemoteConfigPath)).Contains("ExternalSwitch");
            var package = ABAssignmentLibrary.PackageMissing();

            if (package.Count == 0 && ABAssignmentLibrary.StandaloneCurrent)
                _content.Add(Box("mi-success", MiIcon.Kind.Check,
                    $"AB Assignment library in: {ABAssignmentLibrary.PackageName} {ABAssignmentLibrary.PinnedVersion}, " +
                    "MeticaABAssignment.cs up to date."));
            else
            {
                var list = El();
                foreach (var what in package) list.Add(Text("• " + what, "mi-caption"));
                if (!ABAssignmentLibrary.StandaloneCurrent)
                    list.Add(Text(hasLibrary ? "• MeticaABAssignment.cs as this tool writes it" : "• MeticaABAssignment.cs", "mi-caption"));
                _content.Add(list);

                if (!hooksIn)
                    _content.Add(Box("mi-warning", MiIcon.Kind.Error, "Update MeticaRemoteConfig.cs first (above) — " +
                                                                     "MeticaABAssignment.cs plugs into it."));

                var row = El("mi-row");
                var setup = IconTextButton(MiIcon.Kind.Check, "Set up the AB Assignment library", SetUpStandaloneLibrary, "mi-btn--primary");
                setup.SetEnabled(hooksIn);
                row.Add(setup);
                _content.Add(row);
                _content.Add(Text($"Adds {ABAssignmentLibrary.PackageName} {ABAssignmentLibrary.TargetVersion} (Package Manager — " +
                                  $"needs git) and writes {ABAssignmentLibrary.StandalonePath}. From then on " +
                                  "MeticaRemoteConfig.ShouldInitialize asks the library instead of the stored MainAdNetwork — " +
                                  "keep Use Remote Switch ticked in MeticaAdsConfig (unticked, Metica always runs and the " +
                                  "library is never asked).",
                    "mi-caption"));
            }

            ShowLastLog();

            AddSnippet(LibrarySnippet,
                "Paste into your Remote Config fetch handler (Firebase shown — needs using Firebase.RemoteConfig;): the " +
                "success lines after the fetch is activated, before your other handlers; the other where the fetch fails.");

            _content.Add(Text("Your part too: tag your own MAX calls — MaxSdk.ShowInterstitial(id, " +
                              "MeticaIntegration.MeticaRemoteConfig.TagPlacement(placement)), the same for rewarded; " +
                              "MeticaAdsManager tags Metica's. Call MeticaRemoteConfig.ShouldInitialize before MaxSdk.InitializeSdk " +
                              "(the \"start Metica or MAX\" patch does), and set no other MAX user id.", "mi-caption"));
            _content.Add(Text($"In Firebase: the JSON parameter \"{ABAssignmentLibrary.RemoteKey}\", e.g. " +
                              $"{ABAssignmentLibrary.FirebaseExample} — no in-app default. Setup and its CLI: " +
                              $"{ABAssignmentLibrary.Repository}. Check on a device: \"AB Assignment: group metica, route Metica…\" " +
                              "at ads init; the library's own lines start with [ABAssignment].", "mi-caption"));
        }

        /// <summary>The lines for the game's fetch handler with the library. Only a value that came from the fetch counts.</summary>
        internal const string LibrarySnippet =
            "// Metica's AB Assignment library: every fetch, before your other handlers.\n" +
            "var assignment = FirebaseRemoteConfig.DefaultInstance.GetValue(\"metica_assignment\");\n" +
            "MeticaIntegration.MeticaABAssignment.ReportRemoteConfig(true,\n" +
            "    assignment.Source == ValueSource.RemoteValue ? assignment.StringValue : null);\n" +
            "\n" +
            "// Where the fetch fails (or doesn't activate):\n" +
            "MeticaIntegration.MeticaABAssignment.ReportRemoteConfig(false, null, \"fetch failed\");";

        private void AddSnippet(string snippet, string intro)
        {
            _content.Add(Line(intro));

            var code = Text(snippet, "mi-code-box");
            code.selection.isSelectable = true;
            MeticaIntegrationWindow.Mono(code);
            _content.Add(code);

            var copy = El("mi-row");
            copy.Add(IconTextButton(MiIcon.Kind.Copy, "Copy", () =>
            {
                EditorGUIUtility.systemCopyBuffer = snippet;
                ShowNotification(new GUIContent("Copied"));
            }, "mi-btn--secondary"));
            _content.Add(copy);
        }

        /// <summary>The call for the game's fetch handler. Only a value that came from the fetch counts, not an in-app default.</summary>
        internal static string Snippet(RemoteSwitchSource source, bool keepBoth)
        {
            if (source == RemoteSwitchSource.Json)
                return "// Metica remote switch: AdsSettings' \"MainAdNetwork\" (Unassigned / MAX / Metica).\n" +
                       "var adsSettings = FirebaseRemoteConfig.DefaultInstance.GetValue(\"AdsSettings\");\n" +
                       "MeticaIntegration.MeticaRemoteConfig.ApplyAdsSettings(\n" +
                       "    adsSettings.Source == ValueSource.RemoteValue ? adsSettings.StringValue : null);";

            if (!keepBoth)
                return "// Metica remote switch: the \"MainAdNetwork\" parameter (Unassigned / MAX / Metica).\n" +
                       "var mainAdNetwork = FirebaseRemoteConfig.DefaultInstance.GetValue(\"MainAdNetwork\");\n" +
                       "MeticaIntegration.MeticaRemoteConfig.Apply(\n" +
                       "    mainAdNetwork.Source == ValueSource.RemoteValue ? mainAdNetwork.StringValue : null);";

            return "// Metica remote switch: the \"MainAdNetwork\" parameter (Unassigned / MAX / Metica),\n" +
                   "// and the old \"UseMetica\" (true / false) when MainAdNetwork isn't there.\n" +
                   "var remoteConfig = FirebaseRemoteConfig.DefaultInstance;\n" +
                   "var mainAdNetwork = remoteConfig.GetValue(\"MainAdNetwork\");\n" +
                   "var useMetica = remoteConfig.GetValue(\"UseMetica\");\n" +
                   "if (mainAdNetwork.Source == ValueSource.RemoteValue)\n" +
                   "    MeticaIntegration.MeticaRemoteConfig.Apply(mainAdNetwork.StringValue);\n" +
                   "else if (useMetica.Source == ValueSource.RemoteValue)\n" +
                   "    MeticaIntegration.MeticaRemoteConfig.Apply(useMetica.BooleanValue);";
        }

        private static string TemplateText(string name) => ABAssignmentLibrary.TemplateText(name);

        private void UpdateFile(string path, string template, string name)
        {
            NextTick(() =>
            {
                if (!EditorUtility.DisplayDialog($"Update {name}",
                        $"Replace {path} with this tool's version?\n\nChanges made to it by hand are lost; " +
                        "the current file is backed up to MeticaIntegrationBackups/ first.",
                        "Replace", "Cancel"))
                    return;

                var log = new List<string>();
                try
                {
                    var text = TemplateText(template);
                    if (text == null)
                    {
                        log.Add($"This tool's {name} template is missing.");
                    }
                    else
                    {
                        SourcePatcher.WriteWithBackup(path, text);
                        log.Add($"Updated {path} to this tool's version (backup in MeticaIntegrationBackups/)");
                    }
                }
                catch (Exception e)
                {
                    Debug.LogException(e);
                    log.Add("Failed — see the Console: " + e.Message);
                }

                MeticaIntegrationLog.Record(LogTitle, log);
                AssetDatabase.Refresh();
                Finish(log);
            });
        }

        /// <summary>The package first (MeticaABAssignment.cs can't compile without it), then the file.</summary>
        private void SetUpStandaloneLibrary()
        {
            NextTick(() =>
            {
                if (ABAssignmentLibrary.PackageMissing().Count > 0)
                    ABAssignmentLibrary.Install(LogTitle, ok =>
                    {
                        var log = ok
                            ? WriteStandaloneLibrary()
                            : new List<string> { "MeticaABAssignment.cs not written: it needs the AB Assignment library to compile." };
                        MeticaIntegrationLog.Record(LogTitle, log);
                        AssetDatabase.Refresh();
                        Finish(log);
                    });
                else
                {
                    var log = WriteStandaloneLibrary();
                    MeticaIntegrationLog.Record(LogTitle, log);
                    AssetDatabase.Refresh();
                    Finish(log);
                }
            });
        }

        private static List<string> WriteStandaloneLibrary()
        {
            var log = new List<string>();
            var text = TemplateText(ABAssignmentLibrary.StandaloneTemplate);
            if (text == null)
            {
                log.Add("This tool's MeticaABAssignment template is missing.");
                return log;
            }

            var existed = ABAssignmentLibrary.StandaloneWritten;
            SourcePatcher.WriteWithBackup(ABAssignmentLibrary.StandalonePath, text);
            log.Add(existed
                ? $"Rewrote {ABAssignmentLibrary.StandalonePath} to this tool's version (backup in MeticaIntegrationBackups/)"
                : $"Wrote {ABAssignmentLibrary.StandalonePath}");
            return log;
        }

        private void RemoveStandaloneLibrary()
        {
            NextTick(() =>
            {
                if (!EditorUtility.DisplayDialog("Remove MeticaABAssignment.cs",
                        $"Delete {ABAssignmentLibrary.StandalonePath}? MainAdNetwork decides again from the next build. It is " +
                        "backed up to MeticaIntegrationBackups/ first; the package stays installed.", "Remove", "Cancel"))
                    return;

                var log = new List<string>();
                if (SourcePatcher.Delete(ABAssignmentLibrary.StandalonePath))
                    log.Add($"Removed {ABAssignmentLibrary.StandalonePath} (backup in MeticaIntegrationBackups/) — remove " +
                            "MeticaABAssignment.ReportRemoteConfig from your fetch handler, and the package in Package Manager " +
                            "if nothing else uses it.");
                MeticaIntegrationLog.Record(LogTitle, log);
                AssetDatabase.Refresh();
                Finish(log);
            });
        }

        // ── Shared ─────────────────────────────────────────────────────────────

        private void Finish(List<string> log)
        {
            if (this == null) return;
            _lastLog = log;
            _split = null;
            _form = null;
            _source = null;
            _customSplit = -1;
            RefreshOpenWindows();
            Rebuild();
        }

        private void ShowLastLog()
        {
            if (_lastLog.Count == 0) return;
            var log = El();
            foreach (var entry in _lastLog) log.Add(Text(entry, "mi-log__entry"));
            _content.Add(log);
        }

        private static Button OpenIntegrationButton() =>
            IconTextButton(MiIcon.Kind.Ad, "Open the Ads integration", MeticaIntegrationWindow.Open, "mi-btn--secondary");

        private static Label Line(string text) => Text(text, "mi-summary");

        private VisualElement Choice(StepChoice choice)
        {
            var block = El();
            var row = El("mi-choice");
            row.Add(Text(choice.Label, "mi-choice__label"));

            var select = new Button().With("mi-select");
            select.Add(Text(choice.Options[choice.Selected]));
            select.Add(new MiIcon(MiIcon.Kind.ChevronDown, 2f, "mi-icon--12"));
            select.clicked += () =>
            {
                var menu = new GenericMenu();
                for (var i = 0; i < choice.Options.Length; i++)
                {
                    var index = i;
                    menu.AddItem(new GUIContent(choice.Options[i]), i == choice.Selected, () =>
                    {
                        choice.OnChanged(index);
                        _lastLog.Clear();
                        NextTick(Rebuild);
                    });
                }
                menu.DropDown(select.worldBound);
            };
            row.Add(select);
            block.Add(row);
            if (choice.Caption != null) block.Add(Text(choice.Caption, "mi-caption"));
            return block;
        }

        /// <summary>Runs <paramref name="action"/> once, on the next editor update — never inside a UI callback.</summary>
        private static void NextTick(Action action)
        {
            EditorApplication.CallbackFunction tick = null;
            tick = () =>
            {
                EditorApplication.update -= tick;
                action();
            };
            EditorApplication.update += tick;
        }
    }
}
