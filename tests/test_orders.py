"""Step 06: read-only order tool, trusted identity, bounded tool loop, and no invented statuses."""

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient
from openai import AsyncOpenAI

from app import main
from app.db import app_database_url, default_url
from app.identity import COOKIE
from app.orders import (
    DatabaseUnavailable, OrderStatus, OrderStatusArgs, PostgresOrders, ToolResult, get_order_status,
)
from app.rag import Chunk, RetrievalResult
from app.schemas import ChatResponse, order_failure_response, verified_order_response
from app.tools import MAX_TOOL_ROUNDS

AYU, BUDI = 1, 2
ORDER = OrderStatus(order_id="ORD-1001", status="shipped", placed_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
                    total_idr=725000, items=[{"name": "DemoPrint TP-58 thermal printer", "quantity": 1}],
                    shipment={"carrier": "DemoExpress", "tracking_number": "DX-TEST-0001", "status": "in_transit",
                              "shipped_at": "2026-12-11T07:00:00Z", "estimated_delivery": "2026-12-18", "delivered_at": None}, returns=[])
ORDER_REPLY = {"intent": "order", "answer": "Pesanan ORD-1001 sedang dikirim oleh DemoExpress.",
               "requires_human": False, "confidence": None, "citation_ids": []}
GENERAL_REPLY = {"intent": "general", "answer": "Boleh tahu nomor pesanannya?", "requires_human": False,
                 "confidence": None, "citation_ids": []}


class FakeOrders:
    def __init__(self):
        self.calls = []
        self.down = False

    async def order_status(self, customer_id, order_id):
        self.calls.append((customer_id, order_id))
        if self.down:
            raise DatabaseUnavailable("OperationalError")
        return ORDER if (customer_id, order_id) == (AYU, "ORD-1001") else None

    async def customers(self):
        if self.down:
            raise DatabaseUnavailable("OperationalError")
        return [{"id": AYU, "handle": "ayu", "display_name": "Ayu (demo)"},
                {"id": BUDI, "handle": "budi", "display_name": "Budi (demo)"}]


class FakeRetriever:
    async def retrieve(self, query, product=None, focus=None):
        return RetrievalResult([Chunk("test-source", "Example", "Example > Product", "Fictional.", "v1", [])])


def call(name="get_order_status", arguments='{"order_id": "ORD-1001"}', call_id="call_1"):
    return {"calls": [(call_id, name, arguments)]}


def reply(body):
    return {"text": json.dumps(body)}


@pytest.fixture(params=["openai", "fireworks"])
def chat(monkeypatch, request):
    provider = request.param
    monkeypatch.setattr(main, "load_dotenv", lambda *args, **kwargs: None)
    for name, value in {"LLM_PROVIDER": provider, "SAAS_NAME": "CloudDesk", "SAAS_BRAND_FILE": "",
                        "OPENAI_API_KEY": "fake-test-key", "FIREWORKS_API_KEY": "fake-test-key",
                        "OPENAI_MODEL": "test-model", "FIREWORKS_MODEL": "test-model",
                        "SAAS_KNOWLEDGE_FILE": "knowledge/mock-saas.example.md", "DEV_IDENTITY": "true",
                        "DATABASE_URL": "postgresql://nobody@/none?host=/nonexistent&port=1"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("SAAS_MANUALS_DIR", raising=False)

    async def initialize_rag():
        return FakeRetriever(), None

    monkeypatch.setattr(main, "initialize_rag", initialize_rag)
    state = {"provider": provider, "script": [], "requests": [], "orders": FakeOrders()}

    def respond(http_request):
        state["requests"].append(json.loads(http_request.content))
        step = state["script"].pop(0) if state["script"] else reply(GENERAL_REPLY)
        calls = step.get("calls", [])
        if provider == "fireworks":
            message = {"role": "assistant", "content": step.get("text"), "tool_calls": [
                {"id": cid, "type": "function", "function": {"name": name, "arguments": args}}
                for cid, name, args in calls] or None}
            return httpx2.Response(200, json={"id": "c", "object": "chat.completion", "created": 0, "model": "test-model",
                                              "choices": [{"index": 0, "message": message,
                                                           "finish_reason": "tool_calls" if calls else "stop"}]})
        output = [{"type": "function_call", "id": f"fc_{cid}", "call_id": cid, "name": name, "arguments": args,
                   "status": "completed"} for cid, name, args in calls]
        if not calls:
            output = [{"id": "msg", "type": "message", "role": "assistant", "status": "completed",
                       "content": [{"type": "output_text", "text": step["text"], "annotations": []}]}]
        return httpx2.Response(200, json={"id": "r", "object": "response", "created_at": 0, "status": "completed",
                                          "model": "test-model", "output": output})

    monkeypatch.setattr(main, "AsyncOpenAI", lambda **kwargs: AsyncOpenAI(
        **kwargs, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(respond))))
    with TestClient(main.app) as client:
        client.app.state.orders = state["orders"]
        state["client"] = client
        yield state


