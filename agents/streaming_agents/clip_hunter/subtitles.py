"""Untertitel im TikTok-Stil: 2–4 Wörter gleichzeitig, das gesprochene Wort farbig.

Eingabe sind Wortzeiten aus Whisper (``voice.Transcript``), Ausgabe eine ASS-Datei (zum
Einbrennen mit FFmpeg/libass) und eine SRT-Datei (zum Korrigieren in jedem Editor oder in
CapCut). Nach einer Korrektur rechnet ``make-clips --rerender`` den Clip neu.

Schrift: Anton (SIL Open Font License 1.1) aus ``fonts/anton`` des Repos, unverändert; libass
lädt sie über ``fontsdir``. Ist sie nicht da, nimmt libass eine fette Systemschrift.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .voice import Transcript, is_hallucination

# ---------------------------------------------------------------- sichere Fläche
# Erfahrungswerte für 1080 × 1920 (TikTok, YouTube Shorts, Instagram Reels; keine offizielle
# Pixelangabe geprüft): Unten liegen Kanalname, Beschreibung, Musikzeile bzw. Shorts-Titel
# (grob das untere Drittel), rechts die Spalte mit Like/Kommentar/Teilen (etwa 120–160 px),
# oben die Reiter „Folge ich“/„Für dich“ (etwa 150–200 px). Darum stehen Untertitel im
# unteren Mittelfeld (Unterkante bei y = 1920 − 640 = 1280) und halten rechts mehr Abstand.
SAFE_BOTTOM = 640
SAFE_RIGHT = 190
SAFE_LEFT = 90
SAFE_TOP = 260
FONT_NAME = "Anton"
FONT_SIZE = 108
HOOK_FONT_SIZE = 76
OUTLINE = 7
HOOK_SECONDS = 2.6

MIN_WORDS, MAX_WORDS = 2, 4
MAX_GROUP_CHARS = 18      # passt in Anton bei 108 px meist in eine Zeile (800 px Breite)
PAUSE_SECONDS = 0.6       # längere Pause beginnt eine neue Gruppe
HOLD_SECONDS = 0.5        # so lange bleibt die letzte Gruppe nach dem letzten Wort stehen

COLORS = {"gelb": "#FFD700", "yellow": "#FFD700", "grün": "#39FF14", "gruen": "#39FF14",
          "green": "#39FF14", "pink": "#FF4FD8", "cyan": "#00E5FF", "orange": "#FF8A00",
          "rot": "#FF3B3B", "red": "#FF3B3B", "lila": "#B18CFF", "purple": "#B18CFF",
          "weiß": "#FFFFFF", "white": "#FFFFFF"}
DEFAULT_COLOR = "gelb"


class SubtitleError(ValueError):
    pass


@dataclass(frozen=True)
class ClipWord:
    """Ein Wort mit Zeiten in Sekunden ab Clip-Beginn."""

    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    words: tuple[ClipWord, ...]

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)


def parse_color(value: str | None) -> str:
    """Farbname (gelb, grün, pink …) oder #RRGGBB → „#RRGGBB“."""
    text = (value or DEFAULT_COLOR).strip()
    if text.casefold() in COLORS:
        return COLORS[text.casefold()]
    if re.fullmatch(r"#?[0-9a-fA-F]{6}", text):
        return "#" + text.lstrip("#").upper()
    raise SubtitleError(f"Unbekannte Farbe „{text}“. Möglich: {', '.join(sorted(set(COLORS)))} "
                        "oder #RRGGBB.")


def ass_color(hex_color: str, alpha: int = 0) -> str:
    """#RRGGBB → &HAABBGGRR (ASS speichert Blau-Grün-Rot)."""
    value = hex_color.lstrip("#")
    return f"&H{alpha:02X}{value[4:6]}{value[2:4]}{value[0:2]}".upper()


# ---------------------------------------------------------------- Wörter aus dem Transkript
_STRIP = re.compile(r"^[\s\"'„“”‚‘’«»()\[\]{}<>*_~-]+|[\s\"'„“”‚‘’«»()\[\]{}<>*_~,;:-]+$")


