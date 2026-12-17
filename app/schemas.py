"""Step 02 response contract, shared by provider requests and HTTP responses."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.language import DEFAULT_LANGUAGE, Language
from app.orders import OrderStatus, ToolResult

MAX_CITATIONS = 6


class AssistantResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    intent: Literal[
        "general", "product", "pricing", "policy", "account", "order",
        "action_request", "unknown", "refusal", "fallback", "out_of_scope",
    ]
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    requires_human: bool
    confidence: Annotated[float | None, Field(ge=0, le=1)] = None
    citation_ids: Annotated[list[str], Field(max_length=MAX_CITATIONS)] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_escalation(self):
        if self.intent in {"account", "action_request", "unknown", "refusal", "fallback"} and not self.requires_human:
            raise ValueError("This intent requires human support.")
        return self


# OpenAI strict output requires every property, including nullable optional ones.
# The backend also accepts omitted confidence and fills it with None.
ASSISTANT_JSON_SCHEMA = AssistantResponse.model_json_schema()
ASSISTANT_JSON_SCHEMA["required"] = list(ASSISTANT_JSON_SCHEMA["properties"])
ASSISTANT_JSON_SCHEMA["properties"]["confidence"].pop("default", None)


class SourceCitation(BaseModel):
    id: str
    title: str
    section: str
    version: str
    page: int | None = None  # 1-based manual page; None for Markdown knowledge.


class ChatResponse(AssistantResponse):
    citations: list[SourceCitation] = Field(default_factory=list)
    orders: list[OrderStatus] = Field(default_factory=list)  # Backend tool data, shown as-is; never model-written.


class ProductIdentification(BaseModel):
    """Validated photo identification. Still a model proposal, never proof of the customer's device."""
    status: Literal["identified", "ambiguous", "not_supported", "unclear_image"]
    product_id: str | None = None
    product_name: str | None = None
    candidate_ids: list[str] = Field(default_factory=list)
    candidate_names: list[str] = Field(default_factory=list)
    manual_available: bool = False


class PhotoChatResponse(ChatResponse):
    identification: ProductIdentification | None  # None when identification failed or was refused.


def cited_response(reply: AssistantResponse, chunks) -> ChatResponse | None:
    by_id = {chunk.id: chunk for chunk in chunks}
    if any(cid not in by_id for cid in reply.citation_ids) or len(set(reply.citation_ids)) != len(reply.citation_ids):
        return None
    if reply.intent in {"product", "pricing", "policy"} and not reply.citation_ids:
        return None
    citations = [SourceCitation(id=cid, title=by_id[cid].title, section=by_id[cid].section,
                                version=by_id[cid].version, page=by_id[cid].page)
                 for cid in reply.citation_ids]
    return ChatResponse(**reply.model_dump(), citations=citations)


# Server-written replies, chosen by detect_language(); the model is not involved in any of them.
FIXED_REPLIES = {
    "fallback": {
        "id": "Maaf, saya belum bisa memberikan jawaban yang dapat diandalkan. Silakan ulangi pertanyaan dengan kalimat lain atau hubungi tim support. Belum ada tindakan yang dilakukan.",
        "en": "I couldn’t produce a reliable reply. Please rephrase your question or contact human support. No action has been taken.",
    },
    "refusal": {
        "id": "Maaf, saya tidak bisa membantu permintaan tersebut. Silakan hubungi tim support untuk alternatif yang aman. Belum ada tindakan yang dilakukan.",
        "en": "I can’t help with that request. Please contact human support for a safe alternative. No action has been taken.",
    },
    "out_of_scope": {
        "id": "Saya khusus membantu pertanyaan tentang produk dan layanan kami. Silakan tanyakan fitur, paket, atau cara penggunaannya.",
        "en": "I can only help with questions about our products and services. Feel free to ask about features, plans, or how to use them.",
    },
}


def fallback_response(language: Language = DEFAULT_LANGUAGE) -> AssistantResponse:
    return AssistantResponse(intent="fallback", answer=FIXED_REPLIES["fallback"][language], requires_human=True)


def refusal_response(language: Language = DEFAULT_LANGUAGE) -> ChatResponse:
    return ChatResponse(intent="refusal", answer=FIXED_REPLIES["refusal"][language], requires_human=True)


def out_of_scope_response(language: Language = DEFAULT_LANGUAGE) -> AssistantResponse:
    return AssistantResponse(intent="out_of_scope", answer=FIXED_REPLIES["out_of_scope"][language], requires_human=False)


ORDER_MENTION = re.compile(r"\bORD-[0-9]{4,8}\b", re.IGNORECASE)
# Lookups that end the turn with a server-written reply, most serious first.
ORDER_FAILURES = {
    "unavailable": ({
        "id": "Maaf, sistem pesanan sedang tidak bisa diakses, jadi saya belum bisa mengecek status pesanan {id}. "
              "Silakan coba lagi beberapa saat lagi atau hubungi tim support. Tidak ada perubahan pada pesanan Anda.",
        "en": "Sorry, the order system is unavailable right now, so I can’t check order {id} yet. "
              "Please try again shortly or contact support. Nothing has changed on your order.",
    }, True),
    "not_signed_in": ({
        "id": "Untuk mengecek pesanan, silakan masuk dulu (pilih akun demo di bagian atas), lalu tanyakan lagi.",
        "en": "To check an order, please sign in first (choose a demo customer at the top), then ask again.",
    }, False),
    "not_found": ({
        "id": "Saya tidak menemukan pesanan {id} di akun Anda. Periksa kembali nomor pesanannya (format: ORD-xxxx).",
        "en": "I couldn’t find order {id} in your account. Please check the order number (format: ORD-xxxx).",
    }, False),
}
UNNAMED_ORDER = {"id": "tersebut", "en": "you mentioned"}


def order_failure_response(results: list[ToolResult], language: Language = DEFAULT_LANGUAGE) -> ChatResponse | None:
    """No order was found and a lookup failed: reply without letting the model describe any status."""
    if any(result.outcome == "found" for result in results):
        return None
    for outcome, (texts, human) in ORDER_FAILURES.items():
        if any(r.outcome == outcome for r in results):
            ids = ", ".join(dict.fromkeys(r.order_id for r in results if r.outcome == outcome and r.order_id))
            return ChatResponse(intent="order", answer=texts[language].format(id=ids or UNNAMED_ORDER[language]),
                                requires_human=human)
    return None


def verified_order_response(reply: ChatResponse, results: list[ToolResult]) -> ChatResponse | None:
    found = {r.order_id: r.order for r in results if r.outcome == "found"}
    looked_up = {r.order_id for r in results if r.order_id}
    mentioned = {match.upper() for match in ORDER_MENTION.findall(reply.answer)}
    if reply.intent == "order" and not found:
        return None
    if mentioned - looked_up:
        return None  # An order number the backend did not check this turn.
    return reply.model_copy(update={"orders": list(found.values())})