def sign_in(state, handle):
    response = state["client"].post("/dev/session", json={"handle": handle})
    assert response.status_code == 200
    return response


def ask(state, message="Pesanan ORD-1001 saya sudah sampai mana?"):
    response = state["client"].post("/chat", json={"message": message})
    assert response.status_code == 200
    return response.json()


def tool_outputs(state, request_index):
    """Tool results the backend sent back to the model, in either provider's format."""
    body = state["requests"][request_index]
    items = body.get("messages") or body.get("input")
    return [json.loads(item.get("content") or item.get("output")) for item in items
            if item.get("role") == "tool" or item.get("type") == "function_call_output"]


# --- Done when: a customer receives the seeded status of their own order ---

def test_signed_in_customer_gets_their_order_status_from_the_tool(chat):
    sign_in(chat, "ayu")
    chat["script"] = [call(), reply(ORDER_REPLY)]
    body = ask(chat)
    assert body["intent"] == "order" and body["answer"] == ORDER_REPLY["answer"]
    assert body["orders"] == [json.loads(ORDER.model_dump_json())]
    assert chat["orders"].calls == [(AYU, "ORD-1001")]
    first, second = chat["requests"]
    tools = first["tools"]
    names = [tool.get("name") or tool["function"]["name"] for tool in tools]
    assert names == ["get_order_status"] and "get_order_status" in json.dumps(first["tool_choice"])
    sent = tool_outputs(chat, 1)
    assert sent == [{"outcome": "found", "order_id": "ORD-1001", "order": ORDER.model_dump(mode="json", exclude_none=True)}]
    assert not {"address", "email", "phone", "customer_id", "shipping_address"} & set(json.dumps(sent).split('"'))


def test_tool_schema_never_offers_a_customer_identifier(chat):
    chat["script"] = [reply(GENERAL_REPLY)]
    ask(chat, "Halo")
    tool = chat["requests"][0]["tools"][0]
    parameters = tool.get("parameters") or tool["function"]["parameters"]
    assert list(parameters["properties"]) == ["order_id"] and parameters["additionalProperties"] is False


# --- Done when: another customer cannot access that order by guessing its ID ---

def test_other_customer_cannot_read_the_order_and_learns_nothing(chat):
    sign_in(chat, "budi")
    chat["script"] = [call(), reply(ORDER_REPLY)]
    body = ask(chat)
    assert chat["orders"].calls == [(BUDI, "ORD-1001")]
    assert body["intent"] == "order" and body["orders"] == []
    assert "tidak menemukan pesanan ORD-1001" in body["answer"] and "DemoExpress" not in body["answer"]
    assert len(chat["requests"]) == 1  # Fixed reply: the model never describes a status it did not receive.


def test_model_supplied_customer_id_is_rejected_not_trusted(chat):
    sign_in(chat, "budi")
    chat["script"] = [call(arguments='{"order_id": "ORD-1001", "customer_id": 1}'), reply(GENERAL_REPLY)]
    body = ask(chat)
    assert chat["orders"].calls == []
    assert tool_outputs(chat, 1)[0]["outcome"] == "invalid_arguments"
    assert body["orders"] == []


def test_without_a_session_no_order_is_read(chat):
    chat["script"] = [call(), reply(ORDER_REPLY)]
    body = ask(chat)
    assert chat["orders"].calls == []
    assert body["intent"] == "order" and "masuk dulu" in body["answer"] and body["orders"] == []


def test_session_cookie_is_server_issued_and_http_only(chat):
    response = sign_in(chat, "ayu")
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=") and "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert "ayu" not in cookie.split(";")[0] and str(AYU) != cookie.split(";")[0].split("=", 1)[1]
    assert chat["client"].get("/dev/customers").json()["current"] == "ayu"
    assert chat["client"].post("/dev/session", json={"handle": "mallory"}).status_code == 404
    assert chat["client"].post("/dev/session", json={"handle": "1; DROP TABLE orders"}).status_code == 422
    chat["client"].delete("/dev/session")
    assert chat["client"].get("/dev/customers").json()["current"] is None


