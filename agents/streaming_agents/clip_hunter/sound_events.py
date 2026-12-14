"""Geräusche des Streamers: Lachen, Schreien, Jubeln und Keuchen direkt im Ton erkennen.

Whisper schreibt Sprache auf und erkennt Lachen fast nie (6 Lacher in 39 Stunden Ton,
Messung 10.12.2026). Darum hört hier ein Klassifikator für Geräusche (Audio-Events) auf den
Ton: ein kleines, auf AudioSet trainiertes Netz, das alle 40 ms für 447 Geräusch-Klassen
eine Wahrscheinlichkeit liefert. Es läuft lokal auf der CPU (Extra ``sounds``).

Modell: „CNN8-RNN“ (8 Faltungsschichten und ein GRU, etwa 6,4 Millionen Parameter), auf
AudioSet vortrainiert und auf AudioSet-strong (Labels mit genauen Zeiten) nachtrainiert, von
Xuenan Xu, veröffentlicht unter der Apache-Lizenz 2.0:
https://huggingface.co/wsntxxn/cnn8rnn-audioset-sed. Geladen werden nur die Gewichte (eine
``safetensors``-Datei in einer festen Revision); die Architektur ist unten nachgebaut, es wird
kein fremder Code aus dem Hub ausgeführt.

Ablauf:

1. :class:`SoundClassifier` dekodiert den Ton mit ffmpeg (32 kHz mono, so wurde das Modell
   trainiert) in Stücken von 60 s mit 2 s Rand und speichert pro Sekunde den höchsten Wert der
   wenigen Klassen, die hier zählen (:class:`SoundTrack`, als Datei wiederverwendbar).
2. :func:`sound_moments` wertet die Spur gegen den **eigenen Normalwert des VODs** aus und
   :func:`sound_marks` macht daraus Markierungen der Quelle ``sound``.
"""
import json
import math
import subprocess
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from statistics import median

from pydantic import BaseModel, Field

from .audio_signal import MediaError, check_media_path, require_ffmpeg
from .markers import Mark

SOUND_FORMAT = "sge-sounds"
MODEL_REPO = "wsntxxn/cnn8rnn-audioset-sed"
# Feste Revision: dieselben Gewichte bei jedem Download (Stand 30.12.2024).
MODEL_REVISION = "2b0f2977872018d2109e55c28b8453a2e07ed58e"
MODEL_NAME = "cnn8rnn-audioset-sed"
SAMPLE_RATE = 32000
STEP_SECONDS = 0.04  # Zeitauflösung des Modells
CHUNK_SECONDS = 60.0
CONTEXT_SECONDS = 2.0  # Rand links/rechts, damit das GRU an Stückgrenzen genug Ton hört

# Reaktionen des Streamers (Gruppen) und die AudioSet-Klassen dazu. Nicht dabei:
# „Baby laughter“ und „Children shouting“ (andere Stimmen, nicht der Streamer),
# „Crying, sobbing“, „Groan“, „Sigh“ (leise, kaum Clip-Momente), „Applause“ und „Crowd“
# (Publikum – meist Spiel- oder Videoton).
REACTION_GROUPS: dict[str, tuple[str, ...]] = {
    "laugh": ("Laughter", "Giggle", "Chuckle, chortle", "Belly laugh", "Snicker"),
    "scream": ("Screaming", "Yell", "Shout", "Battle cry"),
    "cheer": ("Cheering", "Whoop"),
    "gasp": ("Gasp",),
}
# Klassen, die zeigen, ob gerade jemand spricht, und Spiel-Sound, der Reaktionen vortäuscht.
SPEECH_CLASSES = ("Speech", "Male speech, man speaking", "Female speech, woman speaking",
                  "Narration, monologue", "Conversation")
GAME_CLASSES = ("Gunshot, gunfire", "Machine gun", "Explosion", "Artillery fire", "Fusillade",
                "Boom")
