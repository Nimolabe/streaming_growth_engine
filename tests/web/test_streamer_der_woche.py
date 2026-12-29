"""Streamer der Woche: Vorschläge im Profil, Admin-Seite, Startseite und Abzeichen."""

from __future__ import annotations

import json
import re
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


EVENT = f"{SECTION} [data-sotw-event] .sotw-event-card"


def step_states(page) -> dict:
    return page.evaluate("""() => Object.fromEntries([...document.querySelectorAll(
        '#streamer-der-woche [data-sotw-step]')].map((li) => [li.dataset.sotwStep, li.dataset.done]))""")


def wait_steps(page, expected: dict) -> None:
    page.wait_for_function("""(exp) => {
      const items = [...document.querySelectorAll('#streamer-der-woche [data-sotw-step]')];
      return items.length === 3 && items.every((li) => li.dataset.done === exp[li.dataset.sotwStep]);
    }""", arg=expected)


def test_home_event_without_selection(context, base_url):
    page, errors = open_page(context, base_url, "index.html", community())
    page.wait_for_selector(EVENT)
    page.wait_for_timeout(400)
    assert page.locator(SECTION).is_visible()
    assert page.locator(f"{SECTION} .sotw-card").count() == 0
    assert page.locator(f"{SECTION} [data-sotw-body]").is_hidden()
    text = page.locator(EVENT).text_content()
    for part in ["Werde Streamer der Woche", "Platz ganz oben auf unserer Startseite",
                 "Abzeichen „Streamer der Woche“", "Nächste Auswahl", "So machst du mit",
                 "Konto anlegen", "Twitch verknüpfen", "Teilnahme bestätigen"]:
        assert part in text, part
    # Gewichte kommen aus js/sotw-config.js (nicht doppelt hart codiert)
    assert "Regelmäßigkeit (35 %)" in page.locator(f"{SECTION} [data-sotw-how]").text_content()
    assert errors == []


def test_home_event_without_rules(context, base_url):
    context.add_init_script("window.__deny = true;")
    page, errors = open_page(context, base_url, "index.html", community(**winner()))
    page.wait_for_selector(EVENT)
    page.wait_for_timeout(500)
    assert page.locator(f"{SECTION} .sotw-card").count() == 0
    assert page.locator(f"{SECTION} [data-sotw-past]").is_hidden()
    assert page.locator(EVENT).is_visible()
    assert page.locator("[data-sotw-action=register]").is_visible()
    assert errors == []


def test_home_event_logged_out(context, base_url):
    page, errors = open_page(context, base_url, "index.html", community())
    wait_steps(page, {"account": "false", "twitch": "false", "optin": "false"})
    assert page.locator("[data-sotw-action=register]").is_visible()
    assert page.locator("[data-sotw-action=login]").is_visible()
    assert page.get_attribute("[data-sotw-action=twitch]", "href") == "profil.html#twitch-block"
    assert page.get_attribute("[data-sotw-action=optin]", "href") == "profil.html#sotw-optin"
    assert page.locator("[data-sotw-done]").count() == 0
    page.click("[data-sotw-action=register]")
    page.wait_for_selector("#auth-modal:not([hidden])")
    assert page.locator('.auth-tab[data-tab="register"]').get_attribute("class").split().count("active") == 1
    assert errors == []


def test_home_event_logged_in_without_twitch(context, base_url):
    data = community()
    del data["sotwOptIn"][DANI]
    page, errors = open_page(context, base_url, "index.html", data, DANI)
    wait_steps(page, {"account": "true", "twitch": "false", "optin": "false"})
    assert page.locator("[data-sotw-action=register]").count() == 0
    assert page.locator("[data-sotw-action=twitch]").is_visible()
    assert page.locator(f"{SECTION} [data-sotw-step=account] .sotw-step-mark").text_content() == "✓"
    assert errors == []


