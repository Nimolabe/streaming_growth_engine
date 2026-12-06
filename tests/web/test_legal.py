"""Impressum, Datenschutzerklärung, Zustimmung „Streamer der Woche“ und „Konto löschen“."""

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
XSS = "<img src=x onerror=window.__xss=1>"
ME, OTHER, THIRD, ADMIN = "uidMe", "uidOther", "uidThird", "uidAdmin"

FILLED = {
    "anbieter": f"Erika Beispiel {XSS}",
    "strasse": "Musterweg 1",
    "plzOrt": "12345 Beispielstadt",
    "land": "Deutschland",
    "email": "kontakt@example.test",
    "telefon": "",
    "redaktionName": "Erika Beispiel",
    "redaktionAnschrift": "Musterweg 1, 12345 Beispielstadt",
}


def week(offset: int = 0) -> str:
    year, number, _ = (datetime.now(ZoneInfo("Europe/Berlin")) + timedelta(weeks=offset)).isocalendar()
    return f"{year}-W{number:02d}"


def fake_config(context, values: dict) -> None:
    """Ersetzt js/legal-config.js im Browser (die Datei im Repo bleibt unverändert)."""
    body = ("window.SGE_LEGAL = " + json.dumps(values) + ";\n"
            "window.SGE_LEGAL_REQUIRED = ['anbieter', 'strasse', 'plzOrt', 'land', 'email', "
            "'redaktionName', 'redaktionAnschrift'];")
    context.route("**/js/legal-config.js", lambda route: route.fulfill(
        status=200, body=body, content_type="text/javascript; charset=utf-8"))


def open_legal(context, base_url, path, language="de"):
    set_language(context, language)
    page = context.new_page()
    errors = collect_errors(page)
    page.goto(f"{base_url}/{path}", wait_until="load")
    wait_for_auth(page)
    return page, errors


# ---------- Impressum und Datenschutz: Platzhalter-Hinweis ----------

@pytest.mark.parametrize("path", ["impressum.html", "datenschutz.html"])
def test_placeholder_notice_while_fields_missing(context, base_url, path):
    fake_config(context, {**FILLED, "strasse": "BITTE_EINTRAGEN: Straße"})
    page, errors = open_legal(context, base_url, path)
    banner = page.locator("#legal-missing")
    assert banner.is_visible()
    assert "Angaben werden noch ergänzt" in banner.inner_text()
    assert "[wird noch ergänzt]" in page.locator('div[data-legal-lang="de"]').inner_text()
    assert "BITTE_EINTRAGEN" not in page.locator("main").inner_text()
    assert errors == []


@pytest.mark.parametrize("path", ["impressum.html", "datenschutz.html"])
def test_placeholder_notice_disappears_when_filled(context, base_url, path):
    fake_config(context, FILLED)
    page, errors = open_legal(context, base_url, path)
    assert page.locator("#legal-missing").is_hidden()
    text = page.locator('div[data-legal-lang="de"]').inner_text()
    assert "Musterweg 1" in text and "kontakt@example.test" in text
    assert "wird noch ergänzt" not in text
    # Daten bleiben Text (kein HTML aus der Konfiguration)
    assert XSS in text and page.evaluate("window.__xss") is None
    email = page.locator('div[data-legal-lang="de"] a[data-legal="email"]').first
    assert email.get_attribute("href") == "mailto:kontakt@example.test"
    assert errors == []


def test_empty_required_field_counts_as_missing(context, base_url):
    fake_config(context, {**FILLED, "email": "  "})
    page, _ = open_legal(context, base_url, "impressum.html")
    assert page.locator("#legal-missing").is_visible()
    assert page.evaluate("window.SGE_LEGAL_PAGE.missingFields()") == ["email"]


def test_optional_phone_only_when_filled(context, base_url):
    fake_config(context, {**FILLED, "telefon": "+49 30 000000"})
    page, _ = open_legal(context, base_url, "impressum.html")
    assert "+49 30 000000" in page.locator('div[data-legal-lang="de"] .legal-contact').inner_text()
    page2 = context.new_page()
    context.unroute("**/js/legal-config.js")
    fake_config(context, FILLED)
    page2.goto(f"{base_url}/impressum.html", wait_until="load")
    page2.wait_for_function("window.SGE_LEGAL_PAGE !== undefined")
    assert "Telefon" not in page2.locator('[data-legal-lang="de"] .legal-contact').inner_text()