CROWD_CLASSES = ("Crowd", "Applause", "Hubbub, speech noise, speech babble")
CONTEXT_CLASSES = SPEECH_CLASSES + GAME_CLASSES + CROWD_CLASSES + ("Music",)
STORED_CLASSES: tuple[str, ...] = tuple(
    name for names in REACTION_GROUPS.values() for name in names) + CONTEXT_CLASSES

GROUP_WEIGHTS = {"laugh": 1.0, "scream": 1.0, "cheer": 1.0, "gasp": 1.0}
GROUP_LABELS = {
    "de": {"laugh": "Lachen", "scream": "Schreien/Rufen", "cheer": "Jubeln", "gasp": "Keuchen"},
    "en": {"laugh": "laughter", "scream": "screaming/shouting", "cheer": "cheering",
           "gasp": "gasp"},
}


class SoundError(RuntimeError):
    pass


class SoundTrack(BaseModel):
    """Pro Sekunde der höchste Wert (0–100 %) jeder gespeicherten Klasse."""

    format: str = SOUND_FORMAT
    model: str = Field(default=MODEL_NAME, max_length=60)
    step_seconds: float = Field(default=1.0, gt=0)
    duration_seconds: float = Field(default=0, ge=0)
    classes: dict[str, list[int]] = Field(default_factory=dict)

    def series(self, name: str) -> list[float]:
        return [value / 100 for value in self.classes.get(name, [])]

    @property
    def length(self) -> int:
        return max((len(values) for values in self.classes.values()), default=0)


class SoundMoment(BaseModel):
    second: float = Field(ge=0)
    score: float = Field(ge=0)
    strength: float = Field(ge=0, le=1)
    groups: list[str] = Field(default_factory=list, description="laugh, scream, cheer, gasp")
    top_class: str = Field(default="", max_length=60, description="Stärkste AudioSet-Klasse")
    probability: float = Field(default=0, ge=0, le=1)


# ---------------------------------------------------------------- Auswertung
def _rolling_mean(values: list[float], width: int) -> list[float]:
    """Mittelwert über ``width`` Sekunden (zentriert)."""
    if width <= 1 or not values:
        return list(values)
    half = width // 2
    prefix = [0.0]
    for value in values:
        prefix.append(prefix[-1] + value)
    result = []
    for index in range(len(values)):
        start, end = max(0, index - half), min(len(values), index - half + width)
        result.append((prefix[end] - prefix[start]) / (end - start))
    return result


def _quantile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    position = min(len(ordered) - 1, max(0, math.ceil(share * len(ordered)) - 1))
    return ordered[position]


def _near(values: list[float], radius: int) -> list[float]:
    """Höchster Wert innerhalb von ±``radius`` Sekunden."""
    if radius <= 0:
        return list(values)
    result = []
    for index in range(len(values)):
        result.append(max(values[max(0, index - radius):index + radius + 1], default=0.0))
    return result


def group_series(track: SoundTrack, *, speech_gate: float = 0.2, speech_radius: int = 3,
                 ) -> dict[str, tuple[list[float], list[str]]]:
    """Pro Reaktions-Gruppe und Sekunde: Wahrscheinlichkeit (0, wenn ausgeschlossen) und die
    stärkste Klasse. Ausgeschlossen werden Sekunden,

    - in deren Nähe (±``speech_radius`` s) niemand spricht – dann ist es kaum der Streamer
      (Intro-Musik, Pausenbild, reines Spiel), und
    - in denen Schüsse/Explosionen (bei Jubel auch Publikum/Applaus) wahrscheinlicher sind als
      die Reaktion selbst – dann hält das Modell vermutlich Spiel-Sound für eine Reaktion.
    """
    length = track.length
    if not length:
        return {}

    def column(name: str) -> list[float]:
        values = track.series(name)
        return values + [0.0] * (length - len(values))

    def best_of(names: Iterable[str]) -> list[float]:
        columns = [column(name) for name in names]
        return [max(values) for values in zip(*columns, strict=True)] if columns else [0.0] * length

    speech = _near(best_of(SPEECH_CLASSES), speech_radius)
    game = best_of(GAME_CLASSES)
    crowd = best_of(CROWD_CLASSES)
    result: dict[str, tuple[list[float], list[str]]] = {}
    for group, names in REACTION_GROUPS.items():
        columns = {name: column(name) for name in names}
        values: list[float] = []
        tops: list[str] = []
        for index in range(length):
            top = max(names, key=lambda name: columns[name][index])
            value = columns[top][index]
            rival = max(game[index], crowd[index]) if group == "cheer" else game[index]
            if speech[index] < speech_gate or value <= rival:
                value = 0.0
            values.append(value)
            tops.append(top)
        result[group] = (values, tops)
    return result


