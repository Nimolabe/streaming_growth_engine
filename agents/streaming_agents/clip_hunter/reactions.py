"""Einordnung von Chat-Nachrichten nach Reaktionsart.

Emotes von Twitch, 7TV, BTTV und FFZ kommen im Chat als Text an (z. B. ``KEKW``).
Emote-Namen werden mit Groß-/Kleinschreibung verglichen, Wörter ohne.
Einzelbuchstaben wie ``W``, ``L`` oder ``F`` zählen nur als eigenständiges,
großgeschriebenes Wort, damit normale Sätze nicht als Reaktion gelten.
Die Listen sind ein Startpunkt und sollen mit echten Mitschnitten erweitert werden.
"""
import re

REACTION_CATEGORIES = ("funny", "hype", "shock", "fail", "tension")

_EMOTES: dict[str, frozenset[str]] = {
    "funny": frozenset({
        "KEKW", "KEKL", "LUL", "LULW", "OMEGALUL", "ICANT", "pepeLaugh", "PepeLaugh",
        "LMAO", "4Head", "EleGiggle", "kekw", "Kekw", "KEK", "xdd", "XDD", "LOLW",
        "pepeLaughing", "OMEGADANCE", "Jebaited",
    }),
    "hype": frozenset({
        "Pog", "POG", "PogU", "POGGERS", "Poggers", "PogChamp", "PagMan", "PagChomp", "POGCRAZY",
        "GIGACHAD", "Chad", "EZ", "Clap", "W", "WW", "WWW", "HYPERS", "PogBones", "catJAM",
        "LETSGO", "LETSGOOO", "FeelsStrongMan", "peepoClap",
        # klassische Twitch-Emotes und Rufe (in echten Chats häufig bei Highlights)
        "Kreygasm", "SwiftRage", "SeemsGood", "GGEZ", "REKT", "GG", "OUTPLAYED",
    }),
    "shock": frozenset({
        "WHAT", "WAYTOO", "D:", "monkaOMEGA", "HUH", "Huh", "WutFace", "Stare", "OOOO", "OOOOO",
        "NOWAY", "WTF", "OMG", "pepeMeltdown", "Susge", "DansGame", "HOLY",
    }),
    "fail": frozenset({
        "L", "LL", "LLL", "F", "Sadge", "NotLikeThis", "BibleThump", "PepeHands", "FeelsBadMan",
        "Deadge", "Despairge", "BOOBA_RIP", "BabyRage", "PJSalt",
    }),
    "tension": frozenset({
        "monkaS", "monkaW", "monkaGIGA", "monkaH", "monkaSTEER", "PauseChamp", "PAUSE",
        "COPIUM", "Copium", "PRAYGE", "Prayge", "monkaEyes",
    }),
}

_WORDS: dict[str, frozenset[str]] = {
    "funny": frozenset({"lol", "lul", "lmao", "lmfao", "rofl", "xd", "xdd", "hahaha", "haha",
                        "ahahah", "hahahaha", "jaja", "jajaja", "dead", "💀", "😂", "🤣", "😆"}),
    "hype": frozenset({"pog", "poggers", "letsgo", "letsgoo", "letsgooo", "insane", "clutch",
                       "hype", "ehre", "goated", "gg", "ggez", "ggwp", "rekt", "outplayed",
                       "🔥", "🐐", "👏"}),
    "shock": frozenset({"wtf", "omg", "omfg", "wat", "noway", "krass", "huh", "bruh", "😱",
                        "😳", "🤯", "😨"}),
    "fail": frozenset({"rip", "unlucky", "sadge", "😭", "😢"}),
    "tension": frozenset({"😬", "😰"}),
}

_PHRASES: dict[str, tuple[re.Pattern[str], ...]] = {
    "hype": (re.compile(r"\blets+\s*go+\b"), re.compile(r"\blet'?s\s+go+\b")),
    "shock": (re.compile(r"\bno\s+way\b"), re.compile(r"\bwhat\s+the\b"),
              re.compile(r"\bach\s+du\s+sch")),
    "funny": (re.compile(r"\b(ha){3,}h?\b"), re.compile(r"\bx+d+\b")),
}

