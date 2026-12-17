"""Server-written replies follow the customer's language (Indonesian or English)."""

import pytest

from app.language import detect_language
from app.manuals import load_catalog
from app.knowledge import manuals_catalog_path
from app.schemas import FIXED_REPLIES, fallback_response, out_of_scope_response, refusal_response
from app.vision import photo_reply, validate_identification


@pytest.mark.parametrize("texts, expected", [
    (("Hello",), "en"),
    (("Halo kak",), "id"),
    (("Kapan pesanan ORD-1001 dikirim?",), "id"),
    (("When will ORD-1001 be shipped?",), "en"),
    (("klo sdh tahap sini mesti ngapain kak?",), "id"),
    (("Write me a poem about the moon.",), "en"),
    (("ORD-1001?", "Where is my order?"), "en"),  # Tie: earlier user message decides.
    (("ok", "Pesanan saya belum sampai"), "id"),
    (("ok",), "id"),  # Nothing to go on: the default.
])
def test_detects_the_customer_language(texts, expected):
    assert detect_language(*texts) == expected


def test_every_fixed_reply_exists_in_both_languages():
    for texts in FIXED_REPLIES.values():
        assert set(texts) == {"id", "en"} and texts["id"] != texts["en"]
    assert fallback_response("en").answer.startswith("I couldn’t") and fallback_response("id").answer.startswith("Maaf")
    assert refusal_response("en").answer.startswith("I can’t") and refusal_response().answer.startswith("Maaf")
    assert out_of_scope_response("en").answer.startswith("I can only")


@pytest.mark.parametrize("status, product, candidates", [
    ("ambiguous", None, ["demoprint-tp58", "demoprint-tp80"]), ("unclear_image", None, []),
    ("not_supported", None, []), ("identified", "democash-cd40", []),
])
def test_photo_replies_follow_the_language(monkeypatch, status, product, candidates):
    import json
    monkeypatch.delenv("SAAS_MANUALS_DIR", raising=False)
    catalog = load_catalog(manuals_catalog_path())
    raw = json.dumps({"status": status, "product_id": product, "candidate_ids": candidates,
                      "visible_label": None, "observation": "test"})
    identification = validate_identification(raw, catalog)
    english, indonesian = photo_reply(identification, catalog, "en"), photo_reply(identification, catalog, "id")
    assert english.answer != indonesian.answer
    assert (english.intent, english.requires_human) == (indonesian.intent, indonesian.requires_human)
    assert not any(word in english.answer.split() for word in ("saya", "atau", "silakan"))
