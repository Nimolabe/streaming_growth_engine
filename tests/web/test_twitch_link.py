"""„Mit Twitch verknüpfen“ und „Deine Woche auf Twitch“ im eigenen Profil.

Twitch ist nachgebaut: id.twitch.tv (Anmeldung, Widerruf) und api.twitch.tv (Get Users) werden
im Browser abgefangen. Es gibt keine echten Anfragen.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import pytest
from conftest import collect_errors, login, profile, read_db, seed_db, set_language, wait_for_auth

ROOT = Path(__file__).resolve().parents[2]
UID = "uidAnna"
STATE = "a1" * 16
TOKEN = "tok3n-nicht-speichern"
BLOCK = "#twitch-block"


def week(offset: int = 0) -> str:
    year, number, _ = (datetime.now(ZoneInfo("Europe/Berlin")) + timedelta(weeks=offset)).isocalendar()
    return f"{year}-W{number:02d}"


def base_data(**extra) -> dict:
    data = {"profiles": {UID: profile(UID, "anna", name="Anna")}, "usernames": {"anna": UID}}
    data.update(extra)
    return data


def link_entry(login_name="anna_tv", display="Anna_TV") -> dict:
    return {"twitchId": "4711", "login": login_name, "displayName": display, "linkedAt": 1_700_000_000_000}


class TwitchFake:
    """Fängt Anfragen an Twitch ab und merkt sie sich."""

    def __init__(self, context, users=None, status=200):
        self.authorize: list[str] = []
        self.users_headers: list[dict] = []
        self.revoked: list[str] = []
        self.users = users if users is not None else [
            {"id": "4711", "login": "anna_tv", "display_name": "Anna_TV"}]
        self.status = status
        context.route("https://id.twitch.tv/**", self._id)
        context.route("https://api.twitch.tv/**", self._api)

    def _id(self, route):
        url = route.request.url
        if "/oauth2/authorize" in url:
            self.authorize.append(url)
            route.fulfill(status=204, body="")
        elif "/oauth2/revoke" in url:
            self.revoked.append(route.request.post_data or "")
            route.fulfill(status=200, body="", headers={"Access-Control-Allow-Origin": "*"})
        else:
            route.fulfill(status=404, body="")

    def _api(self, route):
        self.users_headers.append(dict(route.request.headers))
        route.fulfill(status=self.status, content_type="application/json",
                      headers={"Access-Control-Allow-Origin": "*"},
                      body=json.dumps({"data": self.users}))


def open_profile(context, base_url, data=None, language="de", path="profil.html"):
    set_language(context, language)
    seed_db(context, data if data is not None else base_data())
    page = context.new_page()
    errors = collect_errors(page)
    page.goto(f"{base_url}/{path}", wait_until="load")
    login(page, UID, "Anna")
    return page, errors


def block_text(page) -> str:
    page.wait_for_selector(f"{BLOCK} h2")
    page.wait_for_function("() => !document.querySelector('#twitch-block').textContent.includes('…')")
    return page.locator(BLOCK).text_content()


def return_from_twitch(page, base_url, fragment="", query="", state=STATE, uid=UID):
    page.evaluate(
        "([s, uid]) => sessionStorage.setItem('sge-twitch-state', JSON.stringify({ state: s, uid, at: Date.now() }))",
        [state, uid])
    page.goto(f"{base_url}/profil.html{query}{fragment}", wait_until="load")
    wait_for_auth(page)


# ---------- Ohne Verknüpfung ----------

def test_consent_then_redirect_to_twitch_with_state(context, base_url):
    twitch = TwitchFake(context)
    page, errors = open_profile(context, base_url)
    assert "Verknüpfe deinen Twitch-Kanal" in block_text(page)
    page.click("[data-twitch=open-consent]")
    text = page.locator(".twitch-consent").text_content()
    assert "alle 15 Minuten" in text and "jederzeit lösen" in text and "nicht ganz sicher" in text
    start = page.locator("[data-twitch=start]")
    assert start.is_disabled()
    page.check("[data-twitch=consent-check]")
    with page.expect_request("https://id.twitch.tv/oauth2/authorize**") as request:
        start.click()
    query = parse_qs(urlparse(request.value.url).query, keep_blank_values=True)
    config = (ROOT / "js" / "twitch-config.js").read_text()
    assert query["response_type"] == ["token"]
    assert query["scope"] == [""]
    assert query["force_verify"] == ["true"]
    assert query["redirect_uri"] == [f"{base_url}/profil.html"]
    assert f'"{query["client_id"][0]}"' in config
    state = query["state"][0]
    assert len(state) == 32
    saved = json.loads(page.evaluate("sessionStorage.getItem('sge-twitch-state')"))
    assert saved["state"] == state and saved["uid"] == UID
    assert twitch.users_headers == []
    assert errors == []


def test_no_twitch_block_for_other_profiles_or_logged_out(context, base_url):
    data = base_data()
    data["profiles"]["uidBen"] = profile("uidBen", "ben")
    data["usernames"]["ben"] = "uidBen"
    page, errors = open_profile(context, base_url, data, path="profil.html?u=ben")
    page.wait_for_selector(".profile h1")
    assert page.locator(BLOCK).count() == 0
    page.evaluate("window.__setUser(null)")
    page.goto(f"{base_url}/profil.html", wait_until="load")
    page.wait_for_selector(".profile-state h1")
    assert page.locator(BLOCK).count() == 0
    assert errors == []


def test_not_configured_shows_hint(context, base_url):
    context.route(f"{base_url}/js/twitch-config.js", lambda route: route.fulfill(
        status=200, content_type="text/javascript", body='export const twitchConfig = { clientId: "" };'))
    page, errors = open_profile(context, base_url)
    assert "noch nicht eingerichtet" in block_text(page)
    assert page.locator("[data-twitch=open-consent]").count() == 0
    assert errors == []


# ---------- Rückkehr von Twitch ----------

def test_return_saves_link_without_token(context, base_url):
    twitch = TwitchFake(context)
    page, errors = open_profile(context, base_url)
    block_text(page)
    return_from_twitch(page, base_url, f"#access_token={TOKEN}&scope=&state={STATE}&token_type=bearer")
    page.wait_for_selector(".twitch-message.is-success")
    assert "twitch.tv/anna_tv" in block_text(page)
    link = read_db(page)["twitchLinks"][UID]
    assert set(link) == {"twitchId", "login", "displayName", "linkedAt"}
    assert (link["twitchId"], link["login"], link["displayName"]) == ("4711", "anna_tv", "Anna_TV")
    assert isinstance(link["linkedAt"], int) and link["linkedAt"] > 1_700_000_000_000
    # Token weg aus Adresse, Speicher und Datenbank; bei Twitch widerrufen
    assert TOKEN not in page.url and "access_token" not in page.url
    storage = page.evaluate("JSON.stringify(localStorage) + JSON.stringify(sessionStorage)")
    assert TOKEN not in storage and "sge-twitch-state" not in storage
    assert twitch.users_headers[0]["authorization"] == f"Bearer {TOKEN}"
    assert twitch.users_headers[0]["client-id"]
    page.wait_for_function("() => true")
    page.wait_for_timeout(200)
    assert any(f"token={TOKEN}" in body for body in twitch.revoked)
    assert errors == []


def test_wrong_state_is_rejected(context, base_url):
    twitch = TwitchFake(context)
    page, errors = open_profile(context, base_url)
    block_text(page)
    return_from_twitch(page, base_url, f"#access_token={TOKEN}&scope=&state={'b2' * 16}")
    page.wait_for_selector(".twitch-message.is-error")
    assert "passte nicht" in block_text(page)
    assert "twitchLinks" not in read_db(page)
    assert twitch.users_headers == []
    assert TOKEN not in page.url
    page.wait_for_timeout(200)
    assert twitch.revoked
    assert errors == []


def test_state_of_other_user_is_rejected(context, base_url):
    TwitchFake(context)
    page, _ = open_profile(context, base_url)
    block_text(page)
    return_from_twitch(page, base_url, f"#access_token={TOKEN}&state={STATE}", uid="uidMallory")
    page.wait_for_selector(".twitch-message.is-error")
    assert "twitchLinks" not in read_db(page)


def test_denied_on_twitch(context, base_url):
    TwitchFake(context)
    page, errors = open_profile(context, base_url)
    block_text(page)
    return_from_twitch(page, base_url, query=f"?error=access_denied&error_description=The+user+denied&state={STATE}")
    page.wait_for_selector(".twitch-message.is-error")
    assert "abgebrochen" in block_text(page)
    assert "error=" not in page.url and "state=" not in page.url
    assert "twitchLinks" not in read_db(page)
    assert errors == []


def test_unexpected_twitch_answer_is_not_saved(context, base_url):
    TwitchFake(context, users=[{"id": "1", "login": "<img src=x onerror=alert(1)>", "display_name": "x"}])
    page, _ = open_profile(context, base_url)
    block_text(page)
    return_from_twitch(page, base_url, f"#access_token={TOKEN}&state={STATE}")
    page.wait_for_selector(".twitch-message.is-error")
    assert "twitchLinks" not in read_db(page)


def test_display_name_stays_text(context, base_url):
    TwitchFake(context, users=[{"id": "4711", "login": "anna_tv", "display_name": "<img src=x onerror=window.__xss=1>"}])
    page, errors = open_profile(context, base_url)
    block_text(page)
    return_from_twitch(page, base_url, f"#access_token={TOKEN}&state={STATE}")
    page.wait_for_selector(".twitch-message.is-success")
    assert "<img src=x onerror=window.__xss=1>" in block_text(page)
    assert page.locator(f"{BLOCK} img").count() == 0
    assert page.evaluate("window.__xss") is None
    assert errors == []


def test_rules_missing_when_saving(context, base_url):
    TwitchFake(context)
    page, errors = open_profile(context, base_url)
    block_text(page)
    page.add_init_script("window.__denyPaths = ['twitchLinks', 'twitchStats'];")
    return_from_twitch(page, base_url, f"#access_token={TOKEN}&state={STATE}")
    page.wait_for_selector(".twitch-message.is-error")
    assert "wird gerade eingerichtet" in block_text(page)
    assert errors == []


def test_rules_missing_when_loading(context, base_url):
    context.add_init_script("window.__denyPaths = ['twitchLinks', 'twitchStats'];")
    page, errors = open_profile(context, base_url)
    assert "wird gerade eingerichtet" in block_text(page)
    assert page.locator("[data-twitch=open-consent]").count() == 0
    page.wait_for_selector(".profile h1")  # das restliche Profil bleibt
    assert errors == []


# ---------- Mit Verknüpfung und Zahlen ----------

def stats_data(gambling=False) -> dict:
    return base_data(
        twitchLinks={UID: link_entry()},
        twitchStats={UID: {
            week(-1): {"liveSamples": 20, "summary": {
                "week": week(-1), "daysStreamed": 3, "streams": 4, "hours": 9.5, "avgViewers": 6.5,
                "maxViewers": 14, "regularity": 11, "growthPct": 12.5, "gambling": gambling,
                "topCategory": {"id": "27471", "name": "Minecraft <b>x</b>"}}},
            week(0): {"samples": 30, "liveSamples": 4, "viewerSum": 18, "viewerMax": 7,
                      "days": {"1": 2, "2": 2}},
        }},
    )


def test_week_card_shows_numbers_german(context, base_url):
    page, errors = open_profile(context, base_url, stats_data())
    text = block_text(page)
    assert "twitch.tv/anna_tv" in text
    summary = page.locator("[data-twitch=summary]").text_content()
    for part in ["Tage mit Stream3", "Streams4", "Stunden9,5", "Ø Zuschauer6,5",
                 "Höchste Zuschauerzahl14", "+12,5 %", "11 Tage in 4 Wochen", "Minecraft <b>x</b>"]:
        assert part in summary, part
    running = page.locator("[data-twitch=running]").text_content()
    assert "Tage mit Stream2" in running and "Ø Zuschauer4,5" in running and "7" in running
    assert f"KW {int(week(-1)[-2:])}" in text
    assert "Follower-Zahlen fehlen bewusst" in text
    assert "Glücksspiel" not in text
    assert errors == []


def test_week_card_english_without_german_leftovers(context, base_url):
    page, errors = open_profile(context, base_url, stats_data(), language="en")
    text = block_text(page)
    for word in ["Your week on Twitch", "Days streamed", "Avg. viewers", "Peak viewers", "Consistency",
                 "11 days in 4 weeks", "Week ", "This week so far", "Linked with", "Unlink", "6.5"]:
        assert word in text, word
    for german in ["Tage", "Zuschauer", "Woche", "Verknüpf", "Stunden", "KW "]:
        assert german not in text, german
    assert errors == []


def test_language_switch_rerenders(context, base_url):
    page, _ = open_profile(context, base_url, stats_data())
    block_text(page)
    page.select_option("[data-sge-language]", "en")
    page.wait_for_function("() => document.querySelector('#twitch-block').textContent.includes('Your week on Twitch')")


def test_gambling_is_marked(context, base_url):
    page, _ = open_profile(context, base_url, stats_data(gambling=True))
    assert "Glücksspiel wird von der Streaming Growth Engine nicht unterstützt" in block_text(page)


def test_no_numbers_yet(context, base_url):
    page, _ = open_profile(context, base_url, base_data(twitchLinks={UID: link_entry()}))
    assert "Noch keine Zahlen" in block_text(page)


def test_unlink_deletes_link_and_numbers(context, base_url):
    page, errors = open_profile(context, base_url, stats_data())
    block_text(page)
    page.click("[data-twitch=unlink]")
    assert "alle gesammelten Zahlen gelöscht" in page.locator(BLOCK).text_content()
    page.click("[data-twitch=unlink-confirm]")
    page.wait_for_selector(".twitch-message.is-success")
    db = read_db(page)
    assert "twitchLinks" not in db and "twitchStats" not in db
    assert page.locator("[data-twitch=open-consent]").is_visible()
    assert errors == []


@pytest.mark.parametrize("width", [390, 360])
def test_phone_without_horizontal_scroll(make_context, base_url, width):
    context = make_context(viewport={"width": width, "height": 800}, is_mobile=True, has_touch=True)
    page, errors = open_profile(context, base_url, stats_data())
    block_text(page)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.click("[data-twitch=unlink]")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    assert errors == []


def test_phone_consent_without_horizontal_scroll(make_context, base_url):
    context = make_context(viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
    page, _ = open_profile(context, base_url)
    block_text(page)
    page.click("[data-twitch=open-consent]")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


# ---------- Regeln ----------

def rules() -> dict:
    return json.loads((ROOT / "database.rules.json").read_text())["rules"]


def test_database_rules_for_twitch():
    r = rules()
    assert r["admins"]["$uid"][".write"] is False
    assert r["admins"]["$uid"][".read"] == "auth != null && auth.uid === $uid"
    links = r["twitchLinks"]
    assert "admins" in links[".read"]
    assert set(links["$uid"]) >= {".read", ".write", ".validate", "twitchId", "login",
                                  "displayName", "linkedAt", "$other"}
    assert "now" in links["$uid"]["linkedAt"][".validate"]
    stats = r["twitchStats"]
    assert "admins" in stats[".read"]
    assert "!newData.exists()" in stats["$uid"][".write"]
    # Firebase lehnt Quantoren wie {1,20} ab (PR #8)
    text = (ROOT / "database.rules.json").read_text()
    assert "{1," not in text and ",20}" not in text


def test_week_key_matches_python(context, base_url):
    page = context.new_page()
    page.goto(f"{base_url}/index.html", wait_until="load")
    result = page.evaluate("""async () => {
      const m = await import('/js/twitch-link.js');
      return [m.weekKey(new Date('2026-11-29T23:30:00Z')), m.weekKey(new Date('2026-11-29T22:59:00Z')),
              m.shiftWeek('2026-W01', -1), m.shiftWeek('2026-W53', 1), m.weekKey(), m.weekNumber('2026-W07')];
    }""")
    assert result[:4] == ["2026-W49", "2026-W48", "2025-W52", "2027-W01"]
    assert result[4] == week(0)
    assert result[5] == 7