def sound_moments(track: SoundTrack, *, window: int = 3, quantile: float = 0.99,
                  floor: float = 0.2, min_gap: float = 20.0, speech_gate: float = 0.2,
                  groups: Iterable[str] | None = None) -> list[SoundMoment]:
    """Findet Momente, in denen der Streamer hörbar reagiert – gemessen am eigenen VOD.

    Pro Gruppe (Lachen, Schreien, Jubeln, Keuchen) wird der Mittelwert über ``window`` Sekunden
    gebildet (ein einzelner Ausschlag von 40 ms ist oft ein Irrtum des Modells). Ein Moment
    braucht mindestens den Wert ``floor`` **und** muss über dem ``quantile`` des eigenen VODs
    liegen (Standard: oberstes Prozent) – jeder Kanal ist anders laut und anders lustig.
    Die Stärke ist der Abstand zum Normalwert (Median) im Verhältnis zu diesem Quantil.
    """
    chosen_groups = set(groups) if groups is not None else set(REACTION_GROUPS)
    series = group_series(track, speech_gate=speech_gate)
    if not series:
        return []
    step = track.step_seconds
    events: dict[int, list[tuple[float, str, str, float]]] = {}
    for group, (values, tops) in series.items():
        if group not in chosen_groups:
            continue
        smooth = _rolling_mean(values, max(1, round(window / step)))
        normal = median(smooth)
        high = _quantile(smooth, quantile)
        spread = max(high - normal, 0.02)
        threshold = max(floor, high)
        for index, value in enumerate(smooth):
            # Mindestens 1 Prozentpunkt über dem Normalwert (gespeichert wird in ganzen
            # Prozent; kleinere Unterschiede sind Rundungsrauschen).
            if value >= threshold and value - normal >= 0.01:
                relative = (value - normal) / spread
                lo, hi = max(0, index - 1), min(len(values), index + 2)
                peak = max(range(lo, hi), key=lambda i: values[i])
                events.setdefault(index, []).append(
                    (relative * GROUP_WEIGHTS[group], group, tops[peak], values[peak]))
    if not events:
        return []
    scored = []
    for index, items in events.items():
        items.sort(key=lambda item: -item[0])
        # Mehrere Arten gleichzeitig (Lachen und Jubeln) verstärken sich leicht.
        score = items[0][0] + 0.25 * (len(items) - 1)
        scored.append((score, index * step, items))
    chosen: list[tuple[float, float, list]] = []
    for score, second, items in sorted(scored, key=lambda item: (-item[0], item[1])):
        if all(abs(second - other[1]) >= min_gap for other in chosen):
            chosen.append((score, second, items))
    moments = []
    for score, second, items in sorted(chosen, key=lambda item: item[1]):
        moments.append(SoundMoment(
            second=round(second, 1), score=round(score, 3),
            strength=round(1 - math.exp(-score / 2), 3),
            groups=[group for _, group, _, _ in items], top_class=items[0][2],
            probability=round(min(1.0, items[0][3]), 3)))
    return moments


def sound_marks(moments: Iterable[SoundMoment], language: str = "de") -> list[Mark]:
    """Geräusch-Momente als Markierungen der Quelle ``sound``."""
    labels = GROUP_LABELS["de" if language == "de" else "en"]
    marks = []
    for moment in moments:
        names = ", ".join(labels[group] for group in moment.groups)
        detail = (f" ({moment.top_class}, {round(moment.probability * 100)} %)"
                  if moment.top_class else "")
        marks.append(Mark(source="sound", kind="sound", at_seconds=moment.second,
                          strength=moment.strength, role="streamer",
                          description=(names + detail)[:140]))
    return marks


