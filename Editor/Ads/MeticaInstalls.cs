using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using UnityEditor;
using UnityEditor.PackageManager;

namespace GameDistrict.MeticaIntegrationTools
{
    /// <summary>One Metica SDK install the Metica SDK step has to remove before adding the target.</summary>
    internal sealed class MeticaInstall
    {
        public enum Source
        {
            /// <summary>A dependency in Packages/manifest.json (git or registry).</summary>
            PackageManager,

            /// <summary>A folder: the SDK under Assets, or an embedded package under Packages.</summary>
            Folder,

            /// <summary>A single file — v1's configuration asset.</summary>
            File
        }

        public Source Kind;

        /// <summary>Package name for <see cref="Source.PackageManager"/>; project path otherwise.</summary>
        public string Target;

        /// <summary>Version if known, else null.</summary>
        public string Version;

        public string Label =>
            Kind == Source.PackageManager
                ? $"Package Manager: {Target}{(Version == null ? "" : " " + Version)}"
                : $"{Target}{(Kind == Source.Folder ? "/" : "")}{(Version == null ? "" : $"  (Metica {Version})")}";
    }

    /// <summary>
    /// Every Metica SDK in a project other than the target version at Assets/MeticaSdk — in
    /// Assets, in the Package Manager, embedded under Packages — and their removal.
    ///
    /// <para>Only the SDK itself counts: the packages <see cref="SdkPackageNames"/> name (v1
    /// shipped as com.metica.unity, v2 as com.metica.sdk.unity) and v1's configuration asset.
    /// Packages that merely contain "metica" — com.metica.analytics.abstractions (Metica
    /// analytics) and this tool, com.gamedistrict.metica-integration-tools — are not
    /// Metica SDK installs and are never touched.</para>
    /// </summary>
    internal static class MeticaInstalls
    {
        public static readonly string[] SdkPackageNames = { "com.metica.unity", "com.metica.sdk.unity" };

        /// <summary>Created by Metica v1 under Assets; its type goes away with the v1 package.</summary>
        public const string V1ConfigAsset = "Assets/Metica/Data/MeticaSdkConfiguration.asset";

        private const string Manifest = "Packages/manifest.json";

        private static readonly Regex PackageName = new Regex("\"name\"\\s*:\\s*\"([^\"]+)\"");
        private static readonly Regex PackageVersion = new Regex("\"version\"\\s*:\\s*\"([^\"]+)\"");

        /// <param name="targetVersion">
        /// The pinned version: Assets/MeticaSdk at exactly this version is the install the step
        /// wants, so it is not listed. Null (unreadable target) never lists Assets/MeticaSdk.
        /// </param>
        public static List<MeticaInstall> Find(string targetVersion)
        {
            var found = new List<MeticaInstall>();

            // Package Manager dependencies.
            var manifest = Read(Manifest);
            if (manifest != null)
                found.AddRange(FromManifest(manifest)
                    .Select(dependency => new MeticaInstall
                    {
                        Kind = MeticaInstall.Source.PackageManager,
                        Target = dependency.name,
                        Version = dependency.version
                    }));

            // Embedded packages: a folder under Packages/ holding the SDK's package.json.
            var packages = MeticaPaths.ToAbsolute("Packages");
            if (Directory.Exists(packages))
            {
                foreach (var folder in Directory.GetDirectories(packages))
                {
                    var (name, version) = ReadPackageJson(Path.Combine(folder, "package.json"));
                    if (SdkPackageNames.Contains(name))
                        found.Add(new MeticaInstall
                        {
                            Kind = MeticaInstall.Source.Folder,
                            Target = "Packages/" + Path.GetFileName(folder),
                            Version = version
                        });
                }
            }

            // The SDK imported under Assets, wherever it landed.
            foreach (var path in AssetDatabase.FindAssets("package", new[] { "Assets" })
                         .Select(AssetDatabase.GUIDToAssetPath)
                         .Where(path => path.EndsWith("/package.json", StringComparison.Ordinal))
                         .Distinct())
            {
                var (name, version) = ReadPackageJson(MeticaPaths.ToAbsolute(path));
                if (!SdkPackageNames.Contains(name)) continue;

                var folder = path.Substring(0, path.Length - "/package.json".Length);
                // The target install itself — or, when the target can't be read, left alone
                // rather than deleted on a guess.
                if (folder == MeticaPaths.MeticaSdkRoot && (targetVersion == null || version == targetVersion)) continue;

                found.Add(new MeticaInstall { Kind = MeticaInstall.Source.Folder, Target = folder, Version = version });
            }

            if (MeticaPaths.FileExists(V1ConfigAsset))
                found.Add(new MeticaInstall { Kind = MeticaInstall.Source.File, Target = V1ConfigAsset, Version = "v1" });

            return found;
        }