def test_repo_config_and_notice_agree(context, base_url):
    """Mit der echten js/legal-config.js: Hinweis genau dann, wenn noch Platzhalter drin sind."""
    page, errors = open_legal(context, base_url, "impressum.html")
    missing = page.evaluate("window.SGE_LEGAL_PAGE.missingFields()")
    source = (ROOT / "js" / "legal-config.js").read_text(encoding="utf-8")
    assert bool(missing) == ("BITTE_EINTRAGEN" in source.split("window.SGE_LEGAL =", 1)[1])
    assert page.locator("#legal-missing").is_visible() == bool(missing)
    assert errors == []


@pytest.mark.parametrize("path", ["impressum.html", "datenschutz.html"])
def test_legal_pages_english(context, base_url, path):
    fake_config(context, {**FILLED, "land": "BITTE_EINTRAGEN"})
    page, errors = open_legal(context, base_url, path, "en")
    main = page.locator("main").inner_text()
    assert "Details are being added" in main and "[to be added]" in main
    for german in ["Angaben werden", "Verantwortlich", "Datenschutzerklärung", "Speicherdauer", "Stand:"]:
        assert german not in main, german
    expected = "Legal notice" if path == "impressum.html" else "Privacy policy"
    assert page.locator("h1:visible").inner_text() == expected
    assert page.title().startswith(expected)
    # Umschalten zurück auf Deutsch
    page.select_option("[data-sge-language]", "de")
    assert page.locator("h1:visible").inner_text() in {"Impressum", "Datenschutzerklärung"}
    assert errors == []


def test_impressum_names_current_provisions():
    html = (ROOT / "impressum.html").read_text(encoding="utf-8")
    assert "§ 5 DDG" in html and "§ 18 Abs. 2 MStV" in html
    assert "TMG" not in html  # das Telemediengesetz gilt seit Mai 2024 nicht mehr


# ---------- Datenschutzerklärung passt zum Code ----------

def storage_keys_in_code() -> set[str]:
    keys = set()
    for path in (ROOT / "js").glob("*.js"):
        text = path.read_text(encoding="utf-8")
        # direkte Aufrufe und Konstanten wie KEY = "sge-…"
        keys |= set(re.findall(r'(?:local|session)Storage\.(?:get|set|remove)Item\("(sge-[a-z-]+)"', text))
        if re.search(r"(?:local|session)Storage", text):
            keys |= set(re.findall(r'(?:KEY|STORE|STORAGE_KEY|STATE_KEY|KEY_[A-Z]+)\s*=\s*"(sge-[a-z-]+)"', text))
    return keys


def test_privacy_policy_lists_all_browser_storage_keys():
    keys = storage_keys_in_code()
    assert {"sge-language", "sge-country", "sge-quests", "sge-wochenplan", "sge-layout",
            "sge-username-asked", "sge-twitch-state"} <= keys
    html = (ROOT / "datenschutz.html").read_text(encoding="utf-8")
    for key in keys:
        assert html.count(f"<code>{key}</code>") == 2, key  # Deutsch und Englisch


def test_no_cookies_and_no_analytics_in_code():
    for path in [*(ROOT / "js").glob("*.js"), *ROOT.glob("*.html")]:
        text = path.read_text(encoding="utf-8")
        assert "document.cookie" not in text, path.name
        assert "getAnalytics" not in text and "gtag(" not in text, path.name


# Jeder Bereich der Datenbank muss in der Datenschutzerklärung stehen. Kommt ein neuer Bereich
# dazu, scheitert dieser Test: dann Abschnitt 6 der Datenschutzerklärung UND diese Liste anpassen.
DOCUMENTED_AREAS = {
    "users", "usernames", "profiles", "layouts", "following", "followers", "waitlist", "socialIcons",
    "admins", "twitchLinks", "twitchStats", "nominations", "sotwOptIn", "streamerOfWeek",
}


