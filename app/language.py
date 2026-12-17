"""Detect the customer's language in code: it selects server-written replies and is stated to the model."""

import re
from typing import Literal

Language = Literal["id", "en"]
DEFAULT_LANGUAGE: Language = "id"
LANGUAGE_NAMES = {"id": "Indonesian", "en": "English"}

INDONESIAN = frozenset("""
yang dan di ke dari ini itu untuk dengan saya aku kamu anda apa apakah bagaimana gimana berapa kapan mana
sudah udah belum tidak nggak gak enggak bisa mau ada tolong mohon kak kakak pesanan harga paket cara kenapa
kok ya halo hai terima kasih sampai dikirim saja aja juga akan lagi punya fitur sih dong deh nya min atau
kalau kalo klo sdh tahap sini mesti ngapain batalkan status retur diterima isinya totalnya
""".split())
ENGLISH = frozenset("""
the and is are to of for with my your you i what how when where which why can could please order price plan
does do did not hello hi thanks thank it this that was will have has a an in on me cancel status arrive
shipped delivered return refund feature features
""".split())


def score(text: str) -> tuple[int, int]:
    words = re.findall(r"[^\W\d_]+", text.casefold())
    return sum(word in INDONESIAN for word in words), sum(word in ENGLISH for word in words)


def detect_language(*texts: str) -> Language:
    """First text with a clear majority wins; later texts (earlier user messages) only break ties."""
    for text in texts:
        indonesian, english = score(text)
        if indonesian != english:
            return "id" if indonesian > english else "en"
    return DEFAULT_LANGUAGE