_QUESTION_ONLY = re.compile(r"^\?{2,}$")
# Ein- und Zweibuchstaben-Reaktionen zählen nur in kurzen Nachrichten („W“, „L L L“),
# nicht mitten in einem Satz („ich bin L. aus Köln“).
_SHORT_TOKENS = frozenset({"W", "WW", "WWW", "L", "LL", "LLL", "F"})
_SHORT_MESSAGE_TOKENS = 3
_TOKEN_SPLIT = re.compile(r"\s+")
_TRIM = ".,!;:\"'()[]{}"


def classify_message(text: str) -> frozenset[str]:
    """Liefert die Reaktionsarten einer Nachricht (leer, wenn keine erkannt)."""
    if not text:
        return frozenset()
    found: set[str] = set()
    stripped = text.strip()
    if _QUESTION_ONLY.match(stripped):
        found.add("shock")
    tokens = _TOKEN_SPLIT.split(stripped)
    short_message = len(tokens) <= _SHORT_MESSAGE_TOKENS or all(
        token in _SHORT_TOKENS for token in tokens)
    for raw_token in tokens:
        token = raw_token.strip(_TRIM) or raw_token
        if token in _SHORT_TOKENS and not short_message:
            continue
        lowered = token.casefold()
        for category, emotes in _EMOTES.items():
            if token in emotes:
                found.add(category)
        for category, words in _WORDS.items():
            if lowered in words:
                found.add(category)
        if lowered.startswith(("hahaha", "ahahaha")):
            found.add("funny")
    lowered_text = stripped.casefold()
    for category, patterns in _PHRASES.items():
        if category not in found and any(pattern.search(lowered_text) for pattern in patterns):
            found.add(category)
    return frozenset(found)


_ALERT_WORDS = re.compile(
    r"\b(raid|raiders?|welcome|willkommen|gifted|gift|subs?|subbed|resub|thanks?|ty|danke|"
    r"hype\s*train|bits|cheer\w*|follow\w*)\b",
    re.IGNORECASE,
)
_ALERT_EMOTES = frozenset({"<3", "HeyGuys", "VoHiYo", "TwitchUnity", "bleedPurple", "GivePLZ",
                           "TakeNRG", "SUBprise", "HSWP", "peepoHey", "Wave", "Hey"})


def is_alert_reaction(text: str) -> bool:
    """Typische Reaktion auf Subs, Raids oder Spenden (keine Reaktion auf Stream-Inhalt)."""
    if _ALERT_WORDS.search(text):
        return True
    return any(token in _ALERT_EMOTES for token in text.split())


# ---------- Kanal-Emotes ----------
# Kanal-Emotes heißen meist „präfixName“ (z. B. „loupatHAHAHA“, „ceezLUL“). Endet der Name auf
# eine bekannte Reaktion, zählt er wie diese.
_CHANNEL_EMOTE = re.compile(r"^[a-z][a-z0-9]{2,11}([A-Z][A-Za-z0-9]*)$")
_SUFFIX_WORDS: dict[str, tuple[str, ...]] = {
    "funny": ("haha", "lul", "lol", "lmao", "kekw", "kek", "laugh", "omegalul", "icant", "xd"),
    "hype": ("pog", "hype", "letsgo", "clap", "gg", "ez"),
    "shock": ("omg", "wtf", "what", "shock", "huh", "noway", "wow"),
    "fail": ("sadge", "rip", "cry", "f"),
    "tension": ("monka", "scared", "pause"),
}


def channel_emote_category(token: str) -> str | None:
    match = _CHANNEL_EMOTE.match(token)
    if not match:
        return None
    suffix = match.group(1)
    for category, emotes in _EMOTES.items():
        if suffix in emotes and len(suffix) > 1:
            return category
    lowered = suffix.casefold()
    for category, words in _SUFFIX_WORDS.items():
        if lowered in words or (len(lowered) > 3 and lowered.startswith(words)):
            return category
    return None


