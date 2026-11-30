using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;

namespace GameDistrict.LogcatCamera
{
    /// <summary>
    /// Every member of com.unity.mobile.android-logcat the camera uses, found by name once.
    ///
    /// <para>The package keeps its window internal, so there is no public API to drive it. The camera
    /// is checked against the versions in <see cref="VerifiedVersions"/> (every member it uses was compared
    /// with each version's source; 1.4.5 to 1.4.7 differ by one line it does not use). Any other version,
    /// or any member not found, stops every command with the list of what is missing: the camera
    /// never draws or imitates the window itself.</para>
    /// </summary>
    internal static class LogcatReflection
    {
        public const string PackageName = "com.unity.mobile.android-logcat";
        public const string VerifiedVersion = "1.4.7";   // what unity-logcat-camera's manifest pins
        public static readonly string[] VerifiedVersions = { "1.4.5", "1.4.6", "1.4.7" };
        const string AssemblyName = "Unity.Mobile.AndroidLogcat.Editor";
        const string Ns = "Unity.Android.Logcat.";
        const BindingFlags All = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static;

        static bool s_Bound;
        static readonly List<string> s_Missing = new List<string>();
        static Assembly s_Assembly;

        public static string InstalledVersion { get; private set; } = "";

        // AndroidLogcatConsoleWindow
        public static Type WindowType;
        public static MethodInfo ShowNewOrExisting, FilterByProcessId, SetFilter, UpdateStatusBar, SetSelectedPriority;
        public static FieldInfo WinRuntime, WinLogcat, WinScrollData, WinScrollPosition;
        public static PropertyInfo WinFilteredEntries, SdScrollTo;

        // AndroidLogcatRuntimeBase
        public static PropertyInfo RtDeviceQuery, RtUserSettings, RtTools, RtSettings;

        // AndroidLogcatDeviceQueryBase, IAndroidLogcatDevice
        public static MethodInfo DqUpdateDevices, DqGetDevice, DqSelectDevice;
        public static PropertyInfo DqSelectedDevice, DqDevices, DevId, DevState, DevDisplayName;

        // AndroidLogcatUserSettings, FilterOptions, AndroidLogcatTags, ProcessInformation
        public static PropertyInfo UsFilterOptions, UsAutoScroll, UsSelectedPriority, UsTags, UsLastSelectedProcess;
        public static PropertyInfo FoFilter, FoRegex, FoMatchCase;
        public static MethodInfo TagsGetSelected, TagsTagSelected;
        public static FieldInfo PiName, PiPid;
        public static Type AutoScrollType, PriorityType;

        // AndroidLogcat (the running logcat of the window), LogcatEntry
        public static PropertyInfo LcFilterOptions, LcIsConnected, LcPackagePid;
        public static MethodInfo LcClearSelected;
        public static PropertyInfo EnSelected;
        public static FieldInfo EnDateTime, EnPid, EnTid, EnTag, EnMessage;

        // adb path, row layout
        public static PropertyInfo ToolsAdb;
        public static MethodInfo AdbGetPath;
        public static PropertyInfo SettingsColumnData;
        public static FieldInfo CdItemSize, CdEnabled, StEntryHeight;

        // optional: a synchronous repaint, so a capture never waits on the next frame
        public static MethodInfo RepaintImmediately;

        public static IReadOnlyList<string> Missing
        {
            get { Bind(); return s_Missing; }
        }

        public static bool VersionOk
        {
            get { Bind(); return VerifiedVersions.Contains(InstalledVersion); }
        }

        /// <summary>Throws with what is wrong, unless the package is the verified version and every member was found.</summary>
        public static void Require()
        {
            Bind();
            if (s_Assembly == null)
                throw new CameraException($"The {PackageName} package is not installed in this project. " +
                                          $"Packages/manifest.json must have \"{PackageName}\": \"{VerifiedVersion}\".");
            if (!VerifiedVersions.Contains(InstalledVersion))
                throw new CameraException($"Android Logcat is {InstalledVersion}; the Logcat Camera is verified only against " +
                                          $"{string.Join(", ", VerifiedVersions)}. Pin \"{PackageName}\": \"{VerifiedVersion}\" in Packages/manifest.json.");
            if (s_Missing.Count > 0)
                throw new CameraException($"Android Logcat {InstalledVersion} does not have what the camera needs (" +
                                          string.Join(", ", s_Missing) + "). The camera stops rather than guess.");
        }

