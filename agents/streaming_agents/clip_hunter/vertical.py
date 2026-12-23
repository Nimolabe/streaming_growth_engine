"""Hochformat-Vorlagen für fertige Clips (TikTok, YouTube Shorts, Reels): 1080 × 1920.

Vier Vorlagen:

- ``unscharf`` (Standard): Gameplay mittig in voller Breite, darüber und darunter dieselbe Szene
  vergrößert und unscharf. Braucht keine Facecam.
- ``zoom``: Ausschnitt aus der Bildmitte, füllt das ganze Hochformat.
- ``facecam-oben``: Facecam oben (ein Drittel), Gameplay darunter (zwei Drittel), beides
  zugeschnitten.
- ``facecam-kreis``: Gameplay füllt das Bild, die Facecam sitzt als Kreis oben links.

Die Facecam kommt aus dem Layout-Baukasten (``--layout-url``, Geometrie wie ``camRect()`` in
``js/layout-core.js`` – ein Paritätstest prüft beide) oder von Hand (``--facecam x,y,w,h`` in
Pixeln des Videos).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from subprocess import CalledProcessError, TimeoutExpired, run
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from .audio_signal import MediaError, check_media_path, require_ffmpeg

Template = Literal["unscharf", "zoom", "facecam-oben", "facecam-kreis"]
TEMPLATES: tuple[str, ...] = ("unscharf", "zoom", "facecam-oben", "facecam-kreis")
FACECAM_TEMPLATES = frozenset({"facecam-oben", "facecam-kreis"})
DEFAULT_TEMPLATE: Template = "unscharf"

OUT_W, OUT_H = 1080, 1920
# facecam-oben: Facecam ein Drittel, Gameplay zwei Drittel (gerade Zahlen für yuv420p).
TOP_CAM_H = 640
# facecam-kreis: Durchmesser und Lage des Kreises. Oben links, weil rechts die Knöpfe von
# TikTok/Shorts/Reels liegen und unten Beschreibung und Musikzeile; oben bleiben etwa 200 px
# für die Reiter („Folge ich“/„Für dich“) frei.
CIRCLE_D = 420
CIRCLE_RING = 10
CIRCLE_X, CIRCLE_Y = 60, 230


class LayoutError(ValueError):
    """Facecam-Angabe oder Layout-Link nicht lesbar (freundliche Meldung)."""


# ------------------------------------------------------------------ Geometrie wie layout-core.js
# Canvas des Overlays: 1920 × 1080. Werte exakt wie in js/layout-core.js (Paritätstest).
LAYOUT_CANVAS = (1920, 1080)
CAMS = ("tl", "tr", "bl", "br")
FRAMES = ("color", "plain")
CAM_SIZES = {"s": (480, 270), "m": (640, 360), "l": (800, 450)}
EDGE_SIDE, EDGE_TOP, EDGE_BOTTOM = 60, 112, 968
LABEL_H = 58
PLAIN_SIDE, PLAIN_BAR = 6, 42


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    def as_dict(self) -> dict[str, float]:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}


@dataclass(frozen=True)
class LayoutConfig:
    cam: str = "bl"
    cs: str = "s"
    frame: str = "color"
    fs: bool = False


def layout_config(params: dict[str, str]) -> LayoutConfig:
    """Wie ``normalize()`` in js/layout-core.js – nur die Werte für die Facecam."""
    cam = params.get("cam")
    cs = params.get("cs")
    frame = params.get("frame")
    fs = params.get("fs")
    return LayoutConfig(cam=cam if cam in CAMS else "bl",
                        cs=cs if cs in CAM_SIZES else "s",
                        frame=frame if frame in FRAMES else "color",
                        fs=fs in {"1", "true", True})


def _plain_borders(config: LayoutConfig) -> tuple[int, int, int]:
    """(oben, Seite, unten) des schlichten Rahmens."""
    return (PLAIN_BAR if config.fs else PLAIN_SIDE), PLAIN_SIDE, PLAIN_BAR


def frame_rect(config: LayoutConfig) -> Rect:
    """Äußerer Rahmen der Facecam – wie ``frameRect()``."""
    width, height = CAM_SIZES.get(config.cs, CAM_SIZES["s"])
    plain = config.frame == "plain"
    top, side, bottom = _plain_borders(config)
    w = width + 2 * side if plain else width
    h = height + top + bottom if plain else height
    group_h = h if plain else h + LABEL_H
    corner = config.cam if config.cam in CAMS else "bl"
    x = EDGE_SIDE if corner.endswith("l") else LAYOUT_CANVAS[0] - EDGE_SIDE - w
    y = EDGE_TOP if corner.startswith("t") else EDGE_BOTTOM - group_h
    return Rect(x, y, w, h)


def cam_rect(config: LayoutConfig) -> Rect:
    """Fläche des Kamerabilds – wie ``camRect()``."""
    outer = frame_rect(config)
    if config.frame != "plain":
        return outer
    top, side, bottom = _plain_borders(config)
    return Rect(outer.x + side, outer.y + top, outer.w - 2 * side, outer.h - top - bottom)


def params_from_layout_url(url: str) -> dict[str, str]:
    """Parameter aus einem Link des Layout-Baukastens (Teilen-Link, Overlay-Link oder nur
    ``cam=tr&cs=m``). Abfrage und Fragment zählen, die Abfrage gewinnt."""
    text = (url or "").strip()
    if not text:
        raise LayoutError("Der Layout-Link ist leer.")
    if "=" not in text:
        raise LayoutError("Im Layout-Link stehen keine Einstellungen (z. B. cam=tr).")
    parts = urlsplit(text if "://" in text or text.startswith(("/", "?", "#")) else "?" + text)
    params: dict[str, str] = {}
    for source in (parts.fragment, parts.query):
        for key, values in parse_qs(source, keep_blank_values=True).items():
            params[key] = values[-1]
    return params


def facecam_from_layout(url: str, width: int, height: int) -> Rect:
    """Facecam im Video aus einem Layout-Link: ``camRect()`` auf die Videogröße umgerechnet."""
    rect = cam_rect(layout_config(params_from_layout_url(url)))
    sx, sy = width / LAYOUT_CANVAS[0], height / LAYOUT_CANVAS[1]
    return clamp_rect(Rect(rect.x * sx, rect.y * sy, rect.w * sx, rect.h * sy), width, height)


_FACECAM = re.compile(r"^\s*(\d{1,5})\s*,\s*(\d{1,5})\s*,\s*(\d{1,5})\s*,\s*(\d{1,5})\s*$")


def parse_facecam(text: str, width: int, height: int) -> Rect:
    """``x,y,w,h`` in Pixeln des Videos (z. B. ``40,600,480,270``)."""
    match = _FACECAM.match(text or "")
    if not match:
        raise LayoutError("--facecam erwartet x,y,Breite,Höhe in Pixeln, z. B. 40,600,480,270.")
    x, y, w, h = (int(value) for value in match.groups())
    if w < 16 or h < 16:
        raise LayoutError("Die Facecam ist zu klein (mindestens 16 × 16 Pixel).")
    if x >= width or y >= height:
        raise LayoutError(f"Die Facecam liegt außerhalb des Videos ({width} × {height}).")
    return clamp_rect(Rect(x, y, w, h), width, height)


def clamp_rect(rect: Rect, width: int, height: int) -> Rect:
    """Ganzzahlig, gerade und innerhalb des Videos (für crop in FFmpeg)."""
    x = max(0, min(round(rect.x), width - 16))
    y = max(0, min(round(rect.y), height - 16))
    w = max(16, min(round(rect.w), width - x))
    h = max(16, min(round(rect.h), height - y))
    return Rect(x - x % 2, y - y % 2, w - w % 2, h - h % 2)


# ------------------------------------------------------------------ Video lesen
@dataclass(frozen=True)
class VideoProbe:
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool


def _rate(text: str | None) -> float:
    try:
        top, _, bottom = (text or "0/1").partition("/")
        value = float(top) / float(bottom or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0
    return value if 0 < value < 1000 else 0.0


def probe_video(path: str | Path) -> VideoProbe:
    require_ffmpeg()
    media = check_media_path(path)
    command = ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
               "-show_entries",
               ("format=duration:stream=codec_type,width,height,avg_frame_rate,"
                "r_frame_rate"), "-of", "json", str(media)]
    try:
        response = run(command, capture_output=True, text=True, timeout=60, check=True)
        info = json.loads(response.stdout)
        duration = float(info["format"]["duration"])
    except (CalledProcessError, TimeoutExpired, json.JSONDecodeError, KeyError, TypeError,
            ValueError) as exc:
        raise MediaError("Das Video konnte nicht gelesen werden.") from exc
    streams = info.get("streams", [])
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    if not video or not video.get("width") or not video.get("height"):
        raise MediaError("Für fertige Clips wird ein Video gebraucht (die Datei hat kein Bild).")
    fps = _rate(video.get("avg_frame_rate")) or _rate(video.get("r_frame_rate")) or 30.0
    return VideoProbe(duration=duration, width=int(video["width"]), height=int(video["height"]),
                      fps=fps, has_audio=any(item.get("codec_type") == "audio"
                                             for item in streams))


def output_fps(source_fps: float) -> int:
    """30 oder 60 Bilder pro Sekunde – wie die Quelle (ab etwa 45 fps → 60)."""
    return 60 if source_fps >= 45 else 30


# ------------------------------------------------------------------ Filter
def _cover(width: int, height: int) -> str:
    """Skaliert so, dass die Fläche ganz bedeckt ist, und schneidet mittig zu."""
    return (f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}")


def _center_crop(aspect_w: int, aspect_h: int) -> str:
    """Größter Ausschnitt mit Seitenverhältnis aspect_w:aspect_h aus der Bildmitte."""
    return (f"crop='min(iw,ih*{aspect_w}/{aspect_h})':'min(ih,iw*{aspect_h}/{aspect_w})'")


def _crop(rect: Rect) -> str:
    return f"crop={int(rect.w)}:{int(rect.h)}:{int(rect.x)}:{int(rect.y)}"


def video_filter(template: str, facecam: Rect | None, *, fps: int) -> str:
    """Filtergraph (``-filter_complex``) von ``[0:v]`` nach ``[base]`` (1080 × 1920)."""
    tail = f"fps={fps},setsar=1,format=yuv420p"
    if template == "zoom":
        return f"[0:v]{_center_crop(9, 16)},scale={OUT_W}:{OUT_H},{tail}[base]"
    if template == "unscharf":
        # Hintergrund klein rechnen, weichzeichnen, wieder vergrößern: spart viel Rechenzeit.
        return (f"[0:v]split=2[bgsrc][fgsrc];"
                f"[bgsrc]{_cover(270, 480)},boxblur=10:2,eq=brightness=-0.08,"
                f"scale={OUT_W}:{OUT_H}[bg];"
                f"[fgsrc]scale={OUT_W}:-2[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2,{tail}[base]")
    if facecam is None:
        raise LayoutError(missing_facecam_message(template))
    if template == "facecam-oben":
        game_h = OUT_H - TOP_CAM_H
        return (f"[0:v]split=2[camsrc][gamesrc];"
                f"[camsrc]{_crop(facecam)},{_cover(OUT_W, TOP_CAM_H)}[cam];"
                f"[gamesrc]{_center_crop(OUT_W, game_h)},scale={OUT_W}:{game_h}[game];"
                f"[cam][game]vstack=inputs=2,{tail}[base]")
    if template == "facecam-kreis":
        # Maske und Ring kommen als vorberechnete Bilder (Eingänge 1 und 2, siehe
        # ``circle_images``): geq pro Bild wäre etwa dreimal so langsam.
        ring = CIRCLE_D + 2 * CIRCLE_RING
        return (f"[0:v]split=2[camsrc][gamesrc];"
                f"[gamesrc]{_center_crop(9, 16)},scale={OUT_W}:{OUT_H}[game];"
                f"[camsrc]{_crop(facecam)},{_cover(CIRCLE_D, CIRCLE_D)},format=yuva420p[camraw];"
                f"[1:v]format=gray,scale={CIRCLE_D}:{CIRCLE_D}[mask];"
                f"[camraw][mask]alphamerge[cam];"
                f"[2:v]format=yuva420p,scale={ring}:{ring}[ring];"
                f"[game][ring]overlay={CIRCLE_X}:{CIRCLE_Y}:shortest=1[withring];"
                f"[withring][cam]overlay={CIRCLE_X + CIRCLE_RING}:{CIRCLE_Y + CIRCLE_RING}"
                f":shortest=1,{tail}[base]")
    raise LayoutError(f"Unbekannte Vorlage „{template}“. Möglich: {', '.join(TEMPLATES)}.")


CIRCLE_MASK = "kreis_maske.png"
CIRCLE_RING_IMAGE = "kreis_ring.png"


def circle_images() -> list[tuple[str, list[str]]]:
    """(Dateiname, FFmpeg-Befehl) für Maske und weißen Ring des Facecam-Kreises – einmal pro
    Clip berechnet, mit weicher Kante (1 px)."""
    def disk(size: int, radius: float) -> str:
        mid = (size - 1) / 2
        return f"255*clip({radius + 0.5}-hypot(X-{mid},Y-{mid}),0,1)"

    ring = CIRCLE_D + 2 * CIRCLE_RING
    base = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi"]
    return [
        (CIRCLE_MASK, [*base, "-i", f"color=c=black:s={CIRCLE_D}x{CIRCLE_D}:d=1",
                       "-vf", f"format=gray,geq=lum='{disk(CIRCLE_D, CIRCLE_D / 2)}'",
                       "-frames:v", "1", CIRCLE_MASK]),
        (CIRCLE_RING_IMAGE, [*base, "-i", f"color=c=white:s={ring}x{ring}:d=1",
                             "-vf", ("format=rgba,geq=r=255:g=255:b=255:"
                                     f"a='{disk(ring, ring / 2)}'"),
                             "-frames:v", "1", CIRCLE_RING_IMAGE]),
    ]


def hook_top(template: str) -> int:
    """Oberkante des Hooks: nie über der Facecam."""
    if template == "facecam-oben":
        return TOP_CAM_H + 40
    if template == "facecam-kreis":
        return CIRCLE_Y + CIRCLE_D + 2 * CIRCLE_RING + 40
    return 260


def missing_facecam_message(template: str) -> str:
    return (f"Die Vorlage „{template}“ braucht die Lage deiner Facecam: --layout-url (Link aus "
            "dem Layout-Baukasten) oder --facecam x,y,Breite,Höhe. Ohne Facecam passt die "
            "Vorlage „unscharf“ (Standard).")


AUDIO_FILTER = "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000"
"""Lautheit wie auf TikTok/YouTube üblich (−14 LUFS, Spitze −1,5 dBTP), einstufig."""