def classify_with_channel_emotes(text: str) -> frozenset[str]:
    """Wie ``classify_message``, erkennt zusätzlich Kanal-Emotes wie „streamerLUL“."""
    found = set(classify_message(text))
    for token in text.split():
        cleaned = token.strip(_TRIM)
        category = channel_emote_category(cleaned)
        if category:
            found.add(category)
        # Gedehnte Wörter: „LMFAOOOO“ → „lmfao“, „wtfff“ → „wtf“, „loooool“ → „lol“
        collapsed = _REPEATS.sub(r"\1", cleaned.casefold())
        if collapsed != cleaned.casefold():
            for name, words in _WORDS.items():
                if collapsed in words:
                    found.add(name)
    return frozenset(found)


# ---------- Stärke einer Reaktion ----------
_ELONGATED = re.compile(r"(\w)\1{3,}")
_LAUGH_RUN = re.compile(r"(?:ha|ah|he|ja|xd){4,}", re.IGNORECASE)


def reaction_intensity(text: str) -> float:
    """0 bis 1: wie heftig eine Reaktion ausfällt (gedehnt, wiederholt, Großbuchstaben).

    „LMFAOOOO“, „LUL LUL LUL“ oder „hahahahaha“ sind deutlich stärker als ein einzelnes
    „lol“. Bewertet wird nur die Form, nicht die Menge der Nachrichten.
    """
    stripped = text.strip()
    if not stripped:
        return 0.0
    score = 0.0
    if _ELONGATED.search(stripped) or _LAUGH_RUN.search(stripped):
        score += 0.5
    tokens = stripped.split()
    if len(tokens) >= 2 and len(set(tokens)) < len(tokens):
        score += 0.4  # dasselbe Emote/Wort mehrfach
    letters = [char for char in stripped if char.isalpha()]
    if len(letters) >= 4 and all(char.isupper() for char in letters):
        score += 0.3
    if stripped.count("!") + stripped.count("?") >= 3:
        score += 0.2
    return min(1.0, score)


# ---------- Clip-Signale ----------
_CLIP_LINK = re.compile(r"(?:twitch\.tv/(\w+)/clip/|clips\.twitch\.tv/)[\w-]+", re.IGNORECASE)
_CLIP_CALL = (
    re.compile(r"^!clip\b", re.IGNORECASE),
    re.compile(r"\bclip\s*(it|that|this|dat|das|des|es|pls|plz|please|bitte|den|the)\b",
               re.IGNORECASE),
    re.compile(r"\b(someone|somebody|jemand|wer)\b.{0,20}\bclip", re.IGNORECASE),
    re.compile(r"^\W*clip+\W*$", re.IGNORECASE),
    re.compile(r"\b(clipped|geclippt|clippen|clipwürdig|clip\s*worthy)\b", re.IGNORECASE),
)


def clip_signal(text: str, channel: str | None = None) -> str | None:
    """``"link"``, wenn ein Clip dieses Kanals im Chat gepostet wird (z. B. „Clip Created:
    https://www.twitch.tv/kanal/clip/…“), ``"call"`` bei Aufforderungen wie „clip it“,
    „clip that“ oder ``!clip``; sonst ``None``.

    Clip-Links anderer Kanäle zählen nicht: Sie gehören nicht zu diesem Stream.
    """
    link = _CLIP_LINK.search(text)
    if link:
        owner = (link.group(1) or "").casefold()
        if not owner or channel is None or owner == channel.casefold():
            return "link"
        return None
    if any(pattern.search(text) for pattern in _CLIP_CALL):
        return "call"
    return None


# ---------- Fehlalarme ----------
_GREETINGS = frozenset({
    "hi", "hey", "hello", "hallo", "moin", "servus", "yo", "sup", "hai", "heyo", "hiya",
    "howdy", "welcome", "wb", "gm", "gn", "bye", "cya", "tschüss", "tschau", "ciao", "o7",
    "hallöchen", "huhu", "nabend", "abend", "morning", "mornin", "evening", "night", "nacht",
    "grüß", "grüße", "griaß", "hellooo", "heya", "ello", "salut", "hola", "bonjour", "re",
})
_GREETING_PHRASE = re.compile(
    r"^(good\s+(morning|evening|night|afternoon)|guten\s+(morgen|abend|tag)|"
    r"what'?s\s+up|wassup|whats\s+good|gute\s+nacht|schönen\s+abend|"
    r"how\s+(are|r)\s+(you|u)|wie\s+geht'?s)", re.IGNORECASE)
