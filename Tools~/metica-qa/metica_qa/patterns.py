"""Every log line the QA looks for, in one place.

Each pattern names the logcat tag it must come from (None = any tag) and is
matched against the message part of a raw `adb logcat -v threadtime` line.
`FILTERS` are the search keywords typed into Unity's Logcat window for each
screenshot (build step 2).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

MONETIZATION = "Monetization"
APPLOVIN_SDK = "AppLovinSdk"
UNITY = "Unity"


@dataclass(frozen=True)
class Pattern:
    key: str
    text: str                 # how the summary names the expected line
    regex: re.Pattern
    tag: Optional[str] = MONETIZATION

    def match(self, tag: str, msg: str) -> Optional[re.Match]:
        if self.tag is not None and tag != self.tag:
            return None
        return self.regex.search(msg)

    def match_any_tag(self, msg: str) -> Optional[re.Match]:
        return self.regex.search(msg)


def _p(key: str, text: str, rx: str, tag: Optional[str] = MONETIZATION, flags: int = 0) -> Pattern:
    return Pattern(key, text, re.compile(rx, flags), tag)


# 1. Fresh start
SESSION_COUNT_1 = _p("session_count_1", "[SDK] Session Count : 1", r"\[SDK\] Session Count\s*:\s*1\s*$")
# GD SDK builds patched by Metica Integration Tools add the saved pref in brackets; older ones end at "AdNetwork"
# (seen on com.ig.gun.flip.battle: "[SDK] Using Metica as main AdNetwork").
MAIN_ANY = _p("main_any", "[SDK] Using <network> as main AdNetwork[ (<pref>)]",
              r"\[SDK\] Using (\S+) as main AdNetwork(?: \(([^)]*)\))?\s*$")
MAIN_APPLOVIN_UNASSIGNED = _p("main_applovin_unassigned", "[SDK] Using AppLovin as main AdNetwork[ (Unassigned)]",
                              r"\[SDK\] Using AppLovin as main AdNetwork(?: \(Unassigned\))?\s*$")
MAIN_METICA = _p("main_metica", "[SDK] Using Metica as main AdNetwork[ (Metica)]",
                 r"\[SDK\] Using Metica as main AdNetwork(?: \(Metica\))?\s*$")

# First launch after pm clear: the GD SDK starts only after its privacy policy panel is accepted
PRIVACY_ACCEPTED = _p("privacy_accepted", "[SDK] On Privacy Policy panel accepted.",
                      r"\[SDK\] On Privacy Policy panel accepted")

# 2. AdMob
ADMOB = {
    "init": _p("admob_init", "[Admob] Successfully initialized", r"\[Admob\] Successfully initialized", flags=re.I),
    "banner_loaded": _p("admob_banner_loaded", "[Admob] Banner ad loaded", r"\[Admob\] Banner ad loaded", flags=re.I),
    "appopen_showed": _p("admob_appopen_showed", "[Admob] Appopen Showed", r"\[Admob\] Appopen Showed", flags=re.I),
}

# 3. AppLovin
APPLOVIN = {
    "banner_showing": _p("applovin_banner_showing", "[Applovin] BANNER IS SHOWING",
                         r"\[Applovin\] BANNER IS SHOWING", flags=re.I),
    "max_banner": _p("max_showing_banner", '[MaxUnityAdManager] Showing BANNER with ad unit id "…" (AppLovinSdk)',
                     r'\[MaxUnityAdManager\] Showing BANNER with ad unit id "([^"]*)"', tag=APPLOVIN_SDK),
    "max_mrec": _p("max_showing_mrec", '[MaxUnityAdManager] Showing MREC with ad unit id "…" (AppLovinSdk)',
                   r'\[MaxUnityAdManager\] Showing MREC with ad unit id "([^"]*)"', tag=APPLOVIN_SDK),
}

# AppLovin MAX's own revenue line per ad (Unity plugin), as gd-analytics-autopilot's ad map reads it.
# groups: 1 format (Interstitial, Rewarded, RewardedInterstitial, Banner, MRec, AppOpen), 2 params (placement: …)
APPLOVIN_REVENUE = _p("applovin_revenue", "[AppLovin MAX] Invoking event: On<Format>AdRevenuePaidEvent",
                      r"\[AppLovin MAX\] Invoking event: On(Interstitial|Rewarded|RewardedInterstitial|Banner|MRec|AppOpen)"
                      r"(?:Ad)?RevenuePaidEvent(?:\.\s*Params:\s*(.*))?", tag=None)

# 4. Remote switch
REMOTE_SAVED_METICA = _p("remote_saved_metica", "[SDK] Remote Switch saved: Metica as pref",
                         r"\[SDK\] Remote Switch saved: Metica as pref")
# GD SDKs without that line (5.4.0) log the fetched value instead
REMOTE_USE_METICA = _p("remote_use_metica", "[Firebase] 1st RemoteValue of key 'UseMetica' is 'True' with source 'RemoteValue'",
                       r"\[Firebase\] 1st RemoteValue of key 'UseMetica' is 'True' with source 'RemoteValue'")


def custom(key: str, spec: dict) -> Pattern:
    """A game's own log line from its YAML: {text, regex, tag}."""
    return _p(key, spec.get("text") or spec["regex"], spec["regex"], spec.get("tag"))

