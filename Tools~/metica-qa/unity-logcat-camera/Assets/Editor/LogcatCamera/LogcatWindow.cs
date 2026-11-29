using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEngine;
using R = GameDistrict.LogcatCamera.LogcatReflection;

namespace GameDistrict.LogcatCamera
{
    /// <summary>
    /// Drives Unity's own Android Logcat window through the same calls its UI makes: the device
    /// menu, "Filter by process id", the search field, row selection and its keyboard scrolling.
    /// Nothing is drawn by the camera; the window renders everything itself.
    /// </summary>
    internal static class LogcatWindow
    {
        const string RowTimeFormat = "MM-dd HH:mm:ss.fff";

        public static EditorWindow Open()
        {
            R.Require();
            var w = Invoke(R.ShowNewOrExisting, null) as EditorWindow;
            if (w == null)
                throw new CameraException("The Android Logcat window did not open.");
            if (R.WinRuntime.GetValue(w) == null)
                throw new CameraException("The Android Logcat window is open but not running: Android Build Support is not " +
                                          "installed for this Unity editor (Unity Hub > Installs > Add modules).");
            return w;
        }

        static object Runtime(EditorWindow w)
        {
            var rt = R.WinRuntime.GetValue(w);
            if (rt == null)
                throw new CameraException("The Android Logcat window lost its runtime (closed, or a script reload). Retry.");
            return rt;
        }

        static object UserSettings(EditorWindow w) => R.RtUserSettings.GetValue(Runtime(w));
        static object DeviceQuery(EditorWindow w) => R.RtDeviceQuery.GetValue(Runtime(w));
        static object Logcat(EditorWindow w) => R.WinLogcat.GetValue(w);

        /// <summary>Unwraps TargetInvocationException so the caller sees the package's own message.</summary>
        static object Invoke(MethodInfo m, object target, params object[] args)
        {
            try
            {
                return m.Invoke(target, args);
            }
            catch (TargetInvocationException e) when (e.InnerException != null)
            {
                throw new CameraException($"Android Logcat {m.Name} failed: {e.InnerException.Message}");
            }
        }

        public static string AdbPath(EditorWindow w)
        {
            var tools = R.RtTools.GetValue(Runtime(w));
            if (tools == null)
                return "";
            var adb = R.ToolsAdb.GetValue(tools);
            return adb == null ? "" : Invoke(R.AdbGetPath, adb) as string ?? "";
        }

        // -- device --
        static string DeviceId(object device) => device == null ? null : R.DevId.GetValue(device) as string;
        static bool Connected(object device) => device != null && R.DevState.GetValue(device).ToString() == "Connected";

        static List<string> KnownDevices(object dq)
        {
            var ids = new List<string>();
            if (R.DqDevices.GetValue(dq) is IEnumerable all)
            {
                foreach (var kv in all)
                {
                    var key = kv.GetType().GetProperty("Key")?.GetValue(kv) as string;
                    if (key != null)
                        ids.Add(key);
                }
            }
            return ids;
        }

        public static string SelectDevice(EditorWindow w, string deviceId)
        {
            if (string.IsNullOrEmpty(deviceId))
                throw new CameraException("setDevice needs deviceId (the adb serial).");
            var dq = DeviceQuery(w);
            Invoke(R.DqUpdateDevices, dq, true);
            var device = Invoke(R.DqGetDevice, dq, deviceId);
            if (device == null)
            {
                var known = KnownDevices(dq);
                throw new CameraException($"Device '{deviceId}' is not in the Logcat window's device list " +
                                          $"({(known.Count > 0 ? string.Join(", ", known) : "it lists none")}). " +
                                          "Is it attached, and do Unity and the runner use the same adb?");
            }
            if (!Connected(device))
                throw new CameraException($"Device '{deviceId}' is {R.DevState.GetValue(device)} in the Logcat window, not Connected.");
            if (DeviceId(R.DqSelectedDevice.GetValue(dq)) != deviceId)
                Invoke(R.DqSelectDevice, dq, device, true);
            if (DeviceId(R.DqSelectedDevice.GetValue(dq)) != deviceId)
                throw new CameraException($"The Logcat window did not select device '{deviceId}'.");
            return R.DevDisplayName.GetValue(device) as string ?? deviceId;
        }

        static void RequireDevice(EditorWindow w)
        {
            if (DeviceId(R.DqSelectedDevice.GetValue(DeviceQuery(w))) == null)
                throw new CameraException("No device is selected in the Logcat window: call setDevice first.");
        }