def test_home_event_logged_in_without_profile(context, base_url):
    page, errors = open_page(context, base_url, "index.html", community(), "uidNeu")
    wait_steps(page, {"account": "false", "twitch": "false", "optin": "false"})
    assert page.locator("[data-sotw-action=create-profile]").is_visible()
    assert errors == []


def test_home_event_twitch_without_consent(context, base_url):
    data = community()
    del data["sotwOptIn"][ANNA]
    page, errors = open_page(context, base_url, "index.html", data, ANNA)
    wait_steps(page, {"account": "true", "twitch": "true", "optin": "false"})
    assert page.locator("[data-sotw-action=optin]").is_visible()
    assert page.locator("[data-sotw-action=twitch]").count() == 0
    assert page.locator("[data-sotw-done]").count() == 0
    assert errors == []


def test_home_event_all_done(context, base_url):
    page, errors = open_page(context, base_url, "index.html", community(), ANNA)
    wait_steps(page, {"account": "true", "twitch": "true", "optin": "true"})
    assert "Du bist dabei ✓" in page.locator("[data-sotw-done]").text_content()
    assert page.locator(f"{SECTION} [data-sotw-action]").count() == 0
    # Abmelden setzt den Stand zurück
    page.evaluate("window.__setUser(null)")
    wait_steps(page, {"account": "false", "twitch": "false", "optin": "false"})
    assert page.locator("[data-sotw-done]").count() == 0
    assert errors == []


def test_home_event_status_partly_denied(context, base_url):
    context.add_init_script("window.__denyPaths = ['sotwOptIn'];")
    page, errors = open_page(context, base_url, "index.html", community(), ANNA)
    page.wait_for_selector(f"{SECTION} .sotw-step-problem")
    wait_steps(page, {"account": "true", "twitch": "true", "optin": "false"})
    assert errors == []


def test_home_countdown_next_monday(context, base_url):
    # Sonntag, 6.12.2026, 13:00 deutscher Zeit → Montag, 7.12.2026, 06:00 (Winterzeit, UTC+1)
    set_language(context, "de")
    page = context.new_page()
    errors = collect_errors(page)
    page.clock.install(time=datetime(2026, 12, 6, 12, 0, tzinfo=ZoneInfo("UTC")))
    page.goto(f"{base_url}/index.html", wait_until="load")
    page.wait_for_selector(f"{SECTION} [data-sotw-countdown] time")
    assert page.get_attribute(f"{SECTION} [data-sotw-countdown]", "data-sotw-next") == "2026-12-07T05:00:00.000Z"
    assert page.locator(f"{SECTION} [data-sotw-countdown] time").text_content() == "noch 17 Std. 0 Min."
    when = page.locator(f"{SECTION} .sotw-countdown-when").text_content()
    assert "Montag" in when and "06:00" in when and "deutsche Zeit" in when
    # die Anzeige zählt weiter
    page.clock.run_for(31 * 60 * 1000)
    page.wait_for_function("() => document.querySelector('#streamer-der-woche [data-sotw-countdown] time').textContent.includes('16 Std.')")
    assert errors == []


@pytest.mark.parametrize("now", [
    datetime(2026, 12, 7, 4, 59, tzinfo=ZoneInfo("UTC")),   # Montag 05:59 → heute 06:00
    datetime(2026, 12, 7, 5, 0, tzinfo=ZoneInfo("UTC")),    # genau 06:00 → nächste Woche
    datetime(2027, 3, 27, 12, 0, tzinfo=ZoneInfo("UTC")),   # vor der Sommerzeit
    datetime(2027, 10, 30, 22, 0, tzinfo=ZoneInfo("UTC")),  # Nacht der Winterzeit
    datetime(2026, 12, 31, 23, 30, tzinfo=ZoneInfo("UTC")),  # Jahreswechsel
])
def test_countdown_matches_zoneinfo(context, base_url, now):
    page = context.new_page()
    page.goto(f"{base_url}/index.html", wait_until="load")
    got = page.evaluate("""async (ms) => {
      const core = await import('/js/sotw-core.js');
      return core.nextSelection(new Date(ms)).toISOString();
    }""", now.timestamp() * 1000)
    berlin = ZoneInfo("Europe/Berlin")
    local = now.astimezone(berlin)
    expected = None
    for add in range(8):
        day = (local + timedelta(days=add)).date()
        if day.isoweekday() != 1:
            continue
        at = datetime(day.year, day.month, day.day, 6, 0, tzinfo=berlin)
        if at > now:
            expected = at
            break
    assert got == expected.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def past_winners(count: int) -> dict:
    """Gewinner der letzten `count` Wochen (Woche -1 ist der aktuelle)."""
    uids = [ANNA, BEN, CARA, DANI, ADMIN, ANNA]
    return {"streamerOfWeek": {week(-1 - i): {"profilUid": uids[i], "twitchLogin": "anna_tv",
                                               "grund": "", "kategorie": "", "chosenAt": 1}
                               for i in range(count)}}


