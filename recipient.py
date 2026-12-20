"""Resolve an addressee from local names without inspecting anyone's memory."""
from __future__ import annotations

import re


_PRIVATE = (r"低声|小声|轻声|悄悄|私下|私语|耳语|附耳|压低声音|"
            r"(?:只|仅)(?:对|向|告诉|跟|说给|让.{0,8}听|给.{0,8}听)")
_TITLE = r"(?:先生|女士|爵士|医生|教授|博士|夫人|太太|小姐)"
_DIRECT = re.compile(rf"(?:我(?:想|要)?)?(?:{_PRIVATE})?只?(?:对|向|跟|问|追问|询问|请教|告诉|告知|说给)")
_LEAD = re.compile(rf"""(?:我)?(?:{_PRIVATE}|大声)?(?:说道?|问道?|道)?[，,：:「“‘"']*""")
_DELIMITER = r"[，,：:。！？!?、…]"
_JOINT = r"(?:和|与|及|跟|还有|以及|或|、)"


def is_private(text: str) -> bool:
    return bool(re.search(_PRIVATE, re.sub(r"\s+", "", text)))


def is_speech(text: str) -> bool:
    """Explicit address and quotation take precedence over physical shortcuts."""
    return is_private(text) or bool(re.search(
        r"^\s*(?:我)?(?:说|大声说|询问|追问|问|请问|告诉|对.{1,18}说|向.{1,18}打听)|[“”「」]", text))


def called_on(line: str, people: dict[str, str]) -> str:
    """A reply may end by asking a named *other* listener a question.

    Accept just a clear vocative followed by second-person address in the
    final question. Exclude reported quotations and ambiguous group calls.
    """
    if not line.endswith(("？", "?")):
        return ""
    question = re.split(r"[。！？!?]", line[:-1])[-1]
    if re.search(r'''[“”‘’「」"']''', question):
        return ""
    parts = [s.strip() for s in re.split(r"[，,：:；;—…]+", question) if s.strip()]
    calls = []
    for i, piece in enumerate(parts[:-1]):
        key = resolve(piece, people)
        if not key:
            continue
        stem = re.sub(_TITLE + "$", "", piece)
        if stem and stem in {re.sub(_TITLE + "$", "", v) for v in (people[key], people[key].split("·")[-1])}:
            calls.append((i, key))
    if len(calls) == 1 and re.match(r"(?:您|你)(?!们)", parts[calls[0][0] + 1]):
        return calls[0][1]
    return ""


def resolve(text: str, people: dict[str, str]) -> str | None:
    """Return one local ID, '' for no local name, or None for ambiguity.

    An explicit address takes priority over people mentioned in the message.
    A whisper requires an address even when the content mentions just one name.
    The caller must reject both falsy results for private speech.
    """
    aliases = {}
    for key, name in people.items():
        for form in (name, name.split("·")[-1]):
            base = re.sub(_TITLE + "$", "", form)
            if base:
                aliases.setdefault(base, set()).add(key)
    if not aliases:
        return ""

    # Match full names before shorter overlapping names and keep shared
    # surnames ambiguous. Cast order cannot determine who hears a whisper.
    text = re.sub(r"\s+", "", text)
    pattern = "|".join(re.escape(k) for k in sorted(aliases, key=len, reverse=True))
    matches = list(re.finditer(pattern, text))
    if not matches:
        return ""
    first = matches[0]
    ids = aliases[first.group()]
    if len(ids) != 1:
        return None
    who = next(iter(ids))
    prefix = text[:first.start()]
    end = first.end()
    title = re.match(_TITLE, text[end:])
    if title:
        end += title.end()
    rest = text[end:]
    if re.match(_JOINT, rest):
        return None
    if len(matches) > 1 and re.fullmatch(_DELIMITER, text[end:matches[1].start()]):
        tail = text[matches[1].end():]
        if re.match(rf"{_TITLE}?{_DELIMITER}", tail):
            return None
    if _DIRECT.fullmatch(prefix) and not rest.startswith("的"):
        return who
    if _LEAD.fullmatch(prefix) and (not rest or re.match(_DELIMITER + r"|你|您|请|听我|帮我", rest)):
        return who
    if is_private(text) or any(aliases[m.group()] != ids for m in matches):
        return None
    return who