        /// <summary>
        /// Priority Verbose and no tag filter, so no proof line is hidden by an earlier session's settings.
        /// Returns what was changed.
        /// </summary>
        public static List<string> ShowAllLines(EditorWindow w)
        {
            var changed = new List<string>();
            var us = UserSettings(w);
            var verbose = Enum.Parse(R.PriorityType, "Verbose");
            var priority = R.UsSelectedPriority.GetValue(us);
            if (!Equals(priority, verbose))
            {
                Invoke(R.SetSelectedPriority, w, verbose);
                changed.Add($"priority {priority} -> Verbose");
            }
            var tags = R.UsTags.GetValue(us);
            // null means the "No Filter" entry is on, so every tag shows
            if (Invoke(R.TagsGetSelected, tags, false) is string[] selected)
            {
                const int noFilter = 1; // AndroidLogcatTagType.NoFilter
                Invoke(R.TagsTagSelected, tags, null, null, noFilter);
                changed.Add($"tags [{string.Join(", ", selected)}] -> No Filter");
            }
            return changed;
        }

        // -- process --
        public static void SelectProcess(EditorWindow w, string package, int pid)
        {
            if (string.IsNullOrEmpty(package) || pid <= 0)
                throw new CameraException("selectProcess needs package and pid (the app's current process id).");
            RequireDevice(w);
            Invoke(R.FilterByProcessId, w, pid);
            var process = R.UsLastSelectedProcess.GetValue(UserSettings(w));
            if (process == null)
                throw new CameraException($"The Logcat window did not select process {pid}.");
            var name = R.PiName.GetValue(process) as string ?? "";
            var selectedPid = (int)R.PiPid.GetValue(process);
            if (selectedPid != pid)
                throw new CameraException($"The Logcat window selected process {selectedPid}, not {pid}.");
            if (name != package && !name.StartsWith(package + ":", StringComparison.Ordinal))
                throw new CameraException($"Process {pid} is '{name}', not {package}: the app restarted, or the pid is stale.");
        }

        public static (string name, int pid) SelectedProcess(EditorWindow w)
        {
            var process = R.UsLastSelectedProcess.GetValue(UserSettings(w));
            if (process == null)
                return ("", 0);
            return (R.PiName.GetValue(process) as string ?? "", (int)R.PiPid.GetValue(process));
        }

        public static bool LogcatRunningFor(EditorWindow w, int pid)
        {
            var lc = Logcat(w);
            return lc != null && (bool)R.LcIsConnected.GetValue(lc) && (int)R.LcPackagePid.GetValue(lc) == pid;
        }

        // -- search field --
        public static void SetSearch(EditorWindow w, string text)
        {
            text = text ?? "";
            RequireDevice(w);
            // plain text, any case: a filter like "[admob]" must not be read as a regular expression
            var options = new List<object> { R.UsFilterOptions.GetValue(UserSettings(w)) };
            var lc = Logcat(w);
            if (lc != null)
                options.Add(R.LcFilterOptions.GetValue(lc));
            foreach (var o in options)
            {
                R.FoRegex.SetValue(o, false);
                R.FoMatchCase.SetValue(o, false);
            }
            Invoke(R.SetFilter, w, text);
            // a search box being edited shows its own buffer; release it so it shows the new text
            GUIUtility.keyboardControl = 0;
            Invoke(R.UpdateStatusBar, w);
            foreach (var o in options)
            {
                var now = R.FoFilter.GetValue(o) as string;
                if (now != text)
                    throw new CameraException($"The Logcat search field holds '{now}', not '{text}'.");
            }
            w.Repaint();
        }

        public static string Search(EditorWindow w) => R.FoFilter.GetValue(R.UsFilterOptions.GetValue(UserSettings(w))) as string ?? "";

        // -- rows --
        public static IList Entries(EditorWindow w)
        {
            var value = R.WinFilteredEntries.GetValue(w);
            if (value is IList list)
                return list;
            var copy = new List<object>();
            if (value is IEnumerable all)
                foreach (var e in all)
                    copy.Add(e);
            return copy;
        }

        static string RowKey(object entry)
        {
            var time = ((DateTime)R.EnDateTime.GetValue(entry)).ToString(RowTimeFormat, CultureInfo.InvariantCulture);
            return $"{time}|{R.EnPid.GetValue(entry)}|{R.EnTid.GetValue(entry)}|{((string)R.EnTag.GetValue(entry))?.Trim()}|" +
                   ((string)R.EnMessage.GetValue(entry))?.TrimEnd();
        }