def test_every_database_area_is_documented():
    rules = json.loads((ROOT / "database.rules.json").read_text(encoding="utf-8"))["rules"]
    areas = {k for k in rules if not k.startswith(".")}
    assert areas == DOCUMENTED_AREAS, "Neuer Datenbank-Bereich: Datenschutzerklärung anpassen"
    html = (ROOT / "datenschutz.html").read_text(encoding="utf-8")
    assert "europe-west1" in html
    config = (ROOT / "js" / "firebase-config.js").read_text(encoding="utf-8")
    assert "europe-west1" in config  # Region der Datenbank wie in der Datenschutzerklärung


# ---------- Footer ----------

@pytest.mark.parametrize("path", [*MAIN_PAGES, "admin.html"])
def test_footer_links_on_every_page(context, base_url, path):
    page, errors = open_legal(context, base_url, path)
    links = page.locator(".footer .footer-links a")
    assert links.evaluate_all("els => els.map(e => e.getAttribute('href'))") == ["impressum.html", "datenschutz.html"]
    assert [t.strip() for t in links.all_text_contents()] == ["Impressum", "Datenschutz"]
    page.select_option("[data-sge-language]", "en")
    assert [t.strip() for t in links.all_text_contents()] == ["Legal notice", "Privacy policy"]
    assert errors == []


def test_overlay_has_no_footer():
    html = (ROOT / "overlay.html").read_text(encoding="utf-8")
    assert "<footer" not in html and "impressum.html" not in html


# ---------- Zustimmung „Streamer der Woche“ im Profil ----------

def community(**extra) -> dict:
    profiles = {ME: profile(ME, "ich", name="Ich"), OTHER: profile(OTHER, "andere", name="Andere"),
                THIRD: profile(THIRD, "dritte", name="Dritte")}
    data = {"profiles": profiles, "usernames": {p["usernameLower"]: uid for uid, p in profiles.items()}}
    data.update(extra)
    return data


def open_profile(context, base_url, data, uid=ME, language="de", user=None):
    set_language(context, language)
    seed_db(context, data)
    page = context.new_page()
    errors = collect_errors(page)
    page.goto(f"{base_url}/profil.html", wait_until="load")
    wait_for_auth(page)
    if user:
        page.evaluate("u => window.__setUser(u)", user)
        page.wait_for_function("uid => window.sgeAuth?.user?.uid === uid", arg=user["uid"])
    else:
        login(page, uid, "Ich")
    return page, errors


def optin_ready(page):
    page.wait_for_selector("[data-sotw=optin]")


def test_optin_is_off_by_default_and_can_be_switched(context, base_url):
    data = community(streamerOfWeek={
        week(-1): {"profilUid": ME, "twitchLogin": "ich_tv", "grund": "Gut", "chosenAt": 1},
        week(-2): {"profilUid": OTHER, "twitchLogin": "andere", "grund": "Auch gut", "chosenAt": 1}})
    page, errors = open_profile(context, base_url, data)
    optin_ready(page)
    box = page.locator("[data-sotw=optin]")
    assert not box.is_checked()
    text = page.locator("#sotw-optin").inner_text()
    assert ("Ich möchte als Streamer der Woche infrage kommen und bin einverstanden, dass dann Name, "
            "Twitch-Link, Kategorie und Begründung öffentlich auf der Startseite stehen – erst als "
            "aktueller Streamer der Woche, danach in der Liste „Bisherige Streamer der Woche“.") in text
    assert page.locator('#sotw-optin a[href="datenschutz.html#de-sotw"]').count() == 1

    box.check()
    page.wait_for_selector("#sotw-optin .is-success")
    entry = read_db(page)["sotwOptIn"][ME]
    assert entry["optIn"] is True and isinstance(entry["updatedAt"], int)
    assert set(entry) == {"optIn", "updatedAt"}

    page.locator("[data-sotw=optin]").uncheck()
    page.wait_for_function("() => document.querySelector('#sotw-optin .is-success')?.textContent.includes('nicht mehr')")
    db = read_db(page)
    assert "sotwOptIn" not in db
    # eigene Auswahl ist von der Startseite entfernt, fremde bleibt
    assert list(db["streamerOfWeek"]) == [week(-2)]
    assert errors == []