def clean_word(text: str) -> str:
    return _STRIP.sub("", (text or "").replace("\n", " ")).strip()[:40]


def clip_words(transcript: Transcript | None, start: float, end: float) -> list[ClipWord]:
    """Wörter im Clip (Zeiten ab Clip-Beginn), ohne erfundene Sätze aus Stille."""
    if transcript is None:
        return []
    words: list[ClipWord] = []
    for segment in transcript.window(start, end):
        if is_hallucination(segment):
            continue
        for word in segment.words:
            text = clean_word(word.text)
            if not text or word.end < start or word.start > end:
                continue
            words.append(ClipWord(start=round(max(0.0, word.start - start), 2),
                                  end=round(max(0.0, min(end, word.end) - start), 2), text=text))
    words.sort(key=lambda item: item.start)
    return words


# ---------------------------------------------------------------- Gruppen
def _ends_sentence(word: ClipWord) -> bool:
    return word.text[-1:] in {".", "!", "?", "…"}


def group_words(words: list[ClipWord]) -> list[Cue]:
    """2–4 Wörter pro Einblendung. Neue Gruppe bei 4 Wörtern, zu vielen Zeichen, nach einer
    Pause oder einem Satzende (sobald die Gruppe mindestens 2 Wörter hat). Ein einzelnes
    Wort bleibt nur allein, wenn davor und danach Pausen liegen (z. B. ein Ausruf)."""
    groups: list[list[ClipWord]] = []
    current: list[ClipWord] = []
    for word in words:
        if current:
            gap = word.start - current[-1].end
            chars = len(" ".join(item.text for item in current)) + 1 + len(word.text)
            full = len(current) >= MAX_WORDS or chars > MAX_GROUP_CHARS
            pause = gap > PAUSE_SECONDS or _ends_sentence(current[-1])
            if full or (pause and len(current) >= MIN_WORDS) or gap > 2 * PAUSE_SECONDS:
                groups.append(current)
                current = []
        current.append(word)
    if current:
        groups.append(current)
    # Einzelwort ans Ende der vorigen Gruppe hängen, wenn es dicht folgt und Platz ist.
    merged: list[list[ClipWord]] = []
    for group in groups:
        if (len(group) == 1 and merged and len(merged[-1]) < MAX_WORDS
                and group[0].start - merged[-1][-1].end <= PAUSE_SECONDS
                and len(" ".join(w.text for w in merged[-1] + group)) <= MAX_GROUP_CHARS + 4):
            merged[-1] = merged[-1] + group
        else:
            merged.append(group)
    cues: list[Cue] = []
    for index, group in enumerate(merged):
        following = merged[index + 1][0].start if index + 1 < len(merged) else None
        end = group[-1].end + HOLD_SECONDS
        if following is not None:
            end = min(end, following)
            if following - end < 0.25:      # kurze Lücken schließen (kein Flackern)
                end = following
        cues.append(Cue(start=group[0].start, end=round(max(end, group[-1].end), 2),
                        words=tuple(group)))
    return cues