def test_home_past_winners(context, base_url):
    data = community(**past_winners(6))
    data["profiles"][BEN]["name"] = XSS
    data["streamerOfWeek"]["kaputt"] = {"profilUid": CARA, "twitchLogin": "cara"}
    data["streamerOfWeek"][week(-8)] = {"profilUid": "uidGibtsNicht", "twitchLogin": "x"}
    page, errors = open_page(context, base_url, "index.html", data)
    page.wait_for_selector(f"{SECTION} .sotw-card")
    page.wait_for_selector(f"{SECTION} [data-sotw-past]:not([hidden]) .sotw-past-link")
    links = page.locator(f"{SECTION} .sotw-past-link")
    assert links.count() == 4  # höchstens 4, ohne den aktuellen Gewinner
    weeks = [links.nth(i).get_attribute("data-sotw-week") for i in range(4)]
    assert weeks == [week(-2), week(-3), week(-4), week(-5)]
    first = links.nth(0)
    assert first.get_attribute("href") == "profil.html?u=ben"
    assert XSS in first.text_content() and f"@ben · KW {kw(-2)}" in first.text_content()
    assert page.evaluate("window.__xss") is None
    # nur öffentliche Angaben: keine Begründung, keine Zahlen, keine Kandidaten
    past_text = page.locator(f"{SECTION} [data-sotw-past]").text_content()
    assert "Starke Woche" not in past_text and "Dani" in past_text
    assert "uidGibtsNicht" not in page.content()
    assert errors == []


def test_home_past_winners_without_current(context, base_url):
    data = community(streamerOfWeek={week(-5): {"profilUid": ANNA, "twitchLogin": "anna_tv", "chosenAt": 1}})
    page, errors = open_page(context, base_url, "index.html", data)
    page.wait_for_selector(f"{SECTION} [data-sotw-past]:not([hidden]) .sotw-past-link")
    assert page.locator(f"{SECTION} .sotw-card").count() == 0
    assert page.locator(f"{SECTION} .sotw-past-link").count() == 1
    assert errors == []


def test_home_hero_link_and_community_banner(context, base_url):
    page, errors = open_page(context, base_url, "index.html", community())
    hero = page.locator(".sotw-hero-link")
    assert hero.get_attribute("href") == "#streamer-der-woche"
    assert "Werde Streamer der Woche" in hero.text_content()
    page.goto(f"{base_url}/community.html", wait_until="load")
    banner = page.locator(".sotw-banner")
    assert banner.get_attribute("href") == "index.html#streamer-der-woche"
    assert "Streamer der Woche – mach mit" in banner.text_content()
    page.select_option("[data-sge-language]", "en")
    page.wait_for_function("() => document.querySelector('.sotw-banner').textContent.includes('join in')")
    page.goto(f"{base_url}/index.html#streamer-der-woche", wait_until="load")
    page.wait_for_selector(EVENT)
    page.wait_for_function("() => Math.abs(document.getElementById('streamer-der-woche').getBoundingClientRect().top) < 200")
    page.select_option("[data-sge-language]", "en")
    page.wait_for_function("() => document.querySelector('.sotw-hero-link').textContent.includes('New: become Streamer of the Week')")
    page.wait_for_function("() => document.querySelector('#streamer-der-woche .sotw-event-title').textContent === 'Become Streamer of the Week'")
    # keine neue Seite in der Hauptnavigation
    assert page.locator("nav a[href*='streamer-der-woche']").count() == 0
    assert errors == []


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
    page.wait_for_selector(EVENT)
    page.wait_for_timeout(500)
    assert page.locator(f"{SECTION} .sotw-card").count() == 0
    assert page.locator(f"{SECTION} [data-sotw-past]").is_hidden()
    assert errors == []


