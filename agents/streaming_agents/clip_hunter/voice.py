"""Stimme des Streamers: Reaktionen im eigenen Ton finden (Strategie „Hybrid“, Teil 2).

Die Idee: Was niemand markiert hat, verrät oft die Stimme des Streamers – Lachen, Ausrufe
(„oh mein Gott“, „no way“, „let's go“), Flüche, Wiederholungen („nein nein nein“) und
plötzlich schnelles oder lautes Sprechen. Lautstärke zählt dabei nur *innerhalb* der
Sprachabschnitte (laut Whisper), damit Explosionen und Musik im Spiel nicht mitzählen.

Alles läuft lokal und kostenlos mit faster-whisper (Extra ``whisper``). Lange VODs brauchen
Zeit: Mit dem Modell „small“ auf einer normalen CPU grob die halbe bis ganze Laufzeit des
VODs. Darum werden standardmäßig nur die *relevanten Abschnitte* transkribiert (rund um
Markierungen und Chat-/Audio-Kandidaten); ``--voice-scope all`` nimmt das ganze VOD in
Stücken von 10 Minuten. Das Transkript lässt sich speichern und wiederverwenden.
"""
import inspect
import json
import re
import tempfile
from collections.abc import Callable, Iterable
from math import exp
from pathlib import Path
from statistics import median
from subprocess import CalledProcessError, TimeoutExpired, run

from pydantic import BaseModel, Field

from .audio_signal import MediaError, check_media_path, require_ffmpeg
from .markers import Mark

TRANSCRIPT_FORMAT = "sge-transcript"
CHUNK_SECONDS = 600


