using System;
using System.Collections;
using System.IO;
using System.Runtime.InteropServices;
using UnityEditor;
using UnityEditorInternal;
using UnityEngine;

namespace GameDistrict.LogcatCamera
{
    /// <summary>
    /// Reads the Logcat window's pixels off the screen, exactly as the tester sees it.
    ///
    /// <para><c>EditorWindow.position</c> is in points; the screen is in pixels. Both are multiplied by
    /// <c>EditorGUIUtility.pixelsPerPoint</c> (2 on Retina, 1.25 / 1.5 with Windows display scaling).
    /// A request can pass <c>scale</c> to override it.</para>
    /// </summary>
    internal static class WindowCapture
    {
#if UNITY_EDITOR_WIN
        [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hWnd);
        [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
        [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
        [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hWnd);
        const int SW_RESTORE = 9;
#endif

        /// <summary>
        /// Unity in front of everything else, or an exception. On Windows the runner first calls
        /// AllowSetForegroundWindow for this process; on macOS it activates Unity itself.
        /// </summary>
        public static void BringToFront(EditorWindow w)
        {
#if UNITY_EDITOR_WIN
            var me = System.Diagnostics.Process.GetCurrentProcess();
            var main = me.MainWindowHandle;
            if (main != IntPtr.Zero)
            {
                if (IsIconic(main))
                    ShowWindow(main, SW_RESTORE);
                SetForegroundWindow(main);
            }
            w.Focus();
            GetWindowThreadProcessId(GetForegroundWindow(), out var frontPid);
            if (frontPid != (uint)me.Id)
                throw new CameraException("Unity is not the front window, so a screen capture would show whatever covers it. " +
                                          "Click the Unity editor once, then retry.");
#else
            w.Focus();
#endif
        }

        public static IEnumerator Capture(EditorWindow w, Request req, Response res)
        {
            if (string.IsNullOrEmpty(req.path))
                throw new CameraException("capture needs path (where to write the PNG).");
            if (!Path.IsPathRooted(req.path))
                throw new CameraException($"capture path must be absolute: {req.path}");

            BringToFront(w);
            w.Repaint();
            if (LogcatReflection.RepaintImmediately != null)
                LogcatReflection.RepaintImmediately.Invoke(w, null);
            // let the OS finish raising and compositing the window
            var until = EditorApplication.timeSinceStartup + 0.4;
            while (EditorApplication.timeSinceStartup < until)
                yield return null;
            BringToFront(w);

            var scale = req.scale > 0 ? req.scale : EditorGUIUtility.pixelsPerPoint;
            var pos = w.position;
            var x = Mathf.RoundToInt(pos.x * scale);
            var y = Mathf.RoundToInt(pos.y * scale);
            var width = Mathf.RoundToInt(pos.width * scale);
            var height = Mathf.RoundToInt(pos.height * scale);
            if (width <= 0 || height <= 0)
                throw new CameraException($"The Logcat window has no size on screen ({pos}).");

            var pixels = InternalEditorUtility.ReadScreenPixel(new Vector2(x, y), width, height);
            if (pixels == null || pixels.Length != width * height)
                throw new CameraException($"Read {pixels?.Length ?? 0} pixels from the screen, expected {width * height}.");
            if (Uniform(pixels))
                throw new CameraException("Every captured pixel is the same colour: the screen could not be read. On macOS, give " +
                                          "Unity Screen Recording permission (System Settings > Privacy & Security); " +
                                          "everywhere, check the window is on a connected screen and not minimized.");
            if (req.flipY)
                FlipRows(pixels, width, height);

            var tex = new Texture2D(width, height, TextureFormat.RGB24, false);
            try
            {
                tex.SetPixels(pixels);
                tex.Apply();
                var png = tex.EncodeToPNG();
                Directory.CreateDirectory(Path.GetDirectoryName(req.path));
                File.WriteAllBytes(req.path, png);
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(tex);
            }

            res.path = req.path;
            res.width = width;
            res.height = height;
            res.scale = scale;
            res.window = new RectF { x = pos.x, y = pos.y, width = pos.width, height = pos.height };
            res.docked = w.docked;
        }

        static bool Uniform(Color[] pixels)
        {
            var first = pixels[0];
            for (var i = 1; i < pixels.Length; i += 7)
                if (pixels[i] != first)
                    return false;
            return true;
        }

        static void FlipRows(Color[] pixels, int width, int height)
        {
            var row = new Color[width];
            for (var top = 0; top < height / 2; top++)
            {
                var bottom = height - 1 - top;
                Array.Copy(pixels, top * width, row, 0, width);
                Array.Copy(pixels, bottom * width, pixels, top * width, width);
                Array.Copy(row, 0, pixels, bottom * width, width);
            }
        }
    }
}