def test_optin_stays_on_after_reload(context, base_url):
    page, _ = open_profile(context, base_url, community(sotwOptIn={ME: {"optIn": True, "updatedAt": 1}}))
    optin_ready(page)
    assert page.locator("[data-sotw=optin]").is_checked()


def test_optin_without_published_rules(context, base_url):
    context.add_init_script("window.__denyPaths = ['sotwOptIn'];")
    page, errors = open_profile(context, base_url, community())
    page.wait_for_function("() => document.querySelector('#sotw-optin')?.textContent.includes('eingerichtet')")
    assert page.locator("[data-sotw=optin]").count() == 0
    assert errors == []


def test_optin_english_and_not_on_foreign_profiles(context, base_url):
    page, errors = open_profile(context, base_url, community(), language="en")
    optin_ready(page)
    text = page.locator("#sotw-optin").inner_text()
    assert "I would like to be considered as Streamer of the Week" in text
    assert "Ich möchte" not in text and "Datenschutz" not in text
    assert page.locator('#sotw-optin a[href="datenschutz.html#en-sotw"]').count() == 1
    page.goto(f"{base_url}/profil.html?u=andere", wait_until="load")
    page.wait_for_selector(".profile h1")
    page.wait_for_timeout(300)
    assert page.locator("#sotw-optin").count() == 0 and page.locator("#account-delete").count() == 0
    assert errors == []


def test_twitch_consent_links_privacy_policy(context, base_url):
    context.route(f"{base_url}/js/twitch-config.js", lambda route: route.fulfill(
        status=200, content_type="text/javascript",
        body='export const twitchConfig = { clientId: "abcdefghij0123456789" };'))
    page, _ = open_profile(context, base_url, community())
    page.wait_for_selector("[data-twitch=open-consent]")
    page.click("[data-twitch=open-consent]")
    assert page.locator('#twitch-block .twitch-consent a[href="datenschutz.html#de-twitch"]').count() == 1


# ---------- Admin-Seite nur mit Zustimmung ----------

def admin_data(optins=(ME,)) -> dict:
    summary = {"week": week(-1), "daysStreamed": 3, "streams": 3, "hours": 6.0, "avgViewers": 4.0,
               "maxViewers": 8, "regularity": 10, "gambling": False, "topCategory": {"id": "1", "name": "Minecraft"}}
    data = community(
        admins={ADMIN: True},
        twitchLinks={uid: {"twitchId": str(i + 1), "login": f"kanal{i}", "displayName": f"K{i}", "linkedAt": 1}
                     for i, uid in enumerate((ME, OTHER))},
        twitchStats={ME: {week(-1): {"summary": summary}}, OTHER: {week(-1): {"summary": summary}}},
        sotwOptIn={uid: {"optIn": True, "updatedAt": 1} for uid in optins},
        nominations={week(-1): {OTHER: {"profilUid": THIRD, "grund": "Geheim", "createdAt": 1}}},
    )
    data["profiles"][ADMIN] = profile(ADMIN, "chef", name="Chef")
    data["usernames"]["chef"] = ADMIN
    return data


def test_admin_shows_only_candidates_with_consent(context, base_url):
    page, errors = open_profile(context, base_url, admin_data(), uid=ADMIN)
    page.goto(f"{base_url}/admin.html", wait_until="load")
    page.wait_for_selector(".admin-card")
    cards = page.locator(".admin-card")
    assert cards.count() == 1 and cards.first.get_attribute("data-uid") == ME
    text = page.locator("#admin-root").inner_text()
    assert "kanal1" not in text and "@andere" not in text
    # Dritte wurde vorgeschlagen, hat aber nicht zugestimmt: nur als Zahl, ohne Name und Grund
    assert "@dritte" not in text and "Geheim" not in text
    facts = page.locator(".admin-facts").text_content()
    assert "Ohne Zustimmung2" in facts and "Kandidaten1" in facts
    assert errors == []


def test_admin_cannot_select_without_consent(context, base_url):
    page, _ = open_profile(context, base_url, admin_data(optins=()), uid=ADMIN)
    page.goto(f"{base_url}/admin.html", wait_until="load")
    page.wait_for_selector(".admin-facts")
    assert page.locator(".admin-card").count() == 0
    assert page.get_by_role("button", name="Als Streamer der Woche auswählen").count() == 0
    assert "Ohne Zustimmung3" in page.locator(".admin-facts").text_content()


