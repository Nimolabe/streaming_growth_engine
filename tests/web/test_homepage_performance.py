"""Startseite schnell und ohne Layout-Verschiebung (Kleinkram Dezember 2026, Lighthouse 73 → Ziel 80).

Vorher: GSAP, ScrollTrigger und Lenis (etwa 140 KB) liefen synchron; Navigation, Hero-Text und
Stream-Fenster blieben unsichtbar, bis GSAP lief. Der Hero-Text war darum erst spät „sichtbar“
(LCP). Jetzt ist der Einstieg eine CSS-Animation, GSAP kommt erst nach dem Laden der Seite.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from conftest import collect_errors, set_language

ROOT = Path(__file__).resolve().parents[2]
VENDOR = ("gsap.min.js", "ScrollTrigger.min.js", "lenis.min.js")

LAYOUT_SHIFTS = """() => new Promise((resolve) => {
  const shifts = [];
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries()) if (!entry.hadRecentInput) shifts.push(entry.value);
  }).observe({ type: "layout-shift", buffered: true });
  setTimeout(() => resolve(shifts), 1500);
})"""

LCP = """() => new Promise((resolve) => {
  new PerformanceObserver((list) => {
    const last = list.getEntries().at(-1);
    resolve({ time: last.startTime, tag: last.element && last.element.tagName });
  }).observe({ type: "largest-contentful-paint", buffered: true });
})"""


def open_home(make_context, base_url, language="de", width=1280, **options):
    context = make_context(viewport={"width": width, "height": 800}, is_mobile=width < 500,
                           has_touch=width < 500, **options)
    set_language(context, language)
    page = context.new_page()
    errors = collect_errors(page)
    page.goto(f"{base_url}/index.html", wait_until="load")
    return page, errors


def test_animation_libraries_are_not_loaded_synchronously():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    for name in VENDOR:
        assert not re.search(rf'<script[^>]+src="js/vendor/{re.escape(name)}"', html), name
    # Der Einstieg hängt an keiner Bibliothek mehr
    motion = (ROOT / "js" / "motion.js").read_text(encoding="utf-8")
    assert "function intro()" not in motion and ".hero [data-hero]" not in motion


@pytest.mark.parametrize("width", [1280, 390])
def test_gsap_comes_after_load(make_context, base_url, width):
    page, errors = open_home(make_context, base_url, width=width)
    page.wait_for_function("() => window.__motionReady === true")
    timing = page.evaluate("""() => {
      const nav = performance.getEntriesByType("navigation")[0];
      const gsap = performance.getEntriesByType("resource").find((r) => r.name.endsWith("gsap.min.js"));
      return { load: nav.loadEventStart, gsap: gsap && gsap.startTime };
    }""")
    assert timing["gsap"] is not None and timing["gsap"] >= timing["load"]
    assert errors == []


@pytest.mark.parametrize("width", [1280, 390])
def test_hero_appears_without_animation_libraries(make_context, base_url, width):
    """Der Einstieg hängt nicht mehr an GSAP: Auch wenn gsap.min.js & Co. nie ankommen, sind
    Navigation, Hero-Text und Stream-Fenster nach dem Einstieg ganz sichtbar."""
    context = make_context(viewport={"width": width, "height": 800}, is_mobile=width < 500,
                           has_touch=width < 500)
    set_language(context, "de")
    page = context.new_page()
    errors = collect_errors(page)
    page.route("**/js/vendor/*.js", lambda route: route.abort())
    page.goto(f"{base_url}/index.html", wait_until="load")
    page.wait_for_function("() => document.getAnimations().length > 0 && document.getAnimations()"
                           ".every((a) => a.playState !== 'running' || !String(a.animationName)"
                           ".startsWith('intro'))")
    for selector in (".nav", ".hero .lead", ".hero h1 .line > span", ".stream"):
        assert page.locator(selector).first.is_visible(), selector
        assert page.evaluate(f"getComputedStyle(document.querySelector('{selector}')).opacity") == "1"
    assert page.evaluate(LCP)["tag"] in ("P", "IMG", "H1", "SPAN")
    assert [e for e in errors if "Failed to load resource" not in e] == []


@pytest.mark.parametrize("language", ["de", "en"])
@pytest.mark.parametrize("width", [390, 360, 1280])
def test_no_layout_shift_while_loading(make_context, base_url, language, width):
    """Vorher (sichtbar geworden durch den früheren Einstieg): Auf Englisch sprang der Hero-Text,
    weil erst Deutsch gezeichnet und dann übersetzt wurde bzw. die Schrift wechselte."""
    page, errors = open_home(make_context, base_url, language, width)
    shifts = page.evaluate(LAYOUT_SHIFTS)
    assert sum(shifts) < 0.005, shifts
    assert errors == []


@pytest.mark.parametrize("width", [1280, 390])
def test_intro_ends_where_gsap_ended(make_context, base_url, width):
    """Endlage des Stream-Fensters wie vorher mit GSAP (Desktop mit Perspektive, Handy ohne)."""
    page, errors = open_home(make_context, base_url, width=width)
    page.wait_for_function("() => window.__motionReady === true")
    page.wait_for_function("() => document.getAnimations().filter((a) => a.playState === 'running'"
                           " && a.animationName && a.animationName.startsWith('intro')).length === 0")
    matrix = page.evaluate("getComputedStyle(document.querySelector('.stream')).transform")
    values = [float(v) for v in matrix[len("matrix3d("):-1].split(",")]
    assert values[0] == pytest.approx(0.987688, abs=1e-4)   # rotateY(-9deg) rotateX(3deg)
    assert values[2] == pytest.approx(0.156434, abs=1e-4)
    assert (values[3] != 0) == (width > 960)                # Perspektive nur am Desktop
    for selector in (".nav", ".hero .lead", ".hero h1", ".stream"):
        assert page.evaluate(f"getComputedStyle(document.querySelector('{selector}')).opacity") == "1"
    assert errors == []


def test_reduced_motion_loads_no_animation_library(make_context, base_url):
    page, errors = open_home(make_context, base_url, reduced_motion="reduce")
    page.wait_for_function("() => document.querySelector('[data-viewers]').textContent === '1.284'")
    names = page.evaluate("performance.getEntriesByType('resource').map((r) => r.name)")
    assert not any(name.endswith(VENDOR) for name in names)
    assert "motion" not in page.evaluate("document.documentElement.className")
    assert page.locator(".hero .lead").is_visible()
    assert errors == []


def test_images_below_the_hero_are_lazy_and_sized():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    images = re.findall(r"<img\b[^>]*>", html)
    assert images
    for index, tag in enumerate(images):
        assert re.search(r'\bwidth="\d+"', tag) and re.search(r'\bheight="\d+"', tag), tag
        if index == 0:  # Hero-Bild: sofort und mit Vorrang
            assert 'fetchpriority="high"' in tag and "loading=" not in tag
        else:
            assert 'loading="lazy"' in tag, tag


def test_only_the_heading_font_is_preloaded():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    preloads = re.findall(r'<link rel="preload"[^>]*>', html)
    assert len(preloads) == 1 and "space-grotesk-latin-700" in preloads[0]
    assert 'crossorigin' in preloads[0]
    fonts = (ROOT / "css" / "fonts.css").read_text(encoding="utf-8")
    assert fonts.count("@font-face") == fonts.count("font-display: swap")