        /// <summary>The SDK packages a manifest.json depends on, with the version a git URL pins.</summary>
        internal static List<(string name, string version)> FromManifest(string manifestJson)
        {
            var result = new List<(string, string)>();
            foreach (var name in SdkPackageNames)
            {
                var match = Regex.Match(manifestJson, "\"" + Regex.Escape(name) + "\"\\s*:\\s*\"([^\"]*)\"");
                if (!match.Success) continue;

                var source = match.Groups[1].Value;
                var hash = source.LastIndexOf('#');
                var version = hash >= 0 ? source.Substring(hash + 1).TrimStart('v') : source;
                result.Add((name, version.Length == 0 ? null : version));
            }
            return result;
        }

        /// <summary>
        /// Asks once, listing everything, then removes it all: folders and files through the
        /// AssetDatabase (Assets) or from disk (embedded packages), Package Manager entries
        /// through the Package Manager, one after another. <paramref name="done"/> runs at the
        /// end — only if the developer agreed.
        /// </summary>
        public static void Remove(List<MeticaInstall> installs, string title, Action done)
        {
            if (installs.Count == 0) return;

            // Files a game put inside an old SDK folder (analytics abstractions, say) are asked
            // about first: moved out to keep them, or deleted with the SDK.
            var extras = installs
                .Where(i => i.Kind == MeticaInstall.Source.Folder && i.Target.StartsWith("Assets/", StringComparison.Ordinal))
                .SelectMany(i => Extras(i.Target))
                .ToList();
            if (extras.Count > 0 && !HandleExtras(extras, title)) return;

            var lines = new List<string>();
            foreach (var install in installs)
            {
                lines.Add(install.Kind == MeticaInstall.Source.Folder ? install.Label + "  (the whole folder)" : install.Label);
                if (install.Kind == MeticaInstall.Source.Folder && install.Target.StartsWith("Assets/", StringComparison.Ordinal))
                    lines.AddRange(DeleteConfirm.Contents(install.Target).Select(path => "    " + path));
            }

            if (!DeleteConfirm.Ask(title, lines)) return;

            foreach (var install in installs.Where(i => i.Kind != MeticaInstall.Source.PackageManager))
            {
                if (install.Target.StartsWith("Assets/", StringComparison.Ordinal))
                {
                    AssetDatabase.DeleteAsset(install.Target);
                    if (install.Kind == MeticaInstall.Source.File) DeleteEmptyParents(install.Target);
                }
                else
                {
                    FileUtil.DeleteFileOrDirectory(MeticaPaths.ToAbsolute(install.Target));
                }

                MeticaIntegrationLog.Record(title, $"Removed {install.Label}");
            }

            AssetDatabase.Refresh();

            var queue = new Queue<MeticaInstall>(installs.Where(i => i.Kind == MeticaInstall.Source.PackageManager));
            RemoveNext(queue, title, () =>
            {
                if (installs.Any(i => i.Target.StartsWith("Packages/", StringComparison.Ordinal))) Client.Resolve();
                done?.Invoke();
            });
        }

        // ── Files that aren't the SDK's ────────────────────────────────────────

        /// <summary>What a Metica SDK release has at the top of its folder.</summary>
        private static readonly string[] SdkLayout =
        {
            "Editor", "Plugins", "Runtime", "Tests", "Samples", "Samples~", "Documentation~",
            "package.json", "README.md", "CHANGELOG.md", "LICENSE.md", "LICENSE", "Third Party Notices.md"
        };

        private const string AbstractionsNamespace = "namespace Metica.Analytics.Abstractions";

        /// <summary>
        /// What a game added inside an SDK folder under Assets, as project paths (folders end in
        /// "/"): anything at the top that a Metica release doesn't have; and, deeper, a folder
        /// holding an assembly that isn't Metica's own (one not named "Metica…", or the analytics
        /// abstractions), or a script in the Metica.Analytics.Abstractions namespace.
        /// </summary>
        internal static List<string> Extras(string projectFolder)
        {
            var root = MeticaPaths.ToAbsolute(projectFolder);
            var found = new List<string>();
            if (root == null || !Directory.Exists(root)) return found;

            string ToProject(string absolute) =>
                projectFolder + absolute.Substring(root.Length).Replace('\\', '/');

            foreach (var entry in Directory.GetFileSystemEntries(root).Where(e => !e.EndsWith(".meta")))
            {
                var name = Path.GetFileName(entry);
                if (SdkLayout.Contains(name, StringComparer.OrdinalIgnoreCase)) continue;
                found.Add(ToProject(entry) + (Directory.Exists(entry) ? "/" : ""));
            }

            foreach (var top in SdkLayout.Select(name => Path.Combine(root, name)).Where(Directory.Exists))
            {
                foreach (var asmdef in Directory.GetFiles(top, "*.asmdef", SearchOption.AllDirectories))
                {
                    var (name, _) = ReadPackageJson(asmdef);
                    var sdkOwn = name != null && name.StartsWith("Metica", StringComparison.Ordinal)
                                 && name.IndexOf("Abstraction", StringComparison.OrdinalIgnoreCase) < 0;
                    if (sdkOwn) continue;

                    // Its folder goes with it — unless that is one of the release's own top folders.
                    var folder = Path.GetDirectoryName(asmdef);
                    found.Add(string.Equals(folder, top, StringComparison.OrdinalIgnoreCase)
                        ? ToProject(asmdef)
                        : ToProject(folder) + "/");
                }

                foreach (var script in Directory.GetFiles(top, "*.cs", SearchOption.AllDirectories))
                {
                    string text;
                    try { text = System.IO.File.ReadAllText(script); }
                    catch { continue; }
                    if (text.Contains(AbstractionsNamespace)) found.Add(ToProject(script));
                }
            }

            // A path inside another one found goes with it.
            return found.Distinct()
                .Where(path => !found.Any(other => other != path && other.EndsWith("/") && path.StartsWith(other, StringComparison.Ordinal)))
                .OrderBy(path => path, StringComparer.Ordinal)
                .ToList();
        }

