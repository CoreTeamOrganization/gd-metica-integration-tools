using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using UnityEditor;
using UnityEngine;

namespace GameDistrict.LogcatCamera
{
    internal class CameraException : Exception
    {
        public CameraException(string message) : base(message) { }
    }

    [Serializable]
    internal class Row
    {
        public string time;     // "11-28 14:30:00.300", as in `adb logcat -v threadtime`
        public int pid;
        public int tid;
        public string tag;
        public string message;
    }

    [Serializable]
    internal class Request
    {
        public string deviceId;
        public string package;
        public int pid;
        public string filter;
        public Row[] rows;
        public float timeoutSeconds;
        public string path;
        public float scale;
        public bool flipY;
        public float x, y, width, height;   // show: where a floating window goes
    }

    [Serializable]
    internal class RowBox
    {
        public int index;
        public float x, y, width, height;   // points, from the window's top-left
        public float timeX, timeWidth;      // the Time column (timeX -1 when hidden)
        public bool visible;
    }

    [Serializable]
    internal class RectF
    {
        public float x, y, width, height;
    }

    [Serializable]
    internal class Response
    {
        public bool ok = true;
        public string error = "";
        public string command = "";
        public string[] missing = new string[0];
        public string[] changed = new string[0];
        // probe
        public string packageVersion = "";
        public string verifiedVersion = string.Join(", ", LogcatReflection.VerifiedVersions);
        public string unityVersion = "";
        public string platform = "";
        public int editorPid;
        public string adbPath = "";
        public float pixelsPerPoint;
        // state
        public string device = "";
        public string process = "";
        public int processId;
        public string filter = "";
        public bool connected;
        // highlight
        public int[] indices = new int[0];
        public int entries;
        // capture
        public string path = "";
        public int width, height;
        public float scale;
        public bool docked;
        public RectF window;
        public RowBox[] rows = new RowBox[0];
    }

    /// <summary>
    /// The Logcat Camera's local HTTP server. The metica-qa runner POSTs JSON to
    /// http://127.0.0.1:8686/&lt;command&gt;; commands run one at a time on Unity's main thread.
    ///
    /// <para>Commands: probe, show, setDevice, selectProcess, setFilter, highlight, capture.
    /// Errors come back as HTTP 500 with {"ok": false, "error": "..."}; nothing is ever guessed.</para>
    /// </summary>
    [InitializeOnLoad]
    internal static class CameraServer
    {
        public const int DefaultPort = 8686;
        const string PortEnv = "LOGCAT_CAMERA_PORT";
        static readonly TimeSpan RequestTimeout = TimeSpan.FromSeconds(180);

        class Job
        {
            public string Command;
            public string Json;
            public int Status = 200;
            public string Body;
            public readonly ManualResetEventSlim Done = new ManualResetEventSlim(false);
            public readonly Response Response = new Response();
        }

        static HttpListener s_Listener;
        static readonly object s_Lock = new object();
        static readonly Queue<Job> s_Queue = new Queue<Job>();
        static readonly Stack<IEnumerator> s_Stack = new Stack<IEnumerator>();
        static Job s_Current;

        public static int Port { get; private set; } = DefaultPort;

        static CameraServer()
        {
            // a screenshot needs a screen
            if (Application.isBatchMode)
                return;
            EditorApplication.update += Tick;
            AssemblyReloadEvents.beforeAssemblyReload += Stop;
            EditorApplication.quitting += Stop;
            Start();
        }

        [MenuItem("GameDistrict/Logcat Camera/Restart Server")]
        static void RestartMenu()
        {
            Stop();
            Start();
        }

        [MenuItem("GameDistrict/Logcat Camera/Check")]
        static void CheckMenu()
        {
            var missing = LogcatReflection.Missing;
            if (missing.Count == 0 && LogcatReflection.VersionOk)
                Debug.Log($"[LogcatCamera] Ready on http://127.0.0.1:{Port}/ (Android Logcat {LogcatReflection.InstalledVersion}).");
            else
                Debug.LogError("[LogcatCamera] Not ready: " + Describe());
        }

        static string Describe()
        {
            try
            {
                LogcatReflection.Require();
                return "ok";
            }
            catch (CameraException e)
            {
                return e.Message;
            }
        }

        static void Start()
        {
            var env = Environment.GetEnvironmentVariable(PortEnv);
            Port = int.TryParse(env, out var p) && p > 0 ? p : DefaultPort;
            try
            {
                var listener = new HttpListener();
                // loopback only: nothing outside this machine can reach the camera
                listener.Prefixes.Add($"http://127.0.0.1:{Port}/");
                listener.Prefixes.Add($"http://localhost:{Port}/");
                listener.Start();
                s_Listener = listener;
            }
            catch (Exception e)
            {
                s_Listener = null;
                Debug.LogError($"[LogcatCamera] Could not listen on port {Port}: {e.Message}. Another Unity editor with the " +
                               $"camera open? Close it, or set {PortEnv} and pass --camera http://127.0.0.1:<port> to metica-qa.");
                return;
            }
            new Thread(Listen) { IsBackground = true, Name = "LogcatCamera" }.Start();
            var state = Describe();
            if (state == "ok")
                Debug.Log($"[LogcatCamera] Listening on http://127.0.0.1:{Port}/ (Android Logcat {LogcatReflection.InstalledVersion}).");
            else
                Debug.LogError($"[LogcatCamera] Listening on http://127.0.0.1:{Port}/, but every command will fail: {state}");
        }