# ---------------------------------------------------------------- Speichern
def save_sounds(track: SoundTrack, path: str | Path) -> Path:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(track.model_dump_json() + "\n", encoding="utf-8")
    return target


def load_sounds(path: str | Path) -> SoundTrack:
    try:
        raw = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
        track = SoundTrack.model_validate(raw)
    except (OSError, ValueError) as exc:
        raise SoundError(f"{path} ist keine Geräusch-Datei des Clip Hunters.") from exc
    if track.format != SOUND_FORMAT:
        raise SoundError(f"{path} ist keine Geräusch-Datei des Clip Hunters.")
    return track


# ---------------------------------------------------------------- Modell
def build_model(torch, classes_num: int = 447):
    """Nachbau von ``Cnn8RnnSoundEventDetection`` (Apache-2.0, Xuenan Xu; Aufbau wie PANNs
    von Qiuqiang Kong). Gleiche Schichtnamen wie die Gewichte auf dem Hub."""
    nn = torch.nn
    functional = torch.nn.functional

    class ConvBlock(nn.Module):
        def __init__(self, in_channels: int, out_channels: int):
            super().__init__()
            self.conv1 = nn.Conv2d(in_channels, out_channels, 3, 1, 1, bias=False)
            self.conv2 = nn.Conv2d(out_channels, out_channels, 3, 1, 1, bias=False)
            self.bn1 = nn.BatchNorm2d(out_channels)
            self.bn2 = nn.BatchNorm2d(out_channels)

        def forward(self, x, pool_size):
            x = functional.relu_(self.bn1(self.conv1(x)))
            x = functional.relu_(self.bn2(self.conv2(x)))
            return (functional.avg_pool2d(x, kernel_size=pool_size)
                    + functional.max_pool2d(x, kernel_size=pool_size))

    class Cnn8Rnn(nn.Module):
        def __init__(self):
            super().__init__()
            self.bn0 = nn.BatchNorm2d(64)
            self.conv_block1 = ConvBlock(1, 64)
            self.conv_block2 = ConvBlock(64, 128)
            self.conv_block3 = ConvBlock(128, 256)
            self.conv_block4 = ConvBlock(256, 512)
            self.fc1 = nn.Linear(512, 512, bias=True)
            self.rnn = nn.GRU(512, 256, bidirectional=True, batch_first=True)
            self.fc_audioset = nn.Linear(512, classes_num, bias=True)

        def forward(self, logmel):
            """``logmel``: (Batch, Zeit, 64) → (Batch, Zeit/4, Klassen), Werte 0–1."""
            x = logmel.unsqueeze(1).transpose(1, 3)
            x = self.bn0(x).transpose(1, 3)
            x = self.conv_block1(x, (2, 2))
            x = self.conv_block2(x, (2, 2))
            x = self.conv_block3(x, (1, 2))
            x = self.conv_block4(x, (1, 2))
            x = torch.mean(x, dim=3).transpose(1, 2)
            x = functional.relu_(self.fc1(x))
            x, _ = self.rnn(x)
            return torch.sigmoid(self.fc_audioset(x)).clamp(1e-7, 1.0)

    return Cnn8Rnn()


def _hz_to_mel(freq: float) -> float:
    f_sp = 200.0 / 3
    if freq < 1000.0:
        return freq / f_sp
    return 1000.0 / f_sp + math.log(freq / 1000.0) / (math.log(6.4) / 27.0)


def _mel_to_hz(mel: float) -> float:
    f_sp = 200.0 / 3
    min_log_mel = 1000.0 / f_sp
    if mel < min_log_mel:
        return mel * f_sp
    return 1000.0 * math.exp(math.log(6.4) / 27.0 * (mel - min_log_mel))


