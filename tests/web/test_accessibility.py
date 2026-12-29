"""Barrierefreiheit mit axe-core: alle Hauptseiten, Deutsch und Englisch, Desktop und 390 px.

axe-core liegt als feste Datei unter ``tests/web/vendor/`` (Version, Lizenz und Prüfsumme in
``vendor/README.md``) und wird per ``add_script_tag(path=…)`` eingespielt – kein Laden aus dem
Internet. Fehlschlagen lassen Verstöße der Stufen „critical“ und „serious“; „moderate“ und
„minor“ werden nur gezählt (``SGE_AXE_REPORT=1`` gibt sie aus).

Die Seiten laufen mit ``prefers-reduced-motion: reduce``: Dann blendet ``js/motion.js`` nichts
per GSAP ein, und axe misst keine halb sichtbaren Elemente (sonst schwanken die Kontrastwerte).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from conftest import MAIN_PAGES, collect_errors, set_language, wait_for_auth

AXE_FILE = Path(__file__).resolve().parent / "vendor" / "axe-core-4.14.1.min.js"
BLOCKING = {"critical", "serious"}
LANGUAGES = ["de", "en"]
WIDTHS = [1280, 390]

# Bewusste Ausnahmen: (Seite, Regel, Beginn des CSS-Selektors) → Begründung.
# Nur eintragen, was sich nicht sinnvoll beheben lässt, und im PR nennen.
EXCEPTIONS: dict[tuple[str, str, str], str] = {
    ("index.html", "color-contrast", ".marquee-track"): (
        "Laufband der Startseite: rein dekorative Schlagwörter (Twitch, YouTube, Zeitplan …) mit "
        "aria-hidden=\"true\"; WCAG 1.4.3 nimmt reine Dekoration von der Kontrastanforderung aus. "
        "Der gedämpfte Ton ist gewollt, damit das Band nicht vom Inhalt ablenkt."),
}

AXE_RUN = """async () => {
  const result = await axe.run(document, { resultTypes: ["violations"] });
  return result.violations.map((v) => ({
    id: v.id, impact: v.impact, help: v.help,
    nodes: v.nodes.map((n) => ({ target: n.target.join(" "), summary: n.failureSummary })),
  }));
}"""


def is_excepted(path: str, rule: str, target: str) -> bool:
    return any(path == page and rule == rule_id and target.startswith(prefix)
               for (page, rule_id, prefix) in EXCEPTIONS)


def audit(page, path: str) -> tuple[list[str], list[str]]:
    """Gibt (blockierende Verstöße, übrige Hinweise) als lesbare Zeilen zurück."""
    page.add_script_tag(path=str(AXE_FILE))
    blocking, other = [], []
    for violation in page.evaluate(AXE_RUN):
        for node in violation["nodes"]:
            line = f"{violation['impact']}: {violation['id']} – {violation['help']} @ {node['target']}"
            if violation["impact"] not in BLOCKING:
                other.append(line)
            elif not is_excepted(path, violation["id"], node["target"]):
                blocking.append(f"{line}\n    {node['summary']}")
    if os.environ.get("SGE_AXE_REPORT"):
        print(f"\n[{path}] blockierend: {len(blocking)}, sonstige: {len(other)}")
        for line in other:
            print("  ", line)
    return blocking, other


def open_for_audit(make_context, base_url, path, language, width):
    context = make_context(viewport={"width": width, "height": 900}, reduced_motion="reduce",
                           is_mobile=width < 500, has_touch=width < 500)
    set_language(context, language)
    page = context.new_page()
    errors = collect_errors(page)
    page.goto(f"{base_url}/{path}", wait_until="load")
    wait_for_auth(page)
    # Einmal nach unten und zurück, damit nachgeladene Inhalte (Guides, Community) da sind
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(300)
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(200)
    return page, errors


def test_axe_file_is_vendored_and_unchanged():
    import base64
    import hashlib

    data = AXE_FILE.read_bytes()
    assert data.startswith(b"/*! axe v4.14.1")
    digest = base64.b64encode(hashlib.sha256(data).digest()).decode()
    assert digest == "KTSJmUUM3yhJqOcLeRL8LahahJ2jnA0NU5T1HUqe2Vw="  # SRI aus dem npm-Paket
    assert (AXE_FILE.parent / "axe-core-LICENSE.txt").is_file()


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("path", MAIN_PAGES)
def test_no_serious_accessibility_violations(make_context, base_url, path, language, width):
    page, errors = open_for_audit(make_context, base_url, path, language, width)
    blocking, _ = audit(page, path)
    assert blocking == [], "\n".join(blocking)
    assert errors == []


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_wochenplan_with_plan_and_errors(make_context, base_url, language, width):
    """Auch der erzeugte Plan und die Fehleranzeige müssen zugänglich sein."""
    page, errors = open_for_audit(make_context, base_url, "wochenplan.html", language, width)
    page.wait_for_selector("html[data-wochenplan=ready]")
    page.fill("#wp-games input", "Slots")
    page.click("#wp-submit")
    page.wait_for_selector("#wp-errors:not([hidden])")
    blocking, _ = audit(page, "wochenplan.html")
    assert blocking == [], "\n".join(blocking)

    page.fill("#wp-games input", "Minecraft")
    page.click("[data-quick=evenings]")
    page.click("#wp-submit")
    page.wait_for_selector(".wp-card")
    page.locator(".wp-why summary").first.click()
    page.click("#wp-share")
    page.wait_for_selector(".wp-share:not([hidden])")
    blocking, _ = audit(page, "wochenplan.html")
    assert blocking == [], "\n".join(blocking)
    assert errors == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_login_dialog(make_context, base_url, language):
    page, errors = open_for_audit(make_context, base_url, "guides.html", language, 1280)
    page.click("#login-btn")
    page.wait_for_selector("#auth-modal:not([hidden])")
    blocking, _ = audit(page, "guides.html")
    assert blocking == [], "\n".join(blocking)
    page.click('.auth-tab[data-tab="register"]')
    blocking, _ = audit(page, "guides.html")
    assert blocking == [], "\n".join(blocking)
    assert errors == []


def test_exceptions_are_still_needed(make_context, base_url):
    """Eine Ausnahme, die nicht mehr greift, soll aus der Liste verschwinden."""
    page, _ = open_for_audit(make_context, base_url, "index.html", "de", 390)
    page.add_script_tag(path=str(AXE_FILE))
    targets = {(v["id"], n["target"]) for v in page.evaluate(AXE_RUN) for n in v["nodes"]}
    for (path, rule, prefix) in EXCEPTIONS:
        assert path == "index.html"
        assert any(rule == r and t.startswith(prefix) for r, t in targets), (path, rule, prefix)


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_profile_twitch_block(make_context, base_url, language, width):
    """Eigenes Profil: Einwilligung zur Twitch-Verknüpfung und Karte „Deine Woche auf Twitch“."""
    from conftest import login, seed_db
    from test_twitch_link import UID, base_data, stats_data

    for data, action in ((base_data(), "consent"), (stats_data(gambling=True), "card")):
        context = make_context(viewport={"width": width, "height": 900}, reduced_motion="reduce",
                               is_mobile=width < 500, has_touch=width < 500)
        set_language(context, language)
        seed_db(context, data)
        page = context.new_page()
        errors = collect_errors(page)
        page.goto(f"{base_url}/profil.html", wait_until="load")
        login(page, UID, "Anna")
        page.wait_for_function(
            "() => { const b = document.querySelector('#twitch-block');"
            " return b && !b.textContent.includes('…'); }")
        if action == "consent":
            page.click("[data-twitch=open-consent]")
        else:
            page.wait_for_selector("[data-twitch=summary]")
            page.click("[data-twitch=unlink]")
        blocking, _ = audit(page, "profil.html")
        assert blocking == [], "\n".join(blocking)
        assert errors == []


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_streamer_of_the_week(make_context, base_url, language, width):
    """Admin-Seite mit Vorauswahl und Formular, Startseite mit Auswahl, Vorschlag im Profil."""
    from conftest import login, seed_db
    from test_streamer_der_woche import ADMIN, BEN, community, winner

    def open_(path, uid):
        context = make_context(viewport={"width": width, "height": 900}, reduced_motion="reduce",
                               is_mobile=width < 500, has_touch=width < 500)
        set_language(context, language)
        seed_db(context, community(**winner()))
        page = context.new_page()
        errors = collect_errors(page)
        page.goto(f"{base_url}/{path}", wait_until="load")
        wait_for_auth(page)
        if uid:
            login(page, uid)
        return page, errors

    page, errors = open_("admin.html", ADMIN)
    page.wait_for_selector(".admin-card")
    page.locator(".admin-details summary").first.click()
    page.locator(".admin-card").nth(0).locator("button").last.click()
    page.wait_for_selector(".admin-form")
    blocking, _ = audit(page, "admin.html")
    assert blocking == [], "\n".join(blocking)
    assert errors == []

    page, errors = open_("index.html", None)
    page.wait_for_selector("#streamer-der-woche:not([hidden]) .sotw-card")
    blocking, _ = audit(page, "index.html")
    assert blocking == [], "\n".join(blocking)
    assert errors == []

    page, errors = open_("profil.html?u=anna", BEN)
    page.wait_for_selector(".sotw-badge")
    page.click("[data-sotw=open]")
    blocking, _ = audit(page, "profil.html")
    assert blocking == [], "\n".join(blocking)
    assert errors == []


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_own_profile_with_consent_and_delete(make_context, base_url, language, width):
    """Eigenes Profil: Zustimmung „Streamer der Woche“ und Rückfrage „Konto löschen“."""
    from conftest import login, profile, seed_db

    context = make_context(viewport={"width": width, "height": 900}, reduced_motion="reduce",
                           is_mobile=width < 500, has_touch=width < 500)
    set_language(context, language)
    seed_db(context, {"profiles": {"uidA11y": profile("uidA11y", "anna", name="Anna")},
                      "usernames": {"anna": "uidA11y"}})
    page = context.new_page()
    errors = collect_errors(page)
    page.goto(f"{base_url}/profil.html", wait_until="load")
    login(page, "uidA11y", "Anna")
    page.wait_for_selector("[data-sotw=optin]")
    page.click("[data-account=open]")
    page.wait_for_selector("[data-account=confirm]")
    blocking, _ = audit(page, "profil.html")
    assert blocking == [], "\n".join(blocking)
    assert errors == []


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_streamer_of_the_week_event(make_context, base_url, language, width):
    """Startseite: Event-Karte abgemeldet (mit früheren Gewinnern) und „Du bist dabei ✓“."""
    from conftest import login, seed_db
    from test_streamer_der_woche import ANNA, community, past_winners

    for uid in (None, ANNA):
        context = make_context(viewport={"width": width, "height": 900}, reduced_motion="reduce",
                               is_mobile=width < 500, has_touch=width < 500)
        set_language(context, language)
        seed_db(context, community(**past_winners(5)))
        page = context.new_page()
        errors = collect_errors(page)
        page.goto(f"{base_url}/index.html", wait_until="load")
        wait_for_auth(page)
        if uid:
            login(page, uid)
            page.wait_for_selector("#streamer-der-woche [data-sotw-done]")
        page.wait_for_selector("#streamer-der-woche .sotw-past-link")
        blocking, _ = audit(page, "index.html")
        assert blocking == [], "\n".join(blocking)
        assert errors == []


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_community_unreachable(make_context, base_url, language, width):
    """Community mit blockiertem Firebase: Meldung und „Erneut versuchen“ (Kleinkram Dez. 2026)."""
    context = make_context(viewport={"width": width, "height": 900}, reduced_motion="reduce",
                           is_mobile=width < 500, has_touch=width < 500)
    set_language(context, language)
    page = context.new_page()
    page.route("https://www.gstatic.com/firebasejs/**", lambda route: route.abort())
    page.goto(f"{base_url}/community.html", wait_until="load")
    page.wait_for_selector("#results-retry:not([hidden])")
    blocking, _ = audit(page, "community.html")
    assert blocking == [], "\n".join(blocking)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
