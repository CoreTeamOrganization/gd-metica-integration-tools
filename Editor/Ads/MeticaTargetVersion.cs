using UnityEngine;

namespace GameDistrict.MeticaIntegrationTools
{
    /// <summary>
    /// The versions this tool installs: the Metica SDK, the AppLovin MAX plugin for projects
    /// whose MAX is older than Metica needs, and Metica's AB Assignment library for games that
    /// pick it.
    ///
    /// <para>A project whose Metica SDK does not match — older, newer, or missing — gets
    /// Assets/MeticaSdk removed and reinstalled; a MAX below 8.0.1 is replaced with
    /// <see cref="MaxVersion"/>. Changing this asset's fields moves every project this tool
    /// touches onto new releases, with no code change.</para>
    /// </summary>
    public sealed class MeticaTargetVersion : ScriptableObject
    {
        [SerializeField] private string version = "2.45.6";

        [Tooltip("AppLovin MAX plugin version installed when a project's MAX is below 8.0.1.")]
        [SerializeField] private string maxVersion = "8.0.1";

        [Tooltip("Metica's AB Assignment library (com.abassignment.unity) installed when a game picks it for the Metica-vs-MAX split.")]
        [SerializeField] private string abAssignmentVersion = "2.3.0";

        public string Version => version;

        public string MaxVersion => maxVersion;

        public string ABAssignmentVersion => abAssignmentVersion;
    }
}
