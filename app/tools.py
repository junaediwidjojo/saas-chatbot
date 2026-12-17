"""Tool registry: what the model may request, and the backend dispatcher that decides what actually runs."""

import json
import logging
from dataclasses import dataclass

from app.orders import ORDER_ID_PATTERN, OrderRepository, ToolResult, get_order_status

MAX_TOOL_ROUNDS = 3
MAX_CALLS_PER_ROUND = 3
log = logging.getLogger("app.tools")

GET_ORDER_STATUS = {
    "name": "get_order_status",
    "description": ("Look up the status, items, shipment and return of one order belonging to the signed-in "
                    "customer. The backend decides who is signed in; you only supply the order number."),
    "parameters": {
        "type": "object",
        "properties": {"order_id": {"type": "string", "pattern": ORDER_ID_PATTERN,
                                    "description": "Order number given by the customer: ORD- followed by 4-8 digits."}},
        "required": ["order_id"],
        "additionalProperties": False,
    },
}
TOOLS = [GET_ORDER_STATUS]


def forced_choice(provider: str) -> dict:
    if provider == "fireworks":
        return {"type": "function", "function": {"name": "get_order_status"}}
    return {"type": "function", "name": "get_order_status"}


def provider_tools(provider: str) -> list[dict]:
    if provider == "fireworks":
        return [{"type": "function", "function": {**tool, "strict": True}} for tool in TOOLS]
    return [{"type": "function", **tool, "strict": True} for tool in TOOLS]


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class ToolContext:
    repository: OrderRepository
    customer_id: int | None  # From the server session only.
    customer_order_ids: frozenset[str] | None = None  # Order numbers in the customer's own messages.


async def execute(call: ToolCall, context: ToolContext) -> ToolResult:
    if call.name != "get_order_status":
        log.warning("tool=unknown outcome=unknown_tool")
        return ToolResult(outcome="unknown_tool", detail="Only get_order_status is available.")
    return await get_order_status(context.repository, context.customer_id, call.arguments, context.customer_order_ids)


def call_messages(provider: str, calls: list[ToolCall]) -> list[dict]:
    """Echo the model's tool requests back into the conversation, in the provider's format."""
    if provider == "fireworks":
        return [{"role": "assistant", "content": "", "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}} for c in calls]}]
    return [{"type": "function_call", "call_id": c.id, "name": c.name, "arguments": c.arguments} for c in calls]


def result_message(provider: str, call: ToolCall, result: ToolResult) -> dict:
    content = result.for_model()
    if provider == "fireworks":
        return {"role": "tool", "tool_call_id": call.id, "content": content}
    return {"type": "function_call_output", "call_id": call.id, "output": content}


def parse_calls(raw: list[tuple[str, str, str]]) -> list[ToolCall]:
    return [ToolCall(id=call_id, name=name, arguments=arguments if isinstance(arguments, str) else json.dumps(arguments))
            for call_id, name, arguments in raw]