def test_home_old_selection_only_in_past_list(context, base_url):
    page, _ = open_page(context, base_url, "index.html", community(**winner(offset=-4)))
    page.wait_for_selector(f"{SECTION} .sotw-past-link")
    assert page.locator(f"{SECTION} .sotw-card").count() == 0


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


# ---------- Event-Karte: Englisch und Handy ----------

def test_home_event_english(context, base_url):
    data = community()
    del data["sotwOptIn"][ANNA]
    page, errors = open_page(context, base_url, "index.html", data, ANNA, language="en")
    wait_steps(page, {"account": "true", "twitch": "true", "optin": "false"})
    text = page.locator(EVENT).text_content()
    for part in ["Become Streamer of the Week", "Every week", "Here is what you win",
                 "A spot at the top of our home page", "badge on your profile", "Next selection",
                 "to go", "German time", "How to take part", "Create an account", "Link Twitch",
                 "Confirm participation", "View profile"]:
        assert part in text, part
    for german in ["Werde", "Nächste", "erledigt", "offen", "Konto", "Zum Profil", "deutsche Zeit",
                   "Montag", "Dezember", "Januar", " T. ", "Std."]:
        # Wortgrenze: „January“ enthält „Januar“ (fiel erst Ende Dezember auf)
        assert not re.search(rf"(?<!\w){re.escape(german.strip())}(?!\w)", text), german
    # Umschalten zurück auf Deutsch zeichnet neu
    page.select_option("[data-sge-language]", "de")
    page.wait_for_function("() => document.querySelector('#streamer-der-woche .sotw-event-title').textContent === 'Werde Streamer der Woche'")
    assert errors == []


@pytest.mark.parametrize("width", [390, 360])
def test_home_event_phone(make_context, base_url, width):
    context = make_context(viewport={"width": width, "height": 800}, is_mobile=True, has_touch=True)
    page, errors = open_page(context, base_url, "index.html", community(**past_winners(5)))
    page.wait_for_selector(f"{SECTION} .sotw-past-link")
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(300)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    too_wide = page.evaluate(f"""() => [...document.querySelectorAll('{SECTION} *, .sotw-hero-link')]
        .filter((e) => e.getBoundingClientRect().right > {width} + 0.5).length""")
    assert too_wide == 0
    assert errors == []