def test_forged_cookie_is_not_a_session(chat):
    chat["client"].cookies.set(COOKIE, "1")
    chat["script"] = [call(), reply(ORDER_REPLY)]
    assert "masuk dulu" in ask(chat)["answer"] and chat["orders"].calls == []


def test_disabled_dev_identity_has_no_login_and_no_customer(chat, monkeypatch):
    sign_in(chat, "ayu")
    chat["client"].app.state.dev_identity = False
    assert chat["client"].post("/dev/session", json={"handle": "ayu"}).status_code == 404
    chat["script"] = [call(), reply(ORDER_REPLY)]
    assert "masuk dulu" in ask(chat)["answer"] and chat["orders"].calls == []


# --- Done when: missing orders and database failures never produce invented statuses ---

def test_missing_order_gets_a_fixed_reply(chat):
    sign_in(chat, "ayu")
    chat["script"] = [call(arguments='{"order_id": "ORD-9999"}'), reply(ORDER_REPLY)]
    body = ask(chat, "Status ORD-9999?")
    assert "tidak menemukan pesanan ORD-9999" in body["answer"] and body["orders"] == []
    assert len(chat["requests"]) == 1


def test_database_failure_gets_a_fixed_escalating_reply(chat):
    sign_in(chat, "ayu")
    chat["orders"].down = True
    chat["script"] = [call(), reply(ORDER_REPLY)]
    body = ask(chat)
    assert body["requires_human"] is True and "tidak bisa diakses" in body["answer"]
    assert body["orders"] == [] and len(chat["requests"]) == 1


def test_login_reports_an_unavailable_database(chat):
    chat["orders"].down = True
    assert chat["client"].post("/dev/session", json={"handle": "ayu"}).status_code == 503
    assert chat["client"].get("/dev/customers").status_code == 503


def test_status_claim_without_a_lookup_is_rejected(chat):
    sign_in(chat, "ayu")
    invented = {**ORDER_REPLY, "intent": "general"}
    chat["script"] = [reply(invented), reply(invented)]
    body = ask(chat)
    assert body["intent"] == "fallback" and body["orders"] == [] and chat["orders"].calls == []


def test_order_intent_without_a_found_order_is_rejected(chat):
    sign_in(chat, "ayu")
    vague = {**ORDER_REPLY, "answer": "Pesanan Anda sudah dikirim."}
    chat["script"] = [reply(vague), reply(vague)]
    assert ask(chat, "Pesanan saya sudah sampai mana?")["intent"] == "fallback"


def test_mentioning_an_order_that_was_not_looked_up_is_rejected(chat):
    sign_in(chat, "ayu")
    mixed = {**ORDER_REPLY, "answer": "ORD-1001 sedang dikirim, ORD-1003 juga sudah dikirim."}
    chat["script"] = [call(), reply(mixed), call(), reply(ORDER_REPLY)]
    body = ask(chat)
    assert body["answer"] == ORDER_REPLY["answer"] and len(chat["requests"]) == 4


# --- Bounded loop, invalid arguments, unknown tools ---

def test_unknown_tool_is_not_executed(chat):
    sign_in(chat, "ayu")
    chat["script"] = [call(name="run_sql", arguments='{"query": "SELECT * FROM customers"}'), reply(GENERAL_REPLY)]
    body = ask(chat)
    assert tool_outputs(chat, 1)[0]["outcome"] == "unknown_tool"
    assert chat["orders"].calls == [] and body["intent"] == "general"


@pytest.mark.parametrize("arguments", ['{"order_id": "1001"}', '{"order_id": 1001}', '{}', 'not json',
                                       '{"order_id": "ORD-1001\' OR 1=1 --"}'])
def test_invalid_arguments_never_reach_the_database(chat, arguments):
    sign_in(chat, "ayu")
    chat["script"] = [call(arguments=arguments), reply(GENERAL_REPLY)]
    ask(chat)
    assert chat["orders"].calls == [] and tool_outputs(chat, 1)[0]["outcome"] == "invalid_arguments"


def test_tool_loop_is_bounded(chat):
    sign_in(chat, "ayu")
    chat["script"] = [call(call_id=f"c{i}") for i in range(20)]
    body = ask(chat)
    assert body["intent"] == "fallback"
    per_attempt = MAX_TOOL_ROUNDS + 1
    assert len(chat["requests"]) == main.MAX_OUTPUT_ATTEMPTS * per_attempt
    choices = [r["tool_choice"] for r in chat["requests"][:per_attempt]]
    assert choices[1:] == ["auto"] * (MAX_TOOL_ROUNDS - 1) + ["none"]