# ---------------------------------------------------------------- ASS
def _ass_time(seconds: float) -> str:
    centis = max(0, round(seconds * 100))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, cs = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def ass_text(text: str) -> str:
    """Text sicher für ASS: keine Steuerblöcke ({ }), keine Backslash-Befehle."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", text).replace("\\", "/")
    return cleaned.replace("{", "(").replace("}", ")").strip()


def _display(text: str) -> str:
    return ass_text(text).upper()


def ass_header(color: str) -> str:
    white, black = ass_color("#FFFFFF"), ass_color("#000000")
    shadow = ass_color("#000000", 0x60)
    box = ass_color("#000000", 0x30)
    fields = ("Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
              "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
              "Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, "
              "Encoding")
    return "\n".join([
        "[Script Info]",
        "; Streaming Growth Engine – Clip Hunter make-clips",
        f"; Hervorhebung: {color}",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: TV.709",
        "",
        "[V4+ Styles]",
        f"Format: {fields}",
        (f"Style: Wort,{FONT_NAME},{FONT_SIZE},{white},{white},{black},{shadow},0,0,0,0,100,"
         f"100,2,0,1,{OUTLINE},3,2,{SAFE_LEFT},{SAFE_RIGHT},{SAFE_BOTTOM},1"),
        (f"Style: Hook,{FONT_NAME},{HOOK_FONT_SIZE},{white},{white},{box},{box},0,0,0,0,100,"
         f"100,1,0,3,18,0,8,{SAFE_LEFT},{SAFE_RIGHT},{SAFE_TOP},1"),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])


def cue_events(cue: Cue, color: str) -> list[str]:
    """Ein Ereignis pro Wort: Die ganze Gruppe steht, das gesprochene Wort ist farbig."""
    highlight = ass_color(color)
    events = []
    for index, word in enumerate(cue.words):
        start = cue.start if index == 0 else word.start
        end = cue.words[index + 1].start if index + 1 < len(cue.words) else cue.end
        if end <= start:
            end = start + 0.05
        parts = []
        for position, other in enumerate(cue.words):
            text = _display(other.text)
            parts.append(f"{{\\1c{highlight}&}}{text}{{\\1c&H00FFFFFF&}}" if position == index
                         else text)
        events.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Wort,,0,0,0,,"
                      + " ".join(parts))
    return events


def hook_event(hook: str, duration: float, top: int = SAFE_TOP) -> str:
    end = min(HOOK_SECONDS, max(0.5, duration))
    return (f"Dialogue: 1,{_ass_time(0)},{_ass_time(end)},Hook,,0,0,{max(SAFE_TOP, top)},,"
            f"{{\\fad(120,250)}}{ass_text(hook)}")


def render_ass(cues: list[Cue], color: str, *, hook: str | None = None,
               duration: float = 0.0, hook_top: int = SAFE_TOP) -> str:
    lines = [ass_header(color)]
    if hook:
        lines.append(hook_event(hook, duration, hook_top))
    for cue in cues:
        lines += cue_events(cue, color)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- SRT
def _srt_time(seconds: float) -> str:
    millis = max(0, round(seconds * 1000))
    hours, rest = divmod(millis, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, ms = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def render_srt(cues: list[Cue]) -> str:
    blocks = [f"{index}\n{_srt_time(cue.start)} --> {_srt_time(cue.end)}\n{cue.text}"
              for index, cue in enumerate(cues, start=1)]
    return "\n\n".join(blocks) + ("\n" if blocks else "")


_SRT_TIME = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})")


def _parse_srt_time(text: str) -> float:
    match = _SRT_TIME.fullmatch(text.strip())
    if not match:
        raise SubtitleError(f"Zeitangabe „{text.strip()}“ in der SRT-Datei ist ungültig.")
    hours, minutes, seconds, millis = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis.ljust(3, "0")) / 1000


def parse_srt(text: str) -> list[Cue]:
    """Liest eine (korrigierte) SRT-Datei. Wortzeiten verteilt es gleichmäßig nach Länge der
    Wörter auf die Einblendung – die SRT kennt keine Zeiten pro Wort."""
    cues: list[Cue] = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\ufeff", "").strip()):
        lines = [line for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            raise SubtitleError("In der SRT-Datei fehlt bei einem Block die Zeile „… --> …“.")
        left, _, right = lines[timing_index].partition("-->")
        start, end = _parse_srt_time(left), _parse_srt_time(right.split()[0] if right.split()
                                                             else "")
        if end <= start:
            raise SubtitleError(f"Ein Untertitel endet vor seinem Beginn ({lines[timing_index]}).")
        tokens = " ".join(lines[timing_index + 1:]).split()
        words = [token for token in (clean_word(item) for item in tokens) if token]
        if not words:
            continue
        weights = [max(1, len(word)) for word in words]
        total, position, timed = sum(weights), start, []
        for word, weight in zip(words, weights):
            length = (end - start) * weight / total
            timed.append(ClipWord(start=round(position, 2), end=round(position + length, 2),
                                  text=word))
            position += length
        cues.append(Cue(start=round(start, 2), end=round(end, 2), words=tuple(timed)))
    cues.sort(key=lambda cue: cue.start)
    return cues


def write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")
