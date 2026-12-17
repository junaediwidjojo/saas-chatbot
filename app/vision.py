"""Product identification from a photo: a model proposal validated against the catalog."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.language import DEFAULT_LANGUAGE, Language
from app.manuals import Catalog
from app.schemas import PhotoChatResponse, ProductIdentification

MAX_CANDIDATES = 4


class IdentificationOutput(BaseModel):
    """What the vision model may return. Everything here is untrusted until validated."""
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["identified", "ambiguous", "not_supported", "unclear_image"]
    product_id: str | None
    candidate_ids: Annotated[list[str], Field(max_length=MAX_CANDIDATES)]
    visible_label: Annotated[str, StringConstraints(max_length=120)] | None
    observation: Annotated[str, StringConstraints(max_length=400)]


IDENTIFICATION_SCHEMA = IdentificationOutput.model_json_schema()
IDENTIFICATION_SCHEMA["required"] = list(IDENTIFICATION_SCHEMA["properties"])


def make_identification(catalog: Catalog, status: str, product_id: str | None, candidates: list[str]) -> ProductIdentification:
    product = catalog.get(product_id)
    return ProductIdentification(
        status=status, product_id=product_id, product_name=product.name if product else None,
        candidate_ids=candidates, candidate_names=[catalog.products[cid].name for cid in candidates],
        manual_available=bool(product and product.manual),
    )


def validate_identification(text: str, catalog: Catalog) -> ProductIdentification | None:
    """Return a checked identification, or None when the model output breaks the contract."""
    try:
        output = IdentificationOutput.model_validate_json(text)
    except ValidationError:
        return None
    known = catalog.products
    candidates = list(dict.fromkeys(output.candidate_ids))
    if any(cid not in known for cid in candidates) or len(candidates) != len(output.candidate_ids):
        return None
    if output.status == "identified":
        if output.product_id not in known or set(candidates) - {output.product_id}:
            return None
        # A visible label naming a different catalog model contradicts the proposal: ask instead.
        conflicting = [pid for pid in catalog.mentioned(output.visible_label or "") if pid != output.product_id]
        if conflicting:
            return make_identification(catalog, "ambiguous", None, [output.product_id, *conflicting])
        return make_identification(catalog, "identified", output.product_id, [])
    if output.product_id is not None:
        return None
    if output.status == "ambiguous":
        return make_identification(catalog, "ambiguous", None, candidates) if len(candidates) >= 2 else None
    return None if candidates else make_identification(catalog, output.status, None, [])


def photo_reply(identification: ProductIdentification, catalog: Catalog,
                language: Language = DEFAULT_LANGUAGE) -> PhotoChatResponse | None:
    """Fixed replies for every outcome except a confident match with a manual."""
    names = ", ".join(product.name for product in catalog.products.values())
    english = language == "en"
    if identification.status == "identified" and identification.manual_available:
        return None
    if identification.status == "identified":
        answer = (f"This photo seems to show {identification.product_name}. Its guide isn’t available yet, so I "
                  "can’t give specific steps. Please contact human support. No action has been taken." if english else
                  f"Foto ini tampaknya menunjukkan {identification.product_name}. Panduannya belum tersedia, "
                  "jadi saya belum bisa memberi langkah yang spesifik. Silakan hubungi dukungan manusia. "
                  "Belum ada tindakan yang dilakukan.")
        intent, human = "unknown", True
    elif identification.status == "ambiguous":
        options = (" or " if english else " atau ").join(identification.candidate_names)
        answer = (f"I can’t tell for sure what this photo shows: it could be {options}. The steps differ for each, "
                  "so I haven’t given instructions yet. Send a clearer photo or screenshot (with the label, page "
                  "title, or menu name visible), or type which one you mean." if english else
                  f"Saya belum bisa memastikan isi foto ini: kemungkinan {options}. Langkahnya berbeda untuk "
                  "masing-masing, jadi saya belum memberi instruksi. Kirim foto atau screenshot yang lebih jelas "
                  "(label, judul halaman, atau nama menu terlihat), atau ketik mana yang dimaksud.")
        intent, human = "general", False
    elif identification.status == "unclear_image":
        answer = ("The photo or screenshot isn’t clear enough to recognize. Try again with the full screen or the "
                  "label, page title, or menu name visible, or type the product or feature name." if english else
                  "Foto atau screenshot-nya kurang jelas untuk dikenali. Coba foto ulang atau ambil screenshot "
                  "penuh dengan label, judul halaman, atau nama menu terlihat, atau ketik nama produk/fiturnya.")
        intent, human = "general", False
    else:
        answer = (f"I couldn’t find a supported product or feature in this photo. Currently supported: {names}. "
                  "If it’s something else, please contact human support." if english else
                  f"Saya tidak menemukan produk atau fitur yang didukung di foto ini. Yang didukung saat ini: "
                  f"{names}. Jika ini hal lain, silakan hubungi dukungan manusia.")
        intent, human = "unknown", True
    return PhotoChatResponse(intent=intent, answer=answer, requires_human=human, identification=identification)