        static void Bind()
        {
            if (s_Bound)
                return;
            s_Bound = true;
            s_Missing.Clear();

            s_Assembly = AppDomain.CurrentDomain.GetAssemblies().FirstOrDefault(a => a.GetName().Name == AssemblyName);
            if (s_Assembly == null)
            {
                s_Missing.Add("assembly " + AssemblyName);
                return;
            }
            var info = UnityEditor.PackageManager.PackageInfo.FindForAssembly(s_Assembly);
            InstalledVersion = info != null ? info.version : "unknown";

            WindowType = T("AndroidLogcatConsoleWindow");
            var runtime = T("AndroidLogcatRuntimeBase");
            var deviceQuery = T("AndroidLogcatDeviceQueryBase");
            var device = T("IAndroidLogcatDevice");
            var userSettings = T("AndroidLogcatUserSettings");
            var filterOptions = T("FilterOptions");
            var tags = T("AndroidLogcatTags");
            var process = T("ProcessInformation");
            var logcat = T("AndroidLogcat");
            var entry = T("LogcatEntry");
            var scrollData = T("AndroidLogcatConsoleWindow+ScrollData");
            var tools = T("AndroidTools");
            var adb = T("AndroidBridge+ADB");
            var settings = T("AndroidLogcatSettings");
            var columnData = T("ColumnData");
            var styles = T("AndroidLogcatStyles");
            AutoScrollType = T("AutoScroll");
            PriorityType = T("Priority");

            ShowNewOrExisting = M(WindowType, "ShowNewOrExisting");
            FilterByProcessId = M(WindowType, "FilterByProcessId", typeof(int));
            SetFilter = M(WindowType, "SetFilter", typeof(string));
            UpdateStatusBar = M(WindowType, "UpdateStatusBar");
            SetSelectedPriority = PriorityType == null ? Miss(WindowType, "SetSelectedPriority") : M(WindowType, "SetSelectedPriority", PriorityType);
            WinRuntime = F(WindowType, "m_Runtime");
            WinLogcat = F(WindowType, "m_Logcat");
            WinScrollData = F(WindowType, "m_ScrollData");
            WinScrollPosition = F(WindowType, "m_ScrollPosition");
            WinFilteredEntries = P(WindowType, "FilteredEntries");
            SdScrollTo = P(scrollData, "ScrollToItemWhileInDisabled");

            RtDeviceQuery = P(runtime, "DeviceQuery");
            RtUserSettings = P(runtime, "UserSettings");
            RtTools = P(runtime, "Tools");
            RtSettings = P(runtime, "Settings");

            DqUpdateDevices = M(deviceQuery, "UpdateConnectedDevicesList", typeof(bool));
            DqGetDevice = M(deviceQuery, "GetDevice", typeof(string));
            DqSelectDevice = device == null ? Miss(deviceQuery, "SelectDevice") : M(deviceQuery, "SelectDevice", device, typeof(bool));
            DqSelectedDevice = P(deviceQuery, "SelectedDevice");
            DqDevices = P(deviceQuery, "Devices");
            DevId = P(device, "Id");
            DevState = P(device, "State");
            DevDisplayName = P(device, "DisplayName");

            UsFilterOptions = P(userSettings, "FilterOptions");
            UsAutoScroll = P(userSettings, "AutoScroll");
            UsSelectedPriority = P(userSettings, "SelectedPriority");
            UsTags = P(userSettings, "Tags");
            UsLastSelectedProcess = P(userSettings, "LastSelectedProcess");
            FoFilter = P(filterOptions, "Filter");
            FoRegex = P(filterOptions, "UseRegularExpressions");
            FoMatchCase = P(filterOptions, "MatchCase");
            TagsGetSelected = M(tags, "GetSelectedTags", typeof(bool));
            TagsTagSelected = M(tags, "TagSelected", typeof(object), typeof(string[]), typeof(int));
            PiName = F(process, "name");
            PiPid = F(process, "processId");

            LcFilterOptions = P(logcat, "FilterOptions");
            LcIsConnected = P(logcat, "IsConnected");
            LcPackagePid = P(logcat, "PackagePid");
            LcClearSelected = M(logcat, "ClearSelectedEntries");
            EnSelected = P(entry, "Selected");
            EnDateTime = F(entry, "dateTime");
            EnPid = F(entry, "processId");
            EnTid = F(entry, "threadId");
            EnTag = F(entry, "tag");
            EnMessage = F(entry, "message");

            ToolsAdb = P(tools, "ADB");
            AdbGetPath = M(adb, "GetADBPath");
            SettingsColumnData = P(settings, "ColumnData");
            CdItemSize = F(columnData, "itemSize");
            CdEnabled = F(columnData, "enabled");
            StEntryHeight = F(styles, "kLogEntryFixedHeight");

            RepaintImmediately = typeof(UnityEditor.EditorWindow).GetMethod("RepaintImmediately", All, null, Type.EmptyTypes, null);

            if (AutoScrollType != null && !Enum.GetNames(AutoScrollType).Contains("Disabled"))
                s_Missing.Add("AutoScroll.Disabled");
            if (PriorityType != null && !Enum.GetNames(PriorityType).Contains("Verbose"))
                s_Missing.Add("Priority.Verbose");
        }

        static string Short(Type t) => t == null ? "?" : t.Name;

        static Type T(string name)
        {
            var t = s_Assembly.GetType(Ns + name, false);
            if (t == null)
                s_Missing.Add("type " + name);
            return t;
        }

        static FieldInfo F(Type t, string name)
        {
            var f = t?.GetField(name, All);
            if (f == null && t != null)
                s_Missing.Add($"field {Short(t)}.{name}");
            return f;
        }

        static PropertyInfo P(Type t, string name)
        {
            if (t == null)
                return null;
            PropertyInfo p;
            try
            {
                p = t.GetProperty(name, All);
            }
            catch (AmbiguousMatchException)
            {
                p = t.GetProperties(All).FirstOrDefault(x => x.Name == name && x.DeclaringType == t);
            }
            if (p == null)
                s_Missing.Add($"property {Short(t)}.{name}");
            return p;
        }

        static MethodInfo M(Type t, string name, params Type[] args)
        {
            if (t == null)
                return null;
            var m = t.GetMethod(name, All, null, args ?? Type.EmptyTypes, null);
            if (m == null)
                s_Missing.Add($"method {Short(t)}.{name}({string.Join(", ", (args ?? Type.EmptyTypes).Select(a => a.Name))})");
            return m;
        }

        static MethodInfo Miss(Type t, string name)
        {
            if (t != null)
                s_Missing.Add($"method {Short(t)}.{name}");
            return null;
        }
    }
}
