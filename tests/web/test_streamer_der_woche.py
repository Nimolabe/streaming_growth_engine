"""Streamer der Woche: Vorschläge im Profil, Admin-Seite, Startseite und Abzeichen."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from conftest import (
    MAIN_PAGES,
    collect_errors,
    login,
    profile,
    read_db,
    seed_db,
    set_language,
    wait_for_auth,
)

ROOT = Path(__file__).resolve().parents[2]
ANNA, BEN, CARA, DANI, ADMIN = "uidAnna", "uidBen", "uidCara", "uidDani", "uidAdmin"
XSS = "<img src=x onerror=window.__xss=1>"


def week(offset: int = 0) -> str:
    year, number, _ = (datetime.now(ZoneInfo("Europe/Berlin")) + timedelta(weeks=offset)).isocalendar()
    return f"{year}-W{number:02d}"


def kw(offset: int) -> int:
    return int(week(offset)[-2:])


def summary(days, regularity, growth, avg, gambling=False, category="Minecraft"):
    data = {"week": week(-1), "daysStreamed": days, "streams": days, "hours": days * 2.0,
            "avgViewers": avg, "maxViewers": int(avg * 2), "regularity": regularity,
            "gambling": gambling, "topCategory": {"id": "1", "name": category}}
    if growth is not None:
        data["growthPct"] = growth
    return {week(-1): {"summary": data}}


def community(**extra) -> dict:
    profiles = {
        ANNA: profile(ANNA, "anna", name="Anna", bio="Cozy Games", games="Minecraft",
                      channel="https://www.twitch.tv/anna_tv"),
        BEN: profile(BEN, "ben", name="Ben"),
        CARA: profile(CARA, "cara", name="Cara"),
        DANI: profile(DANI, "dani", name="Dani"),
        ADMIN: profile(ADMIN, "chef", name="Chef"),
    }
    data = {
        "profiles": profiles,
        "usernames": {p["usernameLower"]: uid for uid, p in profiles.items()},
        "admins": {ADMIN: True},
        "twitchLinks": {
            ANNA: {"twitchId": "1", "login": "anna_tv", "displayName": "Anna_TV", "linkedAt": 1},
            BEN: {"twitchId": "2", "login": "ben_live", "displayName": "Ben", "linkedAt": 1},
            CARA: {"twitchId": "3", "login": "cara", "displayName": "Cara", "linkedAt": 1},
        },
        "twitchStats": {
            ANNA: summary(4, 14, 20.0, 3.0),
            BEN: summary(2, 6, -10.0, 40.0),
            CARA: summary(5, 20, 50.0, 8.0, gambling=True, category="Slots"),
        },
        # Zustimmung im Profil (sonst erscheint niemand auf der Admin-Seite)
        "sotwOptIn": {uid: {"optIn": True, "updatedAt": 1} for uid in (ANNA, BEN, CARA, DANI)},
        "nominations": {week(-1): {
            BEN: {"profilUid": ANNA, "grund": f"Hilft allen {XSS}", "createdAt": 1},
            CARA: {"profilUid": ANNA, "grund": "Immer pünktlich", "createdAt": 2},
            ANNA: {"profilUid": DANI, "grund": "Lustig", "createdAt": 3},
        }},
    }
    data.update(extra)
    return data


def open_page(context, base_url, path, data, uid=None, language="de"):
    set_language(context, language)
    seed_db(context, data)
    page = context.new_page()
    errors = collect_errors(page)
    page.goto(f"{base_url}/{path}", wait_until="load")
    wait_for_auth(page)
    if uid:
        login(page, uid)
    return page, errors


# ---------- Punktzahl ----------

def test_score_core(context, base_url):
    page = context.new_page()
    page.goto(f"{base_url}/index.html", wait_until="load")
    result = page.evaluate("""async () => {
      const core = await import('/js/sotw-core.js');
      const { SOTW_CONFIG } = await import('/js/sotw-config.js');
      const w = SOTW_CONFIG.weights;
      const sum = w.regularity + w.growth + w.nominations + w.viewers;
      const full = core.score(core.parts({ regularity: 28, growthPct: 500, avgViewers: 10 }, 3, 3, 10));
      const none = core.score(core.parts({ regularity: 0, growthPct: -90 }, 0, 0, 0));
      const small = core.parts({ regularity: 0, avgViewers: 5 }, 0, 0, 50).viewers;
      return { w, sum, full, none, small, pct: core.weightPercents() };
    }""")
    assert result["w"] == {"regularity": 0.35, "growth": 0.3, "nominations": 0.2, "viewers": 0.15}
    assert abs(result["sum"] - 1) < 1e-9
    assert result["full"] == 100 and result["none"] == 0
    assert 0.4 < result["small"] < 0.5  # logarithmisch: 5 von 50 Zuschauern ≈ 0,46 statt 0,1
    assert result["pct"] == {"regularity": 35, "growth": 30, "nominations": 20, "viewers": 15}


# ---------- Admin-Seite ----------

def admin_page(context, base_url, data=None, uid=ADMIN, language="de"):
    page, errors = open_page(context, base_url, "admin.html", data or community(), uid, language)
    return page, errors


def test_admin_page_is_hidden_from_navigation_and_search():
    html = (ROOT / "admin.html").read_text(encoding="utf-8")
    assert '<meta name="robots" content="noindex, nofollow">' in html
    for path in MAIN_PAGES:
        assert "admin.html" not in (ROOT / path.split("?")[0]).read_text(encoding="utf-8"), path


def test_admin_page_logged_out_and_non_admin(context, base_url):
    page, errors = admin_page(context, base_url, uid=None)
    page.wait_for_function("() => document.querySelector('#admin-root').textContent.includes('nur für Admins')")
    assert "Bitte melde dich an" in page.locator("#admin-root").text_content()
    login(page, BEN)
    page.wait_for_function("() => !document.querySelector('#admin-root').textContent.includes('melde dich an')")
    text = page.locator("#admin-root").text_content()
    assert "nur für Admins" in text and "anna" not in text
    assert errors == []


def test_admin_shortlist_sorted_without_gambling(context, base_url):
    page, errors = admin_page(context, base_url)
    page.wait_for_selector(".admin-card")
    cards = page.locator(".admin-card")
    assert cards.count() == 2
    assert [cards.nth(i).get_attribute("data-uid") for i in range(2)] == [ANNA, BEN]
    text = page.locator("#admin-root").text_content()
    assert page.locator(f'.admin-card[data-uid="{CARA}"]').count() == 0
    assert "twitch.tv/cara" not in text and "Slots" not in text
    facts = page.locator(".admin-facts").text_content()
    assert "Glücksspiel ausgeschlossen1" in facts and "Kandidaten2" in facts
    first = cards.nth(0).text_content()
    for part in ["#1", "twitch.tv/anna_tv", "Vorschläge2", "14 Tage in 4 Wochen", "+20,0 %",
                 "Immer pünktlich", "Profil vollständig", "Kanal-Link im Profil passt"]:
        assert part in first, part
    assert XSS in first and page.evaluate("window.__xss") is None
    assert "Profil unvollständig" in cards.nth(1).text_content()
    assert "Bitte prüfen" in cards.nth(1).text_content()
    # Dani wurde vorgeschlagen, ist aber nicht verknüpft
    assert "@dani" in page.locator(".admin-unlinked").text_content()
    assert errors == []


def test_admin_selects_and_removes_streamer(context, base_url):
    page, errors = admin_page(context, base_url)
    page.wait_for_selector(".admin-card")
    page.locator(".admin-card").nth(0).get_by_role("button").click()
    page.click(".admin-form button[type=submit]")
    assert "Begründung" in page.locator(".admin-form .is-error").text_content()
    page.fill("#admin-grund", "Vier Streams, immer freundlich")
    assert page.input_value("#admin-kategorie") == "Minecraft"
    page.click(".admin-form button[type=submit]")
    page.wait_for_selector("[data-admin=chosen] h2")
    entry = read_db(page)["streamerOfWeek"][week(-1)]
    assert set(entry) == {"profilUid", "twitchLogin", "grund", "kategorie", "chosenAt"}
    assert (entry["profilUid"], entry["twitchLogin"]) == (ANNA, "anna_tv")
    assert entry["grund"] == "Vier Streams, immer freundlich" and entry["kategorie"] == "Minecraft"
    assert isinstance(entry["chosenAt"], int)
    assert "Anna (@anna)" in page.locator("[data-admin=chosen]").text_content()
    page.get_by_role("button", name="Auswahl entfernen").click()
    page.wait_for_function("() => document.querySelector('[data-admin=chosen]').textContent.includes('Noch keine Auswahl')")
    assert "streamerOfWeek" not in read_db(page)
    assert errors == []


def test_admin_week_switch(context, base_url):
    page, _ = admin_page(context, base_url)
    page.wait_for_selector(".admin-card")
    page.select_option("#admin-week", week(-2))
    page.wait_for_function("() => document.querySelector('.admin-facts') && document.querySelectorAll('.admin-card').length === 0")
    assert "Noch keine Kandidaten" in page.locator("#admin-root").text_content()


def test_admin_rules_missing(context, base_url):
    context.add_init_script("window.__denyPaths = ['admins'];")
    page, errors = admin_page(context, base_url)
    page.wait_for_selector(".admin-message.is-error")
    assert "Regeln veröffentlichen" in page.locator("#admin-root").text_content()
    assert errors == []


def test_admin_english(context, base_url):
    page, errors = admin_page(context, base_url, language="en")
    page.wait_for_selector(".admin-card")
    text = page.locator("#admin-root").text_content()
    for word in ["Admin: Streamer of the Week", "Candidates", "Days streamed", "Nominations", "points",
                 "14 days in 4 weeks", "Select as Streamer of the Week"]:
        assert word in text, word
    for german in ["Tage mit", "Vorschläge", "Punkte", "Kandidaten", "Auswählen"]:
        assert german not in text, german
    assert errors == []


def test_admin_phone(make_context, base_url):
    context = make_context(viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
    page, errors = admin_page(context, base_url)
    page.wait_for_selector(".admin-card")
    page.locator(".admin-card").nth(0).get_by_role("button").click()
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    assert errors == []


# ---------- Vorschläge im Profil ----------

def test_nominate_other_streamer(context, base_url):
    page, errors = open_page(context, base_url, "profil.html?u=dani", community(nominations={}), BEN)
    page.wait_for_selector("[data-sotw=open]")
    page.click("[data-sotw=open]")
    page.click("[data-sotw=send]")
    assert "warum" in page.locator(".sotw-form .is-error").text_content()
    page.fill("#sotw-grund", "x" * 250)
    assert len(page.input_value("#sotw-grund")) == 200
    page.fill("#sotw-grund", f"Super Stimmung {XSS}")
    page.click("[data-sotw=send]")
    page.wait_for_selector("#sotw-nominate .is-success")
    entry = read_db(page)["nominations"][week(0)][BEN]
    assert set(entry) == {"profilUid", "grund", "createdAt"}
    assert entry["profilUid"] == DANI and entry["grund"] == f"Super Stimmung {XSS}"
    text = page.locator("#sotw-nominate").text_content()
    assert "Du hast diese Woche diesen Streamer vorgeschlagen" in text and XSS in text
    assert page.evaluate("window.__xss") is None
    page.click("[data-sotw=withdraw]")
    page.wait_for_function("() => document.querySelector('#sotw-nominate').textContent.includes('zurückgezogen')")
    assert "nominations" not in read_db(page)
    assert errors == []


def test_only_one_nomination_per_week(context, base_url):
    data = community(nominations={week(0): {BEN: {"profilUid": ANNA, "grund": "Toll", "createdAt": 1}}})
    page, errors = open_page(context, base_url, "profil.html?u=dani", data, BEN)
    page.wait_for_function("() => document.querySelector('#sotw-nominate')?.textContent.includes('schon')")
    assert "@anna" in page.locator("#sotw-nominate").text_content()
    page.click("[data-sotw=open]")
    page.fill("#sotw-grund", "Doch lieber Dani")
    page.click("[data-sotw=send]")
    page.wait_for_selector("#sotw-nominate .is-success")
    assert read_db(page)["nominations"][week(0)] == {
        BEN: {"profilUid": DANI, "grund": "Doch lieber Dani", "createdAt": pytest.approx(0, abs=10**14)}}
    assert errors == []


def test_no_self_nomination_and_logged_out_hint(context, base_url):
    page, errors = open_page(context, base_url, "profil.html", community(), BEN)
    page.wait_for_selector(".profile h1")
    assert page.locator("#sotw-nominate").count() == 0
    page.evaluate("window.__setUser(null)")
    page.goto(f"{base_url}/profil.html?u=dani", wait_until="load")
    page.wait_for_selector("#sotw-nominate")
    assert "Melde dich an" in page.locator("#sotw-nominate").text_content()
    assert errors == []


def test_nominations_without_rules(context, base_url):
    context.add_init_script("window.__denyPaths = ['nominations'];")
    page, errors = open_page(context, base_url, "profil.html?u=dani", community(), BEN)
    page.wait_for_function("() => document.querySelector('#sotw-nominate')?.textContent.includes('eingerichtet')")
    assert errors == []


# ---------- Abzeichen ----------

def winner(offset=-1, uid=ANNA, **extra):
    return {"streamerOfWeek": {week(offset): {"profilUid": uid, "twitchLogin": "anna_tv",
                                              "grund": f"Starke Woche {XSS}", "kategorie": "Minecraft",
                                              "chosenAt": 1, **extra}}}


def test_badge_on_winner_profile(context, base_url):
    page, errors = open_page(context, base_url, "profil.html?u=anna", community(**winner()), BEN)
    page.wait_for_selector(".sotw-badge")
    assert page.locator(".sotw-badge").text_content() == f"🏆 Streamer der Woche (KW {kw(-1)})"
    page.select_option("[data-sge-language]", "en")
    page.wait_for_function("() => document.querySelector('.sotw-badge').textContent.includes('Streamer of the Week')")
    page.goto(f"{base_url}/profil.html?u=dani", wait_until="load")
    page.wait_for_selector(".profile h1")
    page.wait_for_timeout(300)
    assert page.locator(".sotw-badge").count() == 0
    assert errors == []


# ---------- Startseite ----------

SECTION = "#streamer-der-woche"


def test_home_hidden_without_selection(context, base_url):
    page, errors = open_page(context, base_url, "index.html", community())
    page.wait_for_timeout(500)
    assert page.locator(SECTION).is_hidden()
    assert errors == []


def test_home_hidden_without_rules(context, base_url):
    context.add_init_script("window.__deny = true;")
    page, errors = open_page(context, base_url, "index.html", community(**winner()))
    page.wait_for_timeout(500)
    assert page.locator(SECTION).is_hidden()
    assert errors == []


def test_home_hidden_when_selection_is_old(context, base_url):
    page, _ = open_page(context, base_url, "index.html", community(**winner(offset=-4)))
    page.wait_for_timeout(500)
    assert page.locator(SECTION).is_hidden()


def test_home_shows_streamer_of_the_week(context, base_url):
    page, errors = open_page(context, base_url, "index.html", community(**winner()))
    page.wait_for_selector(f"{SECTION}:not([hidden]) .sotw-card")
    text = page.locator(SECTION).text_content()
    for part in [f"KW {kw(-1)}", "Anna", "@anna", "Minecraft", f"Starke Woche {XSS}",
                 "Regelmäßigkeit (35 %)", "Wachstum der Ø Zuschauer in Prozent (30 %)",
                 "Vorschlägen aus der Community (20 %)", "Ø Zuschauern (15 %",
                 "Glücksspiel-Kanäle sind ausgeschlossen"]:
        assert part in text, part
    assert page.get_attribute("[data-sotw=twitch]", "href") == "https://www.twitch.tv/anna_tv"
    assert page.get_attribute("[data-sotw=profile]", "href") == "profil.html?u=anna"
    assert page.evaluate("window.__xss") is None
    assert errors == []


def test_home_english(context, base_url):
    page, errors = open_page(context, base_url, "index.html", community(**winner()), language="en")
    page.wait_for_selector(f"{SECTION}:not([hidden]) .sotw-card")
    text = page.locator(SECTION).text_content()
    for part in ["Streamer of the Week", f"Week {kw(-1)}", "Category", "Why?", "Watch on Twitch",
                 "How we choose", "consistency (35 %)"]:
        assert part in text, part
    # Die Begründung („Starke Woche …“) sind Daten und bleiben, wie sie sind
    labels = text.replace(f"Starke Woche {XSS}", "")
    for german in ["Woche", "Kategorie", "Regelmäßigkeit", "Zum Profil", "Warum"]:
        assert german not in labels, german
    assert errors == []


def test_home_ignores_invalid_login(context, base_url):
    page, errors = open_page(context, base_url, "index.html",
                             community(**winner(twitchLogin="javascript:alert(1)")))
    page.wait_for_timeout(500)
    assert page.locator(SECTION).is_hidden()
    assert errors == []


@pytest.mark.parametrize("width", [390, 360])
def test_home_phone(make_context, base_url, width):
    context = make_context(viewport={"width": width, "height": 800}, is_mobile=True, has_touch=True)
    page, errors = open_page(context, base_url, "index.html", community(**winner()))
    page.wait_for_selector(f"{SECTION}:not([hidden]) .sotw-card")
    # wie test_pages.py: erst nach unten scrollen (die Hero-Animation ist am Anfang breiter)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(300)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    too_wide = page.evaluate(f"""() => [...document.querySelectorAll('{SECTION} *')]
        .filter((e) => e.getBoundingClientRect().right > {width} + 0.5).length""")
    assert too_wide == 0
    assert errors == []


# ---------- Regeln ----------

def test_database_rules_for_streamer_of_the_week():
    rules = json.loads((ROOT / "database.rules.json").read_text())["rules"]
    nominations = rules["nominations"]
    assert "admins" in nominations[".read"]
    entry = nominations["$woche"]["$uid"]
    assert entry[".read"] == "auth != null && auth.uid === $uid"
    assert "auth.uid === $uid" in entry[".write"]
    assert "!== $uid" in entry[".validate"] and "profiles" in entry[".validate"]
    assert "<= 200" in entry["grund"][".validate"]
    assert entry["$other"][".validate"] is False
    sotw = rules["streamerOfWeek"]
    assert sotw[".read"] is True
    assert "admins" in sotw["$woche"][".write"]
    assert set(sotw["$woche"]) >= {"profilUid", "twitchLogin", "grund", "kategorie", "chosenAt", "$other"}
    text = (ROOT / "database.rules.json").read_text()
    assert "{1," not in text and ",20}" not in text