# 5. Metica ads
# groups: 1 format, 2 ad unit, 3 revenue, 4 network, 5 placement (optional)
METICA_REVENUE = _p("metica_revenue",
                    "[Metica] <Format> revenue paid - AdUnit: X, Revenue: Y, Network: Z[, Placement: P]",
                    r"\[Metica\] (Banner|Interstitial|Rewarded|MRec) revenue paid - AdUnit: (.*?), "
                    r"Revenue: ([-+0-9.eE]+), Network: (.*?)(?:, Placement: (.*?))?\s*$")
METICA_IMPRESSION_INTERSTITIAL = _p("metica_impression_interstitial",
                                    "[MeticaAnalytics] LogImpressionEvent: <value>, Interstitial, … (Unity)",
                                    r"\[MeticaAnalytics\] LogImpressionEvent: ([^,]*), Interstitial\b", tag=UNITY)

# canonical format → the word the revenue line uses
REVENUE_NAME = {"banner": "Banner", "interstitial": "Interstitial", "rewarded": "Rewarded", "mrec": "MRec"}

# Extra checks
GDSDK_VERSION = _p("gdsdk_version", "Initializing GDMonetization v<x>", r"Initializing GDMonetization v(\S+)", tag=None)
METICA_VERSION = _p("metica_version", "Initializing Metica SDK v<x>", r"Initializing Metica SDK v(\S+)", tag=None)
MISSING_ADAPTERS = _p("missing_adapters", "[Integration] MISSING ADAPTERS", r"\[Integration\] MISSING ADAPTERS",
                      tag=None)

# GDSDK QA hook (docs/gdsdk-qa-hook.md, build step 5)
QA_HOOK_READY = _p("qa_hook_ready", "[QA] Hook ready", r"\[QA\] Hook ready", tag=None)

# Logcat window search keyword per screenshot
FILTERS = {
    "sdk": "[SDK]",
    "switch": "Remote Switch",
    "use_metica": "UseMetica",
    "admob": "[admob]",
    "applovin": "showing",
    "remote": "as main",
    "revenue": "revenue",
    "interstitial": "interstitial",
}

ALL = [SESSION_COUNT_1, MAIN_APPLOVIN_UNASSIGNED, MAIN_METICA, *ADMOB.values(), *APPLOVIN.values(),
       REMOTE_SAVED_METICA, METICA_REVENUE, METICA_IMPRESSION_INTERSTITIAL, GDSDK_VERSION, METICA_VERSION,
       MISSING_ADAPTERS]