def mel_filterbank(n_freqs: int = 513, sample_rate: int = SAMPLE_RATE, f_min: float = 50.0,
                   f_max: float = 14000.0, n_mels: int = 64) -> list[list[float]]:
    """Mel-Filter (Slaney-Skala und -Normierung) wie ``torchaudio.functional.melscale_fbanks``,
    ohne torchaudio. Ergebnis: ``n_freqs`` Zeilen × ``n_mels`` Spalten."""
    all_freqs = [sample_rate / 2 * index / (n_freqs - 1) for index in range(n_freqs)]
    m_min, m_max = _hz_to_mel(f_min), _hz_to_mel(f_max)
    f_pts = [_mel_to_hz(m_min + (m_max - m_min) * index / (n_mels + 1))
             for index in range(n_mels + 2)]
    bank = []
    for freq in all_freqs:
        row = []
        for mel in range(n_mels):
            lower, center, upper = f_pts[mel], f_pts[mel + 1], f_pts[mel + 2]
            down = (freq - lower) / (center - lower)
            up = (upper - freq) / (upper - center)
            row.append(max(0.0, min(down, up)) * 2.0 / (upper - lower))
        bank.append(row)
    return bank


class SoundClassifier:
    """Klassifiziert den Ton eines VODs (lokal, CPU). ``model`` und ``class_names`` lassen sich
    für Tests ersetzen: ``model(batch)`` bekommt Log-Mel-Spektrogramme (Batch, Zeit, 64) als
    torch-Tensor und liefert (Batch, Zeit/4, Klassen)."""

    def __init__(self, *, model=None, class_names: list[str] | None = None,
                 threads: int | None = None):
        try:
            import torch
        except ImportError as exc:
            raise SoundError("Für Geräusche wird torch benötigt: "
                             "pip install -e \".[sounds]\"") from exc
        self._torch = torch
        if threads:
            torch.set_num_threads(threads)
        if model is None:
            model, class_names = self._load_pretrained()
        if not class_names:
            raise SoundError("Die Klassen des Geräusch-Modells fehlen.")
        self._model = model
        self.class_names = list(class_names)
        missing = [name for name in STORED_CLASSES if name not in self.class_names]
        if missing:
            raise SoundError(f"Dem Geräusch-Modell fehlen Klassen: {', '.join(missing)}")
        self._indices = [self.class_names.index(name) for name in STORED_CLASSES]
        self._window = torch.hann_window(1024)
        self._mel = torch.tensor(mel_filterbank(), dtype=torch.float32)

    def _load_pretrained(self):
        torch = self._torch
        try:
            from huggingface_hub import hf_hub_download
            from safetensors.torch import load_file
        except ImportError as exc:
            raise SoundError("Für Geräusche werden huggingface_hub und safetensors benötigt: "
                             "pip install -e \".[sounds]\"") from exc
        try:
            weights = hf_hub_download(MODEL_REPO, "model.safetensors", revision=MODEL_REVISION)
            names = hf_hub_download(MODEL_REPO, "classes.txt", revision=MODEL_REVISION)
        except Exception as exc:  # Netzwerk- oder Hub-Fehler der Bibliothek
            raise SoundError("Das Geräusch-Modell konnte nicht von huggingface.co geladen "
                             "werden (beim ersten Mal wird es heruntergeladen, etwa 26 MB)."
                             ) from exc
        class_names = [line.strip() for line in
                       Path(names).read_text(encoding="utf-8").splitlines() if line.strip()]
        model = build_model(torch, len(class_names))
        state = {key: value for key, value in load_file(weights).items()
                 if not key.startswith("melspec_extractor.")}
        try:
            model.load_state_dict(state, strict=True)
        except RuntimeError as exc:
            raise SoundError("Die Gewichte des Geräusch-Modells passen nicht.") from exc
        model.eval()
        return model, class_names

    def logmel(self, samples):
        """Ton (32 kHz, Float) → Log-Mel (Zeit, 64), wie im Training des Modells."""
        torch = self._torch
        spec = torch.stft(samples, n_fft=1024, hop_length=320, win_length=1024,
                          window=self._window, center=True, pad_mode="reflect",
                          return_complex=True).abs().pow(2)
        mel = torch.matmul(spec.transpose(-1, -2), self._mel)
        return 10.0 * torch.log10(torch.clamp(mel, min=1e-10))

    def probabilities(self, samples) -> list[list[float]]:
        """Wahrscheinlichkeiten der gespeicherten Klassen alle 40 ms (Zeilen = Schritte)."""
        torch = self._torch
        with torch.inference_mode():
            tensor = torch.as_tensor(samples, dtype=torch.float32)
            output = self._model(self.logmel(tensor).unsqueeze(0))[0]
            return output[:, self._indices].tolist()

    def classify(self, chunks: Iterable[tuple[float, object]], duration: float,
                 progress: Callable[[str], None] | None = None) -> SoundTrack:
        """``chunks``: (Beginn des Stücks, Beginn und Ende des Kernbereichs, Ton als
        Float-Array 32 kHz) wie von :func:`decode_chunks`. Gewertet wird nur der Kernbereich,
        der Rand gibt dem GRU Zusammenhang. Ergebnis: pro Sekunde der höchste Wert je Klasse."""
        seconds = max(1, math.ceil(duration))
        columns = [[0] * seconds for _ in STORED_CLASSES]
        total = max(1, math.ceil(duration / CHUNK_SECONDS))
        for number, (chunk_start, core_start, core_end, samples) in enumerate(chunks, start=1):
            if progress and (number == 1 or number % 10 == 0 or number == total):
                progress(f"Geräusche: {round(core_start / 60)} von {round(duration / 60)} min …")
            for step, row in enumerate(self.probabilities(samples)):
                second = chunk_start + (step + 0.5) * STEP_SECONDS
                if not core_start <= second < core_end:
                    continue
                index = int(second)
                if index >= seconds:
                    break
                for column, value in zip(columns, row, strict=True):
                    percent = round(value * 100)
                    column[index] = max(column[index], percent)
        return SoundTrack(duration_seconds=round(duration, 1),
                          classes=dict(zip(STORED_CLASSES, columns, strict=True)))