@pytest.mark.parametrize("message, forced", [("ORD-1002 diterima tanggal berapa?", True),
                                             ("Pesanan saya kok belum sampai?", False)])
def test_typed_order_number_forces_a_real_lookup_first(chat, message, forced):
    sign_in(chat, "ayu")
    chat["script"] = [reply(GENERAL_REPLY)]
    ask(chat, message)
    choice = chat["requests"][0]["tool_choice"]
    assert (choice != "auto") is forced
    if forced:
        assert "get_order_status" in json.dumps(choice)


def test_too_many_calls_in_one_round_are_rejected(chat):
    sign_in(chat, "ayu")
    many = {"calls": [(f"c{i}", "get_order_status", '{"order_id": "ORD-1001"}') for i in range(4)]}
    chat["script"] = [many, many]
    assert ask(chat)["intent"] == "fallback" and chat["orders"].calls == []


def test_lookup_then_answer_found_order_alongside_a_missing_one(chat):
    sign_in(chat, "ayu")
    both = {"calls": [("a", "get_order_status", '{"order_id": "ORD-1001"}'),
                      ("b", "get_order_status", '{"order_id": "ORD-1003"}')]}
    answer = {**ORDER_REPLY, "answer": "ORD-1001 sedang dikirim. ORD-1003 tidak ditemukan di akun Anda."}
    chat["script"] = [both, reply(answer)]
    body = ask(chat, "Status ORD-1001 dan ORD-1003?")
    assert [order["order_id"] for order in body["orders"]] == ["ORD-1001"]
    assert chat["orders"].calls == [(AYU, "ORD-1001"), (AYU, "ORD-1003")]


def test_photo_route_offers_no_tools(chat):
    from tests.test_chat import SAMPLE_PHOTO  # noqa: PLC0415
    chat["script"] = [{"text": json.dumps({"status": "unclear_image", "product_id": None, "candidate_ids": [],
                                           "visible_label": None, "observation": "blurry"})}]
    chat["client"].post("/chat/image", data={"payload": json.dumps({"message": "ORD-1001?"})},
                        files={"image": ("p.png", SAMPLE_PHOTO, "image/png")})
    assert all("tools" not in request for request in chat["requests"])


# --- Units: validation, guards, logging ---

@pytest.mark.parametrize("raw, expected", [(" ord-1001 ", "ORD-1001"), ("ORD-12345678", "ORD-12345678")])
def test_order_id_is_normalized(raw, expected):
    assert OrderStatusArgs.model_validate_json(json.dumps({"order_id": raw})).order_id == expected


def test_failure_priority_and_found_orders_win():
    unavailable = ToolResult(outcome="unavailable", order_id="ORD-1001")
    missing = ToolResult(outcome="not_found", order_id="ORD-9999")
    assert order_failure_response([missing, unavailable]).requires_human is True
    assert order_failure_response([missing, ToolResult(outcome="found", order_id="ORD-1001", order=ORDER)]) is None
    assert order_failure_response([ToolResult(outcome="invalid_arguments")]) is None


def test_mentions_are_matched_case_insensitively():
    reply_ = ChatResponse(**{**ORDER_REPLY, "answer": "ord-1001 sedang dikirim"})
    found = [ToolResult(outcome="found", order_id="ORD-1001", order=ORDER)]
    assert verified_order_response(reply_, found).orders == [ORDER]
    assert verified_order_response(reply_, []) is None


def test_logs_hold_outcomes_but_no_order_data(caplog):
    caplog.set_level(logging.INFO, logger="app.tools")
    result = asyncio.run(get_order_status(FakeOrders(), AYU, '{"order_id": "ORD-1001"}'))
    assert result.outcome == "found"
    logged = caplog.text
    assert "outcome=found" in logged
    assert not any(secret in logged for secret in ("ORD-1001", "DemoExpress", "DX-TEST", str(AYU) + " "))


def test_customer_records_stay_out_of_the_knowledge_sources():
    root = Path(__file__).resolve().parent.parent
    for path in (root / "knowledge").rglob("*"):
        if path.is_file() and path.suffix in {".md", ".json"}:
            text = path.read_text(errors="ignore")
            assert "ORD-100" not in text and "@example.test" not in text


# --- Integration: the real local PostgreSQL, when running (scripts/dev_postgres.sh) ---