        static void Stop()
        {
            var listener = s_Listener;
            s_Listener = null;
            try
            {
                listener?.Stop();
                listener?.Close();
            }
            catch (Exception)
            {
                // closing a listener that is already gone
            }
            lock (s_Lock)
            {
                while (s_Queue.Count > 0)
                    Fail(s_Queue.Dequeue(), 503, "The Unity editor is reloading scripts or closing.");
            }
            if (s_Current != null)
            {
                Fail(s_Current, 503, "The Unity editor is reloading scripts or closing.");
                s_Current = null;
                s_Stack.Clear();
            }
        }

        // -- HTTP thread --
        static void Listen()
        {
            while (true)
            {
                var listener = s_Listener;
                if (listener == null || !listener.IsListening)
                    return;
                HttpListenerContext ctx;
                try
                {
                    ctx = listener.GetContext();
                }
                catch (Exception)
                {
                    return; // stopped
                }
                ThreadPool.QueueUserWorkItem(_ => Handle(ctx));
            }
        }

        static void Handle(HttpListenerContext ctx)
        {
            int status;
            string body;
            try
            {
                string json;
                using (var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8))
                    json = reader.ReadToEnd();
                var job = new Job { Command = ctx.Request.Url.AbsolutePath.Trim('/'), Json = json };
                lock (s_Lock)
                    s_Queue.Enqueue(job);
                if (job.Done.Wait(RequestTimeout))
                {
                    status = job.Status;
                    body = job.Body;
                }
                else
                {
                    status = 504;
                    body = ErrorJson(job.Command, "The Unity editor did not answer in time: busy compiling, paused on a " +
                                                  "dialog, or in Play Mode with the editor frozen.");
                }
            }
            catch (Exception e)
            {
                status = 500;
                body = ErrorJson("", e.Message);
            }
            try
            {
                var bytes = Encoding.UTF8.GetBytes(body ?? "{}");
                ctx.Response.StatusCode = status;
                ctx.Response.ContentType = "application/json; charset=utf-8";
                ctx.Response.ContentLength64 = bytes.Length;
                ctx.Response.OutputStream.Write(bytes, 0, bytes.Length);
                ctx.Response.Close();
            }
            catch (Exception)
            {
                // the client went away
            }
        }

        static string ErrorJson(string command, string message)
        {
            return "{\"ok\":false,\"command\":\"" + Escape(command) + "\",\"error\":\"" + Escape(message) + "\"}";
        }

        static string Escape(string s)
        {
            var sb = new StringBuilder();
            foreach (var c in s ?? "")
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < ' ')
                            sb.Append("\\u").Append(((int)c).ToString("x4"));
                        else
                            sb.Append(c);
                        break;
                }
            }
            return sb.ToString();
        }

        // -- main thread --
        static void Tick()
        {
            if (s_Current == null)
            {
                lock (s_Lock)
                {
                    if (s_Queue.Count == 0)
                        return;
                    s_Current = s_Queue.Dequeue();
                }
                s_Stack.Clear();
                try
                {
                    var req = string.IsNullOrWhiteSpace(s_Current.Json) ? new Request() : JsonUtility.FromJson<Request>(s_Current.Json);
                    s_Current.Response.command = s_Current.Command;
                    s_Stack.Push(Commands.Run(s_Current.Command, req ?? new Request(), s_Current.Response));
                }
                catch (Exception e)
                {
                    Complete(e);
                    return;
                }
            }

            try
            {
                while (s_Stack.Count > 0)
                {
                    var top = s_Stack.Peek();
                    if (!top.MoveNext())
                    {
                        s_Stack.Pop();
                        continue;
                    }
                    if (top.Current is IEnumerator child)
                    {
                        s_Stack.Push(child);
                        continue;
                    }
                    return; // yielded: carry on next editor update
                }
                Complete(null);
            }
            catch (Exception e)
            {
                Complete(e);
            }
        }

        static void Complete(Exception e)
        {
            var job = s_Current;
            s_Current = null;
            s_Stack.Clear();
            if (job == null)
                return;
            if (e == null)
            {
                job.Status = 200;
                job.Body = JsonUtility.ToJson(job.Response);
                job.Done.Set();
                return;
            }
            var inner = e is System.Reflection.TargetInvocationException tie && tie.InnerException != null ? tie.InnerException : e;
            var known = inner is CameraException;
            if (!known)
                Debug.LogException(inner);
            Fail(job, 500, known ? inner.Message : $"{inner.GetType().Name}: {inner.Message}");
        }

        static void Fail(Job job, int status, string message)
        {
            job.Response.ok = false;
            job.Response.error = message;
            job.Status = status;
            try
            {
                job.Body = JsonUtility.ToJson(job.Response);
            }
            catch (Exception)
            {
                job.Body = ErrorJson(job.Command, message);
            }
            job.Done.Set();
        }
    }
}