        /// <summary>
        /// Asks what to do with <paramref name="extras"/>: move them out of the SDK folder (into
        /// one new folder under Assets, so an assembly among them never lands at the Assets root),
        /// or delete them with the SDK. False on Cancel.
        /// </summary>
        private static bool HandleExtras(List<string> extras, string title)
        {
            var message =
                "The old Metica SDK folder holds files that aren't part of the Metica SDK:\n\n" +
                string.Join("\n", extras.Select(path => "  • " + path)) +
                "\n\nMove them out to keep them (e.g. analytics abstractions the game uses) — they go to one new folder " +
                "under Assets. Or delete them with the old SDK; if the game still needs the analytics abstractions, " +
                "this step then adds the abstractions package.";

            switch (EditorUtility.DisplayDialogComplex(title, message, "Move to Assets", "Cancel", "Delete with old SDK"))
            {
                case 1: return false;
                case 2: return true;
            }

            var destination = AssetDatabase.GenerateUniqueAssetPath("Assets/Moved from MeticaSdk");
            AssetDatabase.CreateFolder("Assets", Path.GetFileName(destination));

            foreach (var extra in extras)
            {
                var source = extra.TrimEnd('/');
                var target = AssetDatabase.GenerateUniqueAssetPath(destination + "/" + Path.GetFileName(source));
                var error = AssetDatabase.MoveAsset(source, target);
                MeticaIntegrationLog.Record(title, string.IsNullOrEmpty(error)
                    ? $"Moved {source} → {target}"
                    : $"Could not move {source}: {error}");
                if (!string.IsNullOrEmpty(error)) return false;
            }

            AssetDatabase.Refresh();
            return true;
        }

        private static void RemoveNext(Queue<MeticaInstall> queue, string title, Action done)
        {
            if (queue.Count == 0)
            {
                done();
                return;
            }

            var install = queue.Dequeue();
            PackageRequests.Track(Client.Remove(install.Target), $"Removing {install.Target}", request =>
            {
                MeticaIntegrationLog.Record(title, request.Status == StatusCode.Success
                    ? $"Removed {install.Label}"
                    : $"Could not remove {install.Target}: {request.Error?.message} — remove it in Window → Package Manager.");
                RemoveNext(queue, title, done);
            });
        }

        /// <summary>v1's config sat in Assets/Metica/Data; drop those folders once they are empty.</summary>
        private static void DeleteEmptyParents(string assetPath)
        {
            var folder = Path.GetDirectoryName(assetPath)?.Replace('\\', '/');
            while (folder != null && folder != "Assets" && folder.StartsWith("Assets/", StringComparison.Ordinal))
            {
                var absolute = MeticaPaths.ToAbsolute(folder);
                if (!Directory.Exists(absolute) || Directory.EnumerateFileSystemEntries(absolute).Any(e => !e.EndsWith(".meta"))) return;

                AssetDatabase.DeleteAsset(folder);
                folder = Path.GetDirectoryName(folder)?.Replace('\\', '/');
            }
        }

        private static (string name, string version) ReadPackageJson(string absolute)
        {
            if (absolute == null || !System.IO.File.Exists(absolute)) return (null, null);
            var json = System.IO.File.ReadAllText(absolute);
            var name = PackageName.Match(json);
            var version = PackageVersion.Match(json);
            return (name.Success ? name.Groups[1].Value : null, version.Success ? version.Groups[1].Value : null);
        }

        private static string Read(string projectPath)
        {
            var absolute = MeticaPaths.ToAbsolute(projectPath);
            return absolute != null && System.IO.File.Exists(absolute) ? System.IO.File.ReadAllText(absolute) : null;
        }
    }
}