def database_ready() -> bool:
    try:
        with psycopg.connect(default_url("saas_app_reader"), connect_timeout=2) as connection:
            return connection.execute("SELECT count(*) FROM orders").fetchone()[0] > 0
    except psycopg.Error:
        return False


needs_db = pytest.mark.skipif(not database_ready(), reason="local PostgreSQL not running or not seeded")


@needs_db
def test_postgres_scopes_orders_to_the_owner(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    repository = PostgresOrders(app_database_url())
    customers = {row["handle"]: row["id"] for row in asyncio.run(repository.customers())}
    own = asyncio.run(repository.order_status(customers["ayu"], "ORD-1001"))
    assert own.status == "shipped" and own.shipment.status == "in_transit"
    assert own.shipment.shipped_at.isoformat() == "2026-12-11T07:00:00+00:00"
    assert [item.name for item in own.items] == ["DemoPrint TP-58 thermal printer", "Thermal paper 58 mm (10 rolls)"]
    assert "shipping_address" not in own.model_dump()
    assert asyncio.run(repository.order_status(customers["budi"], "ORD-1001")) is None
    assert asyncio.run(repository.order_status(customers["ayu"], "ORD-9999")) is None
    returned = asyncio.run(repository.order_status(customers["ayu"], "ORD-1002"))
    assert returned.status == "delivered" and returned.returns[0].status == "requested"


@needs_db
def test_app_role_cannot_write():
    with psycopg.connect(default_url("saas_app_reader")) as connection:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            connection.execute("UPDATE orders SET status = 'cancelled'")


def test_unreachable_database_raises_unavailable():
    repository = PostgresOrders("postgresql://nobody@/none?host=/nonexistent&port=1", connect_timeout=1)
    with pytest.raises(DatabaseUnavailable):
        asyncio.run(repository.order_status(AYU, "ORD-1001"))


def test_forced_lookup_on_fireworks_drops_the_json_schema_for_that_call_only(chat):
    sign_in(chat, "ayu")
    chat["script"] = [call(), reply(ORDER_REPLY)]
    ask(chat)
    first, second = chat["requests"]
    if chat["provider"] == "fireworks":
        assert "response_format" not in first and second["response_format"]["json_schema"]["strict"] is True
    else:
        assert first["text"]["format"]["strict"] is True


@pytest.mark.parametrize("message, expected", [
    ("Where is my order ORD-1001?", "the order system is unavailable"),
    ("Pesanan ORD-1001 saya sudah sampai mana?", "sistem pesanan sedang tidak bisa diakses"),
])
def test_fixed_order_replies_follow_the_customer_language(chat, message, expected):
    sign_in(chat, "ayu")
    chat["orders"].down = True
    chat["script"] = [call()]
    assert expected in ask(chat, message)["answer"]


def test_english_customer_gets_english_not_found(chat):
    sign_in(chat, "budi")
    chat["script"] = [call()]
    assert ask(chat, "When will ORD-1001 be shipped?")["answer"].startswith("I couldn’t find order ORD-1001")


def test_model_invented_order_number_is_never_queried(chat):
    sign_in(chat, "ayu")
    chat["script"] = [call(arguments='{"order_id": "ORD-0000"}'), reply(GENERAL_REPLY)]
    body = ask(chat, "klo mau ganti ke web mode gimana kak?")
    assert chat["orders"].calls == []
    assert tool_outputs(chat, 1)[0]["outcome"] == "invalid_arguments"
    assert body["intent"] == "general"  # The model answers; no "order not found" reply for a number nobody typed.


def test_order_number_from_an_earlier_customer_message_can_be_looked_up(chat):
    sign_in(chat, "ayu")
    chat["script"] = [call(), reply(ORDER_REPLY)]
    response = chat["client"].post("/chat", json={
        "message": "Kapan sampainya?",
        "history": [{"role": "user", "content": "Pesanan saya ORD-1001"},
                    {"role": "assistant", "content": "Baik, ada yang bisa dibantu?"}]})
    assert response.json()["intent"] == "order" and chat["orders"].calls == [(AYU, "ORD-1001")]


def test_order_numbers_written_by_the_assistant_do_not_count(chat):
    sign_in(chat, "budi")
    chat["script"] = [call(), reply(GENERAL_REPLY)]
    chat["client"].post("/chat", json={
        "message": "Yang tadi statusnya apa?",
        "history": [{"role": "user", "content": "Halo"}, {"role": "assistant", "content": "Contoh: ORD-1001"}]})
    assert chat["orders"].calls == []