class Word(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str = Field(max_length=200)


class SpeechSegment(BaseModel):
    """Ein Sprachabschnitt. Zeiten in Sekunden ab VOD-Beginn."""

    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str = Field(default="", max_length=2000)
    words: list[Word] = Field(default_factory=list)
    no_speech_prob: float = Field(default=0, ge=0, le=1)


class Transcript(BaseModel):
    format: str = TRANSCRIPT_FORMAT
    model: str = Field(default="", max_length=40)
    language: str | None = Field(default=None, max_length=10)
    covered: list[tuple[float, float]] = Field(
        default_factory=list, description="Transkribierte Abschnitte (Sekunden ab VOD-Beginn)")
    segments: list[SpeechSegment] = Field(default_factory=list)

    def window(self, start: float, end: float) -> list[SpeechSegment]:
        return [seg for seg in self.segments if seg.end > start and seg.start < end]


class VoiceMoment(BaseModel):
    second: float = Field(ge=0)
    score: float = Field(ge=0)
    strength: float = Field(ge=0, le=1)
    cues: list[str] = Field(default_factory=list)
    excerpt: str = Field(default="", max_length=120)


# ---------------------------------------------------------------- Erkennung der Reaktionen
_LAUGH_TAG = re.compile(
    r"[\[(]\s*(laugh\w*|lach\w*|lacht|kicher\w*|chuckl\w*|gigg\w*)\s*[\])]", re.IGNORECASE)
_LAUGH_WORD = re.compile(r"^(?:ha){2,}h?$|^(?:he){2,}h?$|^(?:hi){3,}$|^a?haha\w*$|^lol+$|"
                         r"^lmao+$|^xd+$", re.IGNORECASE)
_PHRASES = [
    # Schock / Unglaube
    "oh mein gott", "oh my god", "oh my gosh", "no way", "what the", "wie bitte",
    "was zur hölle", "are you kidding", "are you serious", "das gibt's nicht",
    "das gibts nicht", "nicht dein ernst", "oh nein", "oh no", "wait what", "warte was",
    "holy", "ach du scheiße", "ach du heilige",
    # Hype / Jubel
    "let's go", "lets go", "los geht's", "jawoll", "yes yes", "ja ja ja", "sheesh",
    "insane", "unreal", "unglaublich", "oh yeah", "oh ja", "was für ein",
    "what a",
    # Fail / Frust
    "nein nein nein", "no no no", "ach komm", "come on", "wie kann man", "how did",
    "das kann nicht sein", "das kann doch nicht",
]
# Kurze Ausrufe zählen wenig (Alltagswörter wie „was“, „ja“, „oh“ bewusst nicht).
_SINGLE_EXCLAIM = {"what", "nein", "wow", "omg", "bruh", "alter", "digga", "hä", "huh",
                   "boah", "junge", "dude", "yo"}
_SWEARS = {
    "fuck", "fucking", "fucked", "shit", "damn", "dammit", "bullshit", "wtf", "crap", "hell",
    "scheiße", "scheisse", "scheiß", "scheiss", "verdammt", "verdammte", "mist", "kacke",
    "fick", "ficken", "bitch", "motherfucker", "arschloch", "hurensohn", "hölle",
}
_HALLUCINATIONS = re.compile(
    r"(thanks? for watching|thank you for watching|untertitel (im auftrag|von)|"
    r"subtitles by|amara\.org|vielen dank fürs zuschauen|bis zum nächsten mal|"
    r"please subscribe|abonniert)", re.IGNORECASE)
_ELONGATED = re.compile(r"([a-zäöüß])\1{2,}", re.IGNORECASE)
_WORD = re.compile(r"[\wäöüß']+", re.IGNORECASE)

CUE_WEIGHTS = {"laugh": 2.0, "phrase": 1.5, "repeat": 1.5, "swear": 1.0, "exclaim": 0.6,
               "elongated": 1.0, "fast": 1.0, "loud": 1.5}
CUE_LABELS = {
    "de": {"laugh": "Lachen", "phrase": "Ausruf", "repeat": "Wiederholung", "swear": "Fluch",
           "exclaim": "kurzer Ausruf", "elongated": "langgezogen", "fast": "schnelles Sprechen",
           "loud": "laut gesprochen"},
    "en": {"laugh": "laughter", "phrase": "exclamation", "repeat": "repetition",
           "swear": "swearing", "exclaim": "short exclamation", "elongated": "drawn-out",
           "fast": "fast speech", "loud": "loud speech"},
}


def _norm(text: str) -> str:
    return " ".join(_WORD.findall(_ELONGATED.sub(r"\1", text.casefold().replace("’", "'"))))


def _collapse(word: str) -> str:
    return _ELONGATED.sub(r"\1", word)


def is_hallucination(segment: SpeechSegment) -> bool:
    """Von Whisper in Stille erfundene Sätze („Thanks for watching“, „Untertitel im Auftrag
    …“) oder Abschnitte, die laut Whisper wahrscheinlich keine Sprache sind."""
    return bool(_HALLUCINATIONS.search(segment.text)) or segment.no_speech_prob > 0.6


def segment_cues(segment: SpeechSegment) -> list[tuple[float, str]]:
    """Reaktionen in einem Abschnitt als (Sekunde, Art). Ohne Wortzeiten zählt die Mitte."""
    text = segment.text
    if is_hallucination(segment):
        return []
    middle = (segment.start + segment.end) / 2
    words = segment.words or [Word(start=middle, end=middle, text=part)
                              for part in text.split()]
    cues: list[tuple[float, str]] = []
    cues += [(middle, "laugh") for _ in _LAUGH_TAG.finditer(text)]
    tokens = []
    for word in words:
        for token in _WORD.findall(word.text.casefold()):
            tokens.append((word.start, token))
    previous: list[str] = []
    for second, token in tokens:
        plain = _collapse(token)
        if _LAUGH_WORD.match(plain) or _LAUGH_WORD.match(token):
            cues.append((second, "laugh"))
        elif plain in _SWEARS or token in _SWEARS:
            cues.append((second, "swear"))
        elif plain in _SINGLE_EXCLAIM:
            cues.append((second, "exclaim"))
        if _ELONGATED.search(token) and len(token) >= 4:
            cues.append((second, "elongated"))
        if len(previous) >= 2 and previous[-1] == plain and previous[-2] == plain \
                and len(plain) >= 2:
            cues.append((second, "repeat"))
        previous.append(plain)
    normalized = " " + _norm(text) + " "
    for phrase in _PHRASES:
        if " " + phrase + " " in normalized:
            cues.append((_phrase_time(words, phrase, middle), "phrase"))
    return cues


def _phrase_time(words: list[Word], phrase: str, default: float) -> float:
    first = phrase.split()[0]
    for word in words:
        if _norm(word.text) == first:
            return word.start
    return default


def _speech_rates(segments: list[SpeechSegment]) -> list[tuple[float, float]]:
    """(Mitte, Wörter pro Sekunde) je Abschnitt mit mindestens 3 Wörtern."""
    rates = []
    for segment in segments:
        count = len(segment.words) or len(segment.text.split())
        length = segment.end - segment.start
        if count >= 3 and length >= 1:
            rates.append(((segment.start + segment.end) / 2, count / length))
    return rates


def _speech_loudness(segments: list[SpeechSegment], levels: list[tuple[float, float]],
                     ) -> list[tuple[float, float]]:
    """(Mitte, mittlere Lautstärke in dB) nur in Sprachabschnitten."""
    if not levels:
        return []
    result = []
    index = 0
    ordered = sorted(levels)
    for segment in sorted(segments, key=lambda item: item.start):
        while index < len(ordered) and ordered[index][0] < segment.start:
            index += 1
        values = []
        probe = index
        while probe < len(ordered) and ordered[probe][0] <= segment.end:
            values.append(ordered[probe][1])
            probe += 1
        if values:
            result.append(((segment.start + segment.end) / 2, sum(values) / len(values)))
    return result


def voice_moments(transcript: Transcript, levels: list[tuple[float, float]] | None = None, *,
                  window: float = 8.0, min_gap: float = 20.0, min_score: float = 2.0,
                  language: str = "de") -> list[VoiceMoment]:
    """Findet Momente, in denen die Stimme deutlich reagiert. Ohne Kappung: stetige Stärke."""
    segments = [seg for seg in transcript.segments if seg.end > seg.start]
    events: list[tuple[float, str, float]] = []
    for segment in segments:
        events += [(second, cue, CUE_WEIGHTS[cue]) for second, cue in segment_cues(segment)]

    rates = _speech_rates(segments)
    if len(rates) >= 5:
        normal = median(rate for _, rate in rates)
        for second, rate in rates:
            if normal > 0 and rate >= 1.6 * normal:
                events.append((second, "fast", CUE_WEIGHTS["fast"] * min(2.0, rate / normal - 0.6)))
    loudness = _speech_loudness(segments, levels or [])
    if len(loudness) >= 5:
        normal = median(level for _, level in loudness)
        for second, level in loudness:
            excess = level - normal
            if excess >= 6:
                events.append((second, "loud", CUE_WEIGHTS["loud"] * min(2.0, excess / 6)))
    if not events:
        return []

    events.sort()
    candidates = []
    start_index = 0
    for end_index, (second, _, _) in enumerate(events):
        while events[start_index][0] < second - window:
            start_index += 1
        group = events[start_index:end_index + 1]
        kinds = {cue for _, cue, _ in group}
        # Ein einzelnes kurzes „what“ ist noch keine Reaktion; mehrere Arten verstärken sich.
        score = sum(weight for _, _, weight in group) * (1 + 0.15 * (len(kinds) - 1))
        if score >= min_score:
            ordered = sorted(kinds, key=lambda cue: (-CUE_WEIGHTS[cue], cue))
            candidates.append((score, group[0][0], second, ordered))

    chosen: list[tuple[float, float, float, list[str]]] = []
    for score, first, last, kinds in sorted(candidates, key=lambda item: (-item[0], item[1])):
        if all(abs(first - other[1]) >= min_gap for other in chosen):
            chosen.append((score, first, last, kinds))
    moments = []
    for score, first, last, kinds in sorted(chosen, key=lambda item: item[1]):
        excerpt = " ".join(seg.text.strip() for seg in transcript.window(first - 1, last + 1))
        moments.append(VoiceMoment(second=round(first, 1), score=round(score, 2),
                                   strength=round(1 - exp(-score / 4), 3), cues=kinds,
                                   excerpt=excerpt[:120]))
    return moments


def voice_marks(moments: Iterable[VoiceMoment], language: str = "de") -> list[Mark]:
    """Stimm-Momente als Markierungen der Quelle ``voice`` (Rang nach Chat-Markierungen)."""
    labels = CUE_LABELS["de" if language == "de" else "en"]
    return [Mark(source="voice", kind="voice", at_seconds=moment.second,
                 strength=moment.strength, role="streamer",
                 description=(", ".join(labels[cue] for cue in moment.cues)
                              + (f": „{moment.excerpt}“" if moment.excerpt else ""))[:140])
            for moment in moments]


# ---------------------------------------------------------------- Transkription
def plan_sections(duration: float, focus: Iterable[float] | None = None, *,
                  margin: float = 60.0, chunk: float = CHUNK_SECONDS) -> list[tuple[float, float]]:
    """Welche Abschnitte transkribiert werden: um die Zeitpunkte in ``focus`` (± ``margin``)
    oder – ohne ``focus`` – das ganze VOD in Stücken."""
    if focus is None:
        sections = []
        start = 0.0
        while start < duration:
            sections.append((start, min(duration, start + chunk)))
            start += chunk
        return sections
    spans = sorted((max(0.0, second - margin), min(duration, second + margin))
                   for second in focus)
    merged: list[tuple[float, float]] = []
    for start, end in spans:
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    result = []
    for start, end in merged:
        while end - start > chunk:
            result.append((start, start + chunk))
            start += chunk
        result.append((start, end))
    return result


class VoiceError(RuntimeError):
    pass


class WhisperWords:
    """Transkribiert Abschnitte mit Wortzeiten (faster-whisper, lokal, kostenlos)."""

    def __init__(self, model_size: str = "small", language: str | None = None,
                 runner: Callable[..., object] = run, model=None):
        self.model_size = model_size
        self.language = language
        self._runner = runner
        if model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise VoiceError("Für die Stimme wird faster-whisper benötigt: "
                                 "pip install -e \".[whisper]\"") from exc
            try:
                model = WhisperModel(model_size, device="auto", compute_type="int8")
            except Exception as exc:  # Download- oder Hardware-Fehler der Bibliothek
                raise VoiceError(f"Whisper-Modell „{model_size}“ konnte nicht geladen "
                                 "werden (beim ersten Mal wird es heruntergeladen).") from exc
        self._model = model

    def hint_options(self, words: Iterable[str] | None) -> dict[str, str]:
        """Eigene Wortliste (Kanalname, Spielbegriffe) als Erkennungshilfe.

        faster-whisper ab 1.0.2 kennt ``hotwords`` (Hinweise für jedes Fenster, ohne den Stil
        des ersten Satzes vorzugeben); ältere Versionen nur ``initial_prompt``. Was die
        installierte Version kann, steht in ihrer Signatur.
        """
        hint = ", ".join(word.strip() for word in (words or []) if word.strip())[:600]
        if not hint:
            return {}
        try:
            parameters = inspect.signature(self._model.transcribe).parameters
        except (TypeError, ValueError):
            return {}
        if "hotwords" in parameters:
            return {"hotwords": hint}
        if "initial_prompt" in parameters:
            return {"initial_prompt": hint}
        return {}

    def transcribe(self, recording: str | Path, sections: list[tuple[float, float]],
                   progress: Callable[[str], None] | None = None,
                   hint_words: Iterable[str] | None = None) -> Transcript:
        require_ffmpeg()
        options = self.hint_options(hint_words)
        source = check_media_path(recording)
        segments: list[SpeechSegment] = []
        language = self.language
        with tempfile.TemporaryDirectory(prefix="sge-voice-") as folder:
            for number, (start, end) in enumerate(sections, start=1):
                if progress:
                    progress(f"Stimme: Abschnitt {number}/{len(sections)} "
                             f"({round(start / 60)}–{round(end / 60)} min) …")
                wav = Path(folder) / f"part{number}.wav"
                command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                           "-ss", f"{start:.2f}", "-protocol_whitelist", "file,pipe",
                           "-i", str(source), "-t", f"{max(0.5, end - start):.2f}", "-vn",
                           "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)]
                try:
                    self._runner(command, check=True, capture_output=True, timeout=900)
                except (CalledProcessError, TimeoutExpired) as exc:
                    raise MediaError("Tonausschnitt für die Stimme fehlgeschlagen.") from exc
                try:
                    parts, info = self._model.transcribe(
                        str(wav), word_timestamps=True, vad_filter=True, language=language,
                        **options)
                    parts = list(parts)
                except Exception as exc:  # Fehler innerhalb der Bibliothek
                    raise VoiceError("Die Transkription ist fehlgeschlagen.") from exc
                language = language or getattr(info, "language", None)
                for part in parts:
                    text = (part.text or "").strip()
                    if not text:
                        continue
                    words = [Word(start=round(start + w.start, 2), end=round(start + w.end, 2),
                                  text=str(w.word).strip()[:200])
                             for w in (part.words or []) if w.end >= w.start]
                    segments.append(SpeechSegment(
                        start=round(start + part.start, 2), end=round(start + part.end, 2),
                        text=text[:2000], words=words,
                        no_speech_prob=min(1.0, max(0.0, float(
                            getattr(part, "no_speech_prob", 0) or 0)))))
        return Transcript(model=self.model_size, language=language, covered=sections,
                          segments=sorted(segments, key=lambda seg: seg.start))


def save_transcript(transcript: Transcript, path: str | Path) -> Path:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(transcript.model_dump_json(indent=1) + "\n", encoding="utf-8")
    return target


def load_transcript(path: str | Path) -> Transcript:
    try:
        raw = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
        transcript = Transcript.model_validate(raw)
    except (OSError, ValueError) as exc:
        raise VoiceError(f"{path} ist kein Transkript des Clip Hunters.") from exc
    if transcript.format != TRANSCRIPT_FORMAT:
        raise VoiceError(f"{path} ist kein Transkript des Clip Hunters.")
    return transcript


class StoredTranscript:
    """Liefert der KI-Stufe die Abschnitte aus einem fertigen Transkript – ohne erneutes
    Transkribieren (Schnittstelle wie ``ai_stage.Transcriber``)."""

    needs_recording = False

    def __init__(self, transcript: Transcript):
        self._transcript = transcript

    def transcribe(self, recording, start: float, end: float):
        from .ai_stage import TranscriptSegment

        return [TranscriptSegment(round(max(0.0, seg.start - start), 1),
                                  round(max(0.0, seg.end - start), 1), seg.text)
                for seg in self._transcript.window(start, end)]