        static string RowKey(Row r) => $"{r.time}|{r.pid}|{r.tid}|{r.tag?.Trim()}|{r.message?.TrimEnd()}";

        /// <summary>Index in the window's filtered list for each row, or -1. A row matches one entry at most.</summary>
        public static int[] Find(EditorWindow w, Row[] rows)
        {
            var entries = Entries(w);
            var byKey = new Dictionary<string, Queue<int>>();
            for (var i = 0; i < entries.Count; i++)
            {
                var key = RowKey(entries[i]);
                if (!byKey.TryGetValue(key, out var q))
                    byKey[key] = q = new Queue<int>();
                q.Enqueue(i);
            }
            var found = new int[rows.Length];
            for (var r = 0; r < rows.Length; r++)
                found[r] = byKey.TryGetValue(RowKey(rows[r]), out var q) && q.Count > 0 ? q.Dequeue() : -1;
            return found;
        }

        /// <summary>Waits for the rows to arrive, selects them and scrolls them into view.</summary>
        public static IEnumerator Highlight(EditorWindow w, Row[] rows, float timeoutSeconds, Response res)
        {
            RequireDevice(w);
            if (rows == null || rows.Length == 0)
                throw new CameraException("highlight needs rows.");
            var wait = timeoutSeconds > 0 ? timeoutSeconds : 20;
            var deadline = EditorApplication.timeSinceStartup + wait;
            int[] found;
            while (true)
            {
                found = Find(w, rows);
                if (found.All(i => i >= 0))
                    break;
                if (EditorApplication.timeSinceStartup > deadline)
                {
                    var missing = rows.Where((r, i) => found[i] < 0).Select(r => $"'{r.time} {r.pid} {r.tag}: {r.message}'");
                    throw new CameraException($"Not in the Logcat window after {wait:0} s (search '{Search(w)}', " +
                                              $"{Entries(w).Count} rows shown): {string.Join("; ", missing)}");
                }
                yield return null;
            }

            var entries = Entries(w);
            Invoke(R.LcClearSelected, Logcat(w));
            foreach (var i in found)
                R.EnSelected.SetValue(entries[i], true);

            // the same as the window's own Up/Down keys: stop auto scroll, scroll to the item
            R.UsAutoScroll.SetValue(UserSettings(w), Enum.Parse(R.AutoScrollType, "Disabled"));
            w.Focus();
            // last row first, then the first one: when they fit on one screen, both end up in view
            yield return ScrollTo(w, found.Max());
            yield return ScrollTo(w, found.Min());
            res.indices = found;
            res.entries = entries.Count;
        }

        static IEnumerator ScrollTo(EditorWindow w, int index)
        {
            var scroll = R.WinScrollData.GetValue(w);
            R.SdScrollTo.SetValue(scroll, index);
            var deadline = EditorApplication.timeSinceStartup + 5;
            // the window resets it to -1 once it has scrolled, on its next repaint
            while ((int)R.SdScrollTo.GetValue(scroll) >= 0)
            {
                if (EditorApplication.timeSinceStartup > deadline)
                    throw new CameraException("The Logcat window did not repaint to scroll (is it hidden behind another tab, " +
                                              "or is the editor minimized?).");
                w.Repaint();
                yield return null;
            }
        }

        // -- layout, for boxes drawn later on the screenshot --
        public static RowBox[] RowBoxes(EditorWindow w, int[] indices)
        {
            if (indices == null)
                return new RowBox[0];
            var settings = R.RtSettings.GetValue(Runtime(w));
            var columns = (Array)R.SettingsColumnData.GetValue(settings);
            var time = columns.GetValue(1); // Column.Time
            var timeRect = (Rect)R.CdItemSize.GetValue(time);
            var timeShown = (bool)R.CdEnabled.GetValue(time);
            var rowHeight = Convert.ToSingle(R.StEntryHeight.GetValue(null));
            var scroll = (Vector2)R.WinScrollPosition.GetValue(w);
            // header row: its rect is in every column's itemSize; rows start under it
            var top = timeRect.y + timeRect.height;
            var size = w.position.size;
            const float bottomBars = 40; // status bar + horizontal scrollbar
            return indices.Select(i =>
            {
                var y = top + rowHeight * i - scroll.y;
                return new RowBox
                {
                    index = i,
                    x = 0, y = y, width = size.x, height = rowHeight,
                    timeX = timeShown ? timeRect.x - scroll.x : -1, timeWidth = timeShown ? timeRect.width : 0,
                    visible = y >= top && y + rowHeight <= size.y - bottomBars,
                };
            }).ToArray();
        }
    }
}