def test_shortlist_requires_consent_core(context, base_url):
    page = context.new_page()
    page.goto(f"{base_url}/index.html", wait_until="load")
    result = page.evaluate("""async (data) => {
      const core = await import('/js/sotw-core.js');
      const without = core.shortlist(data.week, { ...data.db, optIns: {} });
      const withOne = core.shortlist(data.week, { ...data.db, optIns: data.db.sotwOptIn });
      return [without.candidates.length, without.withoutConsent, withOne.candidates.map(c => c.uid), withOne.withoutConsent];
    }""", {"week": week(-1), "db": {**admin_data(), "links": admin_data()["twitchLinks"],
                               "stats": admin_data()["twitchStats"],
                               "nominations": admin_data()["nominations"][week(-1)]}})
    assert result == [0, 3, [ME], 2]


# ---------- Konto löschen ----------

def full_data() -> dict:
    data = community(
        following={ME: {OTHER: True}, OTHER: {ME: True}},
        followers={OTHER: {ME: True}, ME: {OTHER: True}},
        layouts={ME: {"params": "s=live", "updatedAt": 1}, OTHER: {"params": "s=live", "updatedAt": 1}},
        socialIcons={ME: {"tw": "data:image/png;base64,AAAA"}},
        users={ME: {"favorites": {"a": True}}},
        waitlist={"clipHunter": {ME: {"createdAt": 1}, OTHER: {"createdAt": 1}}},
        twitchLinks={ME: {"twitchId": "1", "login": "ich_tv", "displayName": "Ich", "linkedAt": 1}},
        twitchStats={ME: {week(0): {"samples": 1}}},
        nominations={week(0): {ME: {"profilUid": OTHER, "grund": "x", "createdAt": 1},
                               OTHER: {"profilUid": THIRD, "grund": "y", "createdAt": 1}},
                     week(-30): {ME: {"profilUid": THIRD, "grund": "alt", "createdAt": 1}}},
        sotwOptIn={ME: {"optIn": True, "updatedAt": 1}},
        streamerOfWeek={week(-1): {"profilUid": ME, "twitchLogin": "ich_tv", "grund": "g", "chosenAt": 1},
                        week(-2): {"profilUid": OTHER, "twitchLogin": "andere", "grund": "g", "chosenAt": 1}},
    )
    return data


def start_delete(page):
    page.wait_for_selector("[data-account=open]")
    page.click("[data-account=open]")
    assert "Wirklich löschen" in page.locator("#account-delete").inner_text()
    page.click("[data-account=confirm]")


def test_delete_account_removes_own_data_and_auth(context, base_url):
    page, errors = open_profile(context, base_url, full_data())
    start_delete(page)
    page.wait_for_function("() => window.__deletedUser === 'uidMe'")
    page.wait_for_function("() => document.querySelector('#profile-root').textContent.includes('Dein Konto und deine Daten sind gelöscht')")
    db = read_db(page)
    assert set(db["profiles"]) == {OTHER, THIRD}
    assert "ich" not in db["usernames"]
    assert db["following"] == {OTHER: {ME: True}}           # fremder Eintrag: Regeln erlauben kein Löschen
    assert db["followers"] == {ME: {OTHER: True}}           # dito
    assert set(db["layouts"]) == {OTHER}
    assert db["waitlist"] == {"clipHunter": {OTHER: {"createdAt": 1}}}
    for area in ["socialIcons", "users", "twitchLinks", "twitchStats", "sotwOptIn"]:
        assert area not in db, area
    assert db["nominations"] == {week(0): {OTHER: {"profilUid": THIRD, "grund": "y", "createdAt": 1}}}
    assert list(db["streamerOfWeek"]) == [week(-2)]
    assert page.evaluate("window.sgeAuth.user") is None
    assert errors == []


def test_delete_account_needs_confirmation_and_can_be_cancelled(context, base_url):
    page, _ = open_profile(context, base_url, full_data())
    page.wait_for_selector("[data-account=open]")
    page.click("[data-account=open]")
    page.locator("#account-delete").get_by_role("button", name="Abbrechen").click()
    assert page.locator("[data-account=confirm]").count() == 0
    assert ME in read_db(page)["profiles"]


