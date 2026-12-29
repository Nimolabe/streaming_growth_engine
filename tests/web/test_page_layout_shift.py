"""Setups und Guides ohne Layout-Verschiebung beim Laden (Lighthouse-CLS, Dezember 2026).

Vorher (Lighthouse mobil, 412 px): `setups.html` CLS 0,17–0,21, `guides.html` 0,18. Die Inhalte
entstehen erst per JavaScript; beim ersten Zeichnen stand der Footer mitten im Bild und wurde
danach weggeschoben. Jetzt hält `main.main-js` (css/setups.css) mindestens eine Bildschirmhöhe
frei, und `js/guides.js` baut die Guides sofort auf statt bei DOMContentLoaded.

Damit der Fehler im Test sicher auftritt, kommt das Seiten-Skript absichtlich verzögert an
(wie bei einem langsamen Netz): Der Browser zeichnet dann zuerst ohne Inhalt.
"""

from __future__ import annotations

import time

import pytest
from conftest import collect_errors, set_language

LAYOUT_SHIFTS = """() => new Promise((resolve) => {
  const shifts = [];
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries()) {
      if (entry.hadRecentInput) continue;
      shifts.push({ value: entry.value, nodes: (entry.sources || []).map((s) =>
        s.node && s.node.nodeType === 1 ? s.node.tagName + "." + s.node.className : "#text") });
    }
  }).observe({ type: "layout-shift", buffered: true });
  setTimeout(() => resolve(shifts), 800);
})"""

# Seite → Skript, das den Inhalt aufbaut
PAGES = {"setups.html": "js/setups.js", "guides.html": "js/guides.js"}
CASES = [(page, width) for page in PAGES for width in (412, 390, 360)] + [("setups.html", 320)]


def open_slow(make_context, base_url, page_name, language, width, delay=1.2):
    context = make_context(viewport={"width": width, "height": 823}, is_mobile=True,
                           has_touch=True)
    set_language(context, language)
    page = context.new_page()
    errors = collect_errors(page)
    if delay:
        def slow(route):
            time.sleep(delay)  # Chrome zeichnet erst nach etwa 0,5 s Warten ohne Inhalt
            route.continue_()
        page.route(f"**/{PAGES[page_name]}", slow)
    page.goto(f"{base_url}/{page_name}", wait_until="load")
    return page, errors


@pytest.mark.parametrize("language", ["de", "en"])
@pytest.mark.parametrize(("page_name", "width"), CASES)
def test_no_layout_shift_when_content_comes_late(make_context, base_url, page_name, width,
                                                  language):
    page, errors = open_slow(make_context, base_url, page_name, language, width)
    shifts = page.evaluate(LAYOUT_SHIFTS)
    assert sum(s["value"] for s in shifts) < 0.005, shifts
    # Der Inhalt ist wirklich da (sonst wäre „keine Verschiebung“ wertlos)
    footer_top = page.evaluate("document.querySelector('body > footer').getBoundingClientRect().top")
    assert footer_top > 823
    assert errors == []


@pytest.mark.parametrize("language", ["de", "en"])
@pytest.mark.parametrize("page_name", list(PAGES))
def test_no_layout_shift_while_loading(make_context, base_url, page_name, language):
    page, errors = open_slow(make_context, base_url, page_name, language, 412, delay=0)
    shifts = page.evaluate(LAYOUT_SHIFTS)
    assert sum(s["value"] for s in shifts) < 0.005, shifts
    assert errors == []


@pytest.mark.parametrize("width", [1280, 1920])
@pytest.mark.parametrize("page_name", ["setups.html", "setups.html#streamer",
                                       "setups.html#katalog", "guides.html"])
def test_reserved_height_changes_nothing_visible(make_context, base_url, page_name, width):
    """Die Mindesthöhe ist nur ein Platzhalter: Der fertige Inhalt ist auch auf großen
    Bildschirmen höher, der Footer steht also genau dort, wo er ohne sie stünde."""
    context = make_context(viewport={"width": width, "height": 1080})
    page = context.new_page()
    errors = collect_errors(page)
    page.goto(f"{base_url}/{page_name}", wait_until="load")
    natural = page.evaluate("""() => {
      const main = document.querySelector('main');
      const before = main.getBoundingClientRect().height;
      main.style.minHeight = '0';
      const after = main.getBoundingClientRect().height;
      return { before, after, viewport: innerHeight };
    }""")
    assert natural["after"] == natural["before"]
    assert natural["after"] > natural["viewport"]
    assert errors == []


def test_guides_are_built_before_dom_content_loaded(make_context, base_url):
    """Guides sofort aufbauen: DOMContentLoaded wartet auf alle Module (auth.js mit Firebase)."""
    context = make_context(viewport={"width": 412, "height": 823})
    context.add_init_script("""document.addEventListener('DOMContentLoaded', () => {
      window.__guidesAtReady = document.querySelectorAll('#guides article').length;
    });""")
    page = context.new_page()
    errors = collect_errors(page)
    page.route("**/js/auth.js", lambda route: (time.sleep(0.3), route.continue_()))
    page.goto(f"{base_url}/guides.html#obs", wait_until="load")
    assert page.evaluate("window.__guidesAtReady") >= 6
    assert page.locator("#obs").count() == 1
    assert errors == []