def test_community_banner_phone(make_context, base_url):
    context = make_context(viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
    page, errors = open_page(context, base_url, "community.html", community())
    page.wait_for_selector(".sotw-banner")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    assert errors == []


# ---------- Profil: Karte und Sprungmarken ----------

def test_profile_optin_card_states(context, base_url):
    data = community()
    del data["sotwOptIn"][ANNA]
    page, errors = open_page(context, base_url, "profil.html", data, ANNA)
    card = page.locator("#sotw-optin")
    page.wait_for_selector("#sotw-optin-check")
    wait_profile_steps = """(exp) => {
      const items = [...document.querySelectorAll('#sotw-optin [data-sotw-step]')];
      return items.length === 3 && items.every((li) => li.dataset.done === exp[li.dataset.sotwStep]);
    }"""
    page.wait_for_function(wait_profile_steps, arg={"account": "true", "twitch": "true", "optin": "false"})
    # die Karte steht direkt unter der Profil-Kopfzeile, vor der Beschreibung
    assert page.evaluate("""() => {
      const card = document.getElementById('sotw-optin');
      const bio = document.querySelector('.profile .profile-bio');
      return Boolean(bio && card.compareDocumentPosition(bio) & Node.DOCUMENT_POSITION_FOLLOWING);
    }""")
    assert page.locator("#sotw-optin [data-sotw-done]").count() == 0
    page.check("#sotw-optin-check")
    page.wait_for_function(wait_profile_steps, arg={"account": "true", "twitch": "true", "optin": "true"})
    assert "Du bist dabei ✓" in card.locator("[data-sotw-done]").text_content()
    assert card.locator(".sotw-optin-event").get_attribute("href") == "index.html#streamer-der-woche"
    assert errors == []


def test_profile_optin_card_without_twitch(context, base_url):
    page, errors = open_page(context, base_url, "profil.html", community(), DANI)
    page.wait_for_selector("#sotw-optin .sotw-step-link")
    assert page.get_attribute("#sotw-optin .sotw-step-link", "href") == "#twitch-block"
    assert page.get_attribute("#sotw-optin [data-sotw-step=twitch]", "data-done") == "false"
    # Zustimmung ist da, aber ohne Twitch noch nicht „dabei“
    assert page.get_attribute("#sotw-optin [data-sotw-step=optin]", "data-done") == "true"
    assert page.locator("#sotw-optin [data-sotw-done]").count() == 0
    assert errors == []


def in_view(page, selector: str) -> None:
    page.wait_for_function("""(sel) => {
      const el = document.querySelector(sel);
      if (!el) return false;
      const r = el.getBoundingClientRect();
      return r.top >= 0 && r.top < 160 && document.activeElement === el;
    }""", arg=selector)


@pytest.mark.parametrize("target", ["sotw-optin", "twitch-block"])
def test_profile_jump_marks(make_context, base_url, target):
    context = make_context(viewport={"width": 1280, "height": 600})
    set_language(context, "de")
    seed_db(context, community())
    page = context.new_page()
    errors = collect_errors(page)
    page.goto(f"{base_url}/index.html", wait_until="load")
    login(page, ANNA)
    page.goto(f"{base_url}/profil.html#{target}", wait_until="load")
    in_view(page, f"#{target}")
    assert page.url.endswith(f"#{target}")
    assert errors == []


def test_profile_jump_mark_after_login(make_context, base_url):
    context = make_context(viewport={"width": 390, "height": 700}, is_mobile=True, has_touch=True)
    page, errors = open_page(context, base_url, "profil.html#twitch-block", community())
    page.wait_for_timeout(300)
    login(page, ANNA)
    in_view(page, "#twitch-block")
    assert errors == []


def test_home_step_link_reaches_profile_section(context, base_url):
    data = community()
    del data["sotwOptIn"][ANNA]
    page, errors = open_page(context, base_url, "index.html", data, ANNA)
    wait_steps(page, {"account": "true", "twitch": "true", "optin": "false"})
    page.click("[data-sotw-action=optin]")
    page.wait_for_url("**/profil.html#sotw-optin")
    in_view(page, "#sotw-optin")
    assert errors == []


@pytest.mark.parametrize("width", [390, 360])
def test_profile_optin_card_phone(make_context, base_url, width):
    context = make_context(viewport={"width": width, "height": 800}, is_mobile=True, has_touch=True)
    page, errors = open_page(context, base_url, "profil.html", community(), DANI, language="en")
    page.wait_for_selector("#sotw-optin .sotw-step-link")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    # die 3 Schritte stehen untereinander, kein Titel wird abgeschnitten
    lefts = page.evaluate("""() => [...document.querySelectorAll('#sotw-optin [data-sotw-step]')]
        .map((li) => Math.round(li.getBoundingClientRect().left))""")
    assert len(set(lefts)) == 1
    clipped = page.evaluate("""() => [...document.querySelectorAll('#sotw-optin .sotw-step-title')]
        .filter((e) => e.scrollWidth > e.clientWidth + 1).length""")
    assert clipped == 0
    assert errors == []