def test_delete_account_asks_for_recent_login_first(context, base_url):
    old = {"uid": ME, "displayName": "Ich", "email": "me@example.test",
           "metadata": {"lastSignInTime": "Mon, 01 Jan 2024 10:00:00 GMT"}}
    page, errors = open_profile(context, base_url, full_data(), user=old)
    start_delete(page)
    page.wait_for_selector("[data-account=relogin]")
    assert "kurz vorher angemeldet" in page.locator("#account-delete").inner_text()
    assert ME in read_db(page)["profiles"]  # nichts gelöscht
    assert page.evaluate("window.__deletedUser") is None
    page.click("[data-account=relogin]")
    page.wait_for_selector("#auth-modal:not([hidden])")
    assert errors == []


def test_delete_account_requires_recent_login_after_data(context, base_url):
    context.add_init_script("window.__deleteUserError = 'auth/requires-recent-login';")
    page, errors = open_profile(context, base_url, full_data())
    start_delete(page)
    page.wait_for_selector("[data-account=relogin]")
    assert "Deine Daten sind gelöscht" in page.locator("#account-delete").inner_text()
    assert ME not in read_db(page)["profiles"]
    assert page.evaluate("window.sgeAuth.user.uid") == ME
    assert errors == []


def test_delete_account_keeps_account_without_published_rules(context, base_url):
    context.add_init_script("window.__denyPaths = ['sotwOptIn'];")
    page, errors = open_profile(context, base_url, full_data())
    start_delete(page)
    page.wait_for_function("() => document.querySelector('#account-delete [data-account=message]')")
    assert "Konto bleibt deshalb bestehen" in page.locator("#account-delete").inner_text()
    assert page.evaluate("window.__deletedUser") is None
    assert page.evaluate("window.sgeAuth.user.uid") == ME
    assert errors == []


def test_delete_account_without_username(context, base_url):
    # Nach dem Nutzernamen wurde in diesem Tab schon gefragt (sonst liegt der Dialog darüber)
    context.add_init_script("sessionStorage.setItem('sge-username-asked', 'uidMe');")
    page, errors = open_profile(context, base_url, {"profiles": {}, "waitlist": {"clipHunter": {ME: {"createdAt": 1}}}})
    page.wait_for_selector("[data-account=open]")
    page.click("[data-account=open]")
    page.click("[data-account=confirm]")
    page.wait_for_function("() => window.__deletedUser === 'uidMe'")
    assert "waitlist" not in read_db(page)
    assert errors == []


def test_delete_account_english(context, base_url):
    page, errors = open_profile(context, base_url, full_data(), language="en")
    page.wait_for_selector("[data-account=open]")
    text = page.locator("#account-delete").inner_text()
    assert "Delete account" in text and "Konto" not in text and "löschen" not in text
    assert errors == []


@pytest.mark.parametrize("width", [390, 360])
def test_profile_sections_on_phone(make_context, base_url, width):
    context = make_context(viewport={"width": width, "height": 844}, is_mobile=True, has_touch=True)
    page, errors = open_profile(context, base_url, full_data())
    optin_ready(page)
    page.click("[data-account=open]")
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    assert errors == []


# ---------- Regeln ----------

def test_database_rules_for_consent():
    rules = json.loads((ROOT / "database.rules.json").read_text(encoding="utf-8"))["rules"]
    optin = rules["sotwOptIn"]
    assert "admins" in optin[".read"]
    entry = optin["$uid"]
    assert entry[".read"] == "auth != null && auth.uid === $uid"
    assert entry[".write"] == "auth != null && auth.uid === $uid"
    assert entry["optIn"][".validate"] == "newData.val() === true"
    assert entry["$other"][".validate"] is False
    sotw = rules["streamerOfWeek"]["$woche"]
    assert "sotwOptIn" in sotw[".validate"] and "optIn').val() === true" in sotw[".validate"]
    # Selbst löschen ja, selbst schreiben nein
    assert "!newData.exists() && data.child('profilUid').val() === auth.uid" in sotw[".write"]
