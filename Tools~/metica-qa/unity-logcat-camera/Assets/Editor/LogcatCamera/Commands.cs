using System.Collections;
using System.Linq;
using UnityEditor;
using UnityEngine;

namespace GameDistrict.LogcatCamera
{
    /// <summary>One coroutine per HTTP command. Each fills the response or throws CameraException.</summary>
    internal static class Commands
    {
        public static IEnumerator Run(string command, Request req, Response res)
        {
            switch (command)
            {
                case "probe": return Probe(res);
                case "show": return Show(req, res);
                case "setDevice": return SetDevice(req, res);
                case "selectProcess": return SelectProcess(req, res);
                case "setFilter": return SetFilter(req, res);
                case "highlight": return Highlight(req, res);
                case "capture": return Capture(req, res);
                default:
                    throw new CameraException($"Unknown command '{command}'. Commands: probe, show, setDevice, selectProcess, " +
                                              "setFilter, highlight, capture.");
            }
        }

        static void State(EditorWindow w, Response res)
        {
            var (name, pid) = LogcatWindow.SelectedProcess(w);
            res.process = name;
            res.processId = pid;
            res.filter = LogcatWindow.Search(w);
            res.connected = pid > 0 && LogcatWindow.LogcatRunningFor(w, pid);
        }

        /// <summary>Everything the runner checks before a run. Answers even when not ready, with why.</summary>
        static IEnumerator Probe(Response res)
        {
            res.missing = LogcatReflection.Missing.ToArray();
            res.packageVersion = LogcatReflection.InstalledVersion;
            res.unityVersion = Application.unityVersion;
            res.platform = Application.platform.ToString();
            res.editorPid = System.Diagnostics.Process.GetCurrentProcess().Id;
            res.pixelsPerPoint = EditorGUIUtility.pixelsPerPoint;
            // fails with the reason when the version or a member is wrong
            var w = LogcatWindow.Open();
            res.adbPath = LogcatWindow.AdbPath(w);
            State(w, res);
            yield break;
        }

        static IEnumerator Show(Request req, Response res)
        {
            var w = LogcatWindow.Open();
            if (req.width > 0 && req.height > 0 && !w.docked)
                w.position = new Rect(req.x, req.y, req.width, req.height);
            w.Focus();
            yield return null;
            res.docked = w.docked;
            var pos = w.position;
            res.window = new RectF { x = pos.x, y = pos.y, width = pos.width, height = pos.height };
        }

        static IEnumerator SetDevice(Request req, Response res)
        {
            var w = LogcatWindow.Open();
            res.device = LogcatWindow.SelectDevice(w, req.deviceId);
            res.changed = LogcatWindow.ShowAllLines(w).ToArray();
            yield return null;
            State(w, res);
        }

        /// <summary>
        /// The app's process by id. The id changes on every launch, so the runner calls this after
        /// each one; the window then reads that process's log from the start of the device buffer.
        /// </summary>
        static IEnumerator SelectProcess(Request req, Response res)
        {
            var w = LogcatWindow.Open();
            LogcatWindow.SelectProcess(w, req.package, req.pid);
            res.changed = LogcatWindow.ShowAllLines(w).ToArray();
            var deadline = EditorApplication.timeSinceStartup + (req.timeoutSeconds > 0 ? req.timeoutSeconds : 10);
            while (!LogcatWindow.LogcatRunningFor(w, req.pid))
            {
                if (EditorApplication.timeSinceStartup > deadline)
                    throw new CameraException($"The Logcat window selected {req.package} ({req.pid}) but its logcat did not start.");
                yield return null;
            }
            State(w, res);
        }

        static IEnumerator SetFilter(Request req, Response res)
        {
            var w = LogcatWindow.Open();
            LogcatWindow.SetSearch(w, req.filter);
            yield return null;
            State(w, res);
        }

        static IEnumerator Highlight(Request req, Response res)
        {
            var w = LogcatWindow.Open();
            yield return LogcatWindow.Highlight(w, req.rows, req.timeoutSeconds, res);
            State(w, res);
        }

        static IEnumerator Capture(Request req, Response res)
        {
            var w = LogcatWindow.Open();
            State(w, res);
            if (res.processId <= 0 || !res.connected)
                throw new CameraException("The Logcat window has no running process selected: call setDevice and selectProcess first.");
            yield return WindowCapture.Capture(w, req, res);
            // the rows selected by the last highlight, where they sit in this capture
            var entries = LogcatWindow.Entries(w);
            var selected = Enumerable.Range(0, entries.Count)
                .Where(i => (bool)LogcatReflection.EnSelected.GetValue(entries[i])).ToArray();
            res.indices = selected;
            res.entries = entries.Count;
            res.rows = LogcatWindow.RowBoxes(w, selected);
        }
    }
}