def decode_chunks(recording: str | Path, *, start: float = 0.0, end: float | None = None,
                  popen: Callable[..., subprocess.Popen] = subprocess.Popen
                  ) -> Iterator[tuple[float, object]]:
    """Dekodiert den Ton mit ffmpeg (32 kHz mono) und liefert Stücke von 60 s mit 2 s Rand
    links und rechts: (Beginn des Stücks, Beginn und Ende des Kernbereichs, Float-Array),
    alle Zeiten in Sekunden ab VOD-Beginn."""
    import numpy as np

    require_ffmpeg()
    source = check_media_path(recording)
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
               "-ss", f"{start:.2f}", "-protocol_whitelist", "file,pipe", "-i", str(source)]
    if end is not None:
        command += ["-t", f"{max(0.5, end - start):.2f}"]
    command += ["-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"]
    process = popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    step = int(CHUNK_SECONDS * SAMPLE_RATE)
    context = int(CONTEXT_SECONDS * SAMPLE_RATE)
    buffer = np.zeros(0, dtype=np.float32)
    offset = 0  # Sample-Position von buffer[0] (ab ``start``)
    position = 0  # nächster zu liefernder Kernbereich (Sample)
    try:
        while True:
            raw = process.stdout.read(step * 2)
            if raw:
                buffer = np.concatenate(
                    [buffer, np.frombuffer(raw[:len(raw) // 2 * 2], dtype="<i2")
                     .astype(np.float32) / 32768.0])
            finished = not raw
            while (offset + len(buffer) >= position + step + context) or (
                    finished and offset + len(buffer) > position):
                left = max(0, position - context)
                right = min(offset + len(buffer), position + step + context)
                core_end = min(offset + len(buffer), position + step)
                yield (start + left / SAMPLE_RATE, start + position / SAMPLE_RATE,
                       start + core_end / SAMPLE_RATE, buffer[left - offset:right - offset])
                position += step
                drop = max(0, position - context - offset)
                buffer = buffer[drop:]
                offset += drop
            if finished:
                break
    finally:
        process.stdout.close()
        code = process.wait()
    if code not in (0, None):
        raise MediaError("Ton für die Geräusche konnte nicht gelesen werden.")
