"""Patterns, parsing, flags and versions against a saved raw logcat file."""

from metica_qa import patterns as P
from metica_qa.checks import check_file, merge_flags, read_versions, scan_flags
from metica_qa.logcat import find, parse_line, read_file


def test_parse_threadtime_line():
    ln = parse_line("11-28 14:30:00.300  4321  4350 W Monetization: [SDK] Session Count : 2", 7)
    assert (ln.lineno, ln.date, ln.time, ln.pid, ln.tid, ln.level, ln.tag) == \
        (7, "11-28", "14:30:00.300", "4321", "4350", "W", "Monetization")
    assert ln.msg == "[SDK] Session Count : 2"
    padded = parse_line("11-28 14:30:00.101  4321  4321 I Unity   : Initializing GDMonetization v6.2.1", 1)
    assert padded.tag == "Unity" and padded.msg == "Initializing GDMonetization v6.2.1"
    assert parse_line("--------- beginning of main", 1) is None


def test_every_spec_line_matches():
    cases = [
        (P.SESSION_COUNT_1, "Monetization", "[SDK] Session Count : 1"),
        (P.MAIN_APPLOVIN_UNASSIGNED, "Monetization", "[SDK] Using AppLovin as main AdNetwork (Unassigned)"),
        (P.MAIN_METICA, "Monetization", "[SDK] Using Metica as main AdNetwork (Metica)"),
        (P.ADMOB["init"], "Monetization", "[Admob] Successfully initialized"),
        (P.ADMOB["banner_loaded"], "Monetization", "[Admob] Banner ad loaded"),
        (P.ADMOB["appopen_showed"], "Monetization", "[Admob] Appopen Showed"),
        (P.APPLOVIN["banner_showing"], "Monetization", "[Applovin] BANNER IS SHOWING"),
        (P.APPLOVIN["max_banner"], "AppLovinSdk", '[MaxUnityAdManager] Showing BANNER with ad unit id "abc123"'),
        (P.APPLOVIN["max_mrec"], "AppLovinSdk", '[MaxUnityAdManager] Showing MREC with ad unit id "m1"'),
        (P.REMOTE_SAVED_METICA, "Monetization", "[SDK] Remote Switch saved: Metica as pref"),
        (P.METICA_IMPRESSION_INTERSTITIAL, "Unity", "[MeticaAnalytics] LogImpressionEvent: 0.0068, Interstitial, x"),
    ]
    for pat, tag, msg in cases:
        assert pat.match(tag, msg), (pat.key, msg)
        assert not pat.match("SomeOtherTag", msg) or pat.tag is None, pat.key
    assert not P.SESSION_COUNT_1.match("Monetization", "[SDK] Session Count : 12")
    # builds without the pref in brackets (seen on a real device)
    assert P.MAIN_METICA.match("Monetization", "[SDK] Using Metica as main AdNetwork")
    assert P.MAIN_APPLOVIN_UNASSIGNED.match("Monetization", "[SDK] Using AppLovin as main AdNetwork")
    m = P.MAIN_ANY.match("Monetization", "[SDK] Using Metica as main AdNetwork")
    assert m.group(1) == "Metica" and m.group(2) is None
    assert not P.MAIN_METICA.match("Monetization", "[SDK] Using Metica as main AdNetwork (Unassigned)")
    assert not P.MAIN_APPLOVIN_UNASSIGNED.match("Monetization", "[SDK] Using Metica as main AdNetwork (Unassigned)")


def test_revenue_line_groups():
    m = P.METICA_REVENUE.match("Monetization", "[Metica] Interstitial revenue paid - AdUnit: 8c56fd34adb0ca86, "
                                               "Revenue: 0.006855222, Network: Google AdMob, Placement: level_end")
    assert m.groups() == ("Interstitial", "8c56fd34adb0ca86", "0.006855222", "Google AdMob", "level_end")
    m = P.METICA_REVENUE.match("Monetization", "[Metica] MRec revenue paid - AdUnit: aa, Revenue: 1.2E-5, "
                                               "Network: APPLOVIN_EXCHANGE")
    assert m.groups() == ("MRec", "aa", "1.2E-5", "APPLOVIN_EXCHANGE", None)
    assert not P.METICA_REVENUE.match("Monetization", "[Metica] Native revenue paid - AdUnit: a, Revenue: 1, "
                                                      "Network: b")


def test_check_file_filters_by_pid(fixtures):
    rep = check_file(fixtures / "session_metica.txt", {"4321"})
    rows = {r["pattern"].key: r for r in rep["rows"]}
    assert rows["main_metica"]["count"] == 1
    assert rows["main_applovin_unassigned"]["count"] == 0      # pid 9999 is another app
    assert rows["metica_revenue"]["count"] == 3                # the MRec line is under tag Unity
    assert rows["metica_impression_interstitial"]["count"] == 1
    assert rows["session_count_1"]["count"] == 0
    assert rep["versions"] == {"gdmonetization": "6.2.1", "metica": "2.45.6"}
    assert rep["flags"][0]["kind"] == "missing_adapters" and rep["flags"][0]["count"] == 2
    assert all(f["tag"] != "Other" for f in rep["flags"])


def test_check_file_without_pid_sees_other_apps(fixtures):
    rep = check_file(fixtures / "session_metica.txt")
    rows = {r["pattern"].key: r for r in rep["rows"]}
    assert rows["main_applovin_unassigned"]["count"] == 1


def test_wrong_tag_hint(tmp_path):
    f = tmp_path / "log.txt"
    f.write_text("11-28 10:00:00.000  100  100 W Unity   : [SDK] Session Count : 1\n")
    rows = {r["pattern"].key: r for r in check_file(f)["rows"]}
    assert rows["session_count_1"]["count"] == 0
    assert rows["session_count_1"]["other_tag"].tag == "Unity"


def test_flags_merge_and_versions(fixtures):
    lines = [ln for ln in read_file(fixtures / "session_metica.txt") if ln.pid == "4321"]
    a = scan_flags(lines, "a.txt")
    merged = merge_flags([a, a])
    assert merged[0]["count"] == 4
    assert read_versions(lines)["metica"] == "2.45.6"
    assert len(find(lines, P.GDSDK_VERSION)) == 1