_BLESS = re.compile(r"\b(bless\s*(you|u|ya|yu)?|gesundheit|god\s*bless)\b", re.IGNORECASE)
_TECH = re.compile(
    r"\b(can|cant|can't|cannot|could|couldn'?t)\s+(not\s+)?hear\b|\bhear\s+(you|u|ya)\b|"
    r"\b(no|kein)\s+(sound|audio|ton|mic)\b|\b(you'?re|ur|are|bist)\s+(still\s+)?muted\b|"
    r"\bmic\s+(is\s+)?(off|on|muted|broken|kaputt|aus)\b|"
    r"\b(audio|sound|ton|game\s*sound|music)\s+(is\s+)?(too\s+)?"
    r"(loud|quiet|low|off|back|broken|weg|aus|laut|leise)\b|"
    r"\b(lagging|buffering|stuttering|freezing|frozen|ruckelt|laggt|hängt)\b|"
    r"\bstream\s+(is\s+)?(back|down|frozen|lagging|offline|weg)\b|"
    r"\b(hörst|höre|hören)\b.{0,12}\b(dich|nicht|euch|uns)\b|\bstarting\s+soon\b|"
    r"\b(we|i)\s+(can\s+)?see\s+(you|u)\s+now\b", re.IGNORECASE)
_ALERT_THANKS = re.compile(
    r"\b(thanks?|thank\s+you|thx|ty|tysm|danke|dankeschön)\b.{0,30}"
    r"\b(gift(ed)?|sub(s|scription)?|resub|raid|bits|abo|prime|follow)\b|"
    r"\b(w|welcome|willkommen|hi|hey|hello|hallo)\s+(the\s+)?raid(ers?)?\b|"
    r"\braid(ers?)?\s+(hype|welcome|willkommen)\b|"
    r"\b(shout\s*out|shoutout)\b.{0,20}\b(gift|sub|raid)", re.IGNORECASE)
_BOT_REPLY = re.compile(
    r"\bfollowed\s+\w+\s+(on|for|since)\b|\bhas\s+been\s+following\b|\bwatchtime\b|"
    r"\bfolgt\s+\w+\s+seit\b", re.IGNORECASE)
_REPEATS = re.compile(r"(\w)\1{2,}")


def _collapse(word: str) -> str:
    return _REPEATS.sub(r"\1", word.casefold().strip(_TRIM + "@~*"))


def noise_kind(text: str) -> str | None:
    """Nachrichten, die (fast) nie eine Reaktion auf den Stream-Inhalt sind.

    ``"greeting"`` (Begrüßung/Abschied), ``"bless"`` (jemand hat geniest), ``"tech"`` (Ton,
    Bild, „we can hear you now“), ``"alert_thanks"`` (Dank für Abos, Raids, Bits) und
    ``"bot_reply"`` (typische Antworten auf Befehle wie !followage). Befehle selbst (``!xyz``)
    filtert schon die Chat-Analyse.
    """
    stripped = text.strip()
    if not stripped:
        return None
    if _ALERT_THANKS.search(stripped):
        return "alert_thanks"
    if _BOT_REPLY.search(stripped):
        return "bot_reply"
    if _TECH.search(stripped):
        return "tech"
    tokens = stripped.split()
    if len(tokens) <= 6 and _BLESS.search(stripped):
        return "bless"
    words = [_collapse(token) for token in tokens if not token.startswith("@")]
    words = [word for word in words if word]
    if not words and tokens:
        return "greeting"  # nur „@name“
    if len(tokens) <= 6 and (words and words[0] in _GREETINGS
                             or _GREETING_PHRASE.match(stripped)):
        # „hi KEKW“ bleibt eine Begrüßung, „yo what was that KEKW“ nicht.
        rest = " ".join(tokens[1:])
        if len(tokens) <= 2 or not classify_with_channel_emotes(rest):
            return "greeting"
    return None
