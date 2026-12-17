"""get_order_status: a read-only, customer-scoped order lookup exposed to the model as a tool."""

import logging
import time
from datetime import date, datetime
from typing import Annotated, Literal, Protocol

import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints, ValidationError

ORDER_ID_PATTERN = r"^ORD-[0-9]{4,8}$"
UTC_SESSION = "-c TimeZone=UTC"  # Timestamps reach the model and UI in UTC, whatever the server locale.
log = logging.getLogger("app.tools")


class OrderStatusArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    order_id: Annotated[str, BeforeValidator(lambda v: v.strip().upper() if isinstance(v, str) else v),
                        StringConstraints(pattern=ORDER_ID_PATTERN)]


class OrderItem(BaseModel):
    name: str
    quantity: int


class Shipment(BaseModel):
    carrier: str
    tracking_number: str
    status: Literal["label_created", "in_transit", "out_for_delivery", "delivered", "exception"]
    shipped_at: datetime | None
    estimated_delivery: date | None
    delivered_at: datetime | None


class ReturnStatus(BaseModel):
    status: Literal["requested", "approved", "received", "refunded", "rejected"]
    requested_at: datetime


class OrderStatus(BaseModel):
    """Everything the model and UI may see. Address, email, phone and internal IDs are never selected."""
    order_id: str
    status: Literal["pending_payment", "processing", "shipped", "delivered", "cancelled"]
    placed_at: datetime
    total_idr: int
    items: list[OrderItem]
    shipment: Shipment | None
    returns: list[ReturnStatus]


class ToolResult(BaseModel):
    outcome: Literal["found", "not_found", "invalid_arguments", "unknown_tool", "unavailable", "not_signed_in"]
    order_id: str | None = None
    order: OrderStatus | None = None
    detail: str | None = None

    def for_model(self) -> str:
        return self.model_dump_json(exclude_none=True)


class OrderRepository(Protocol):
    async def order_status(self, customer_id: int, order_id: str) -> OrderStatus | None: ...


ORDER_SQL = """
SELECT o.id, o.order_number, o.status, o.placed_at, o.total_idr
FROM orders o
WHERE o.order_number = %(order_id)s AND o.customer_id = %(customer_id)s
"""
ITEMS_SQL = """
SELECT p.name, i.quantity FROM order_items i JOIN products p ON p.id = i.product_id
WHERE i.order_id = %(id)s ORDER BY p.name
"""
SHIPMENT_SQL = """
SELECT carrier, tracking_number, status, shipped_at, estimated_delivery, delivered_at FROM shipments WHERE order_id = %(id)s
"""
RETURNS_SQL = "SELECT status, requested_at FROM returns WHERE order_id = %(id)s ORDER BY requested_at"


class DatabaseUnavailable(Exception):
    pass


class PostgresOrders:
    def __init__(self, url: str, connect_timeout: int = 3):
        self.url = url
        self.connect_timeout = connect_timeout

    async def order_status(self, customer_id: int, order_id: str) -> OrderStatus | None:
        try:
            async with await psycopg.AsyncConnection.connect(
                    self.url, connect_timeout=self.connect_timeout, row_factory=dict_row, options=UTC_SESSION) as connection:
                # Ownership is part of the WHERE clause: another customer's order is indistinguishable from a missing one.
                order = await (await connection.execute(
                    ORDER_SQL, {"order_id": order_id, "customer_id": customer_id})).fetchone()
                if order is None:
                    return None
                ref = {"id": order["id"]}
                items = await (await connection.execute(ITEMS_SQL, ref)).fetchall()
                shipment = await (await connection.execute(SHIPMENT_SQL, ref)).fetchone()
                returns = await (await connection.execute(RETURNS_SQL, ref)).fetchall()
        except psycopg.Error as error:
            raise DatabaseUnavailable(type(error).__name__) from None
        return OrderStatus(order_id=order["order_number"], status=order["status"], placed_at=order["placed_at"],
                           total_idr=order["total_idr"], items=[OrderItem(**row) for row in items],
                           shipment=Shipment(**shipment) if shipment else None,
                           returns=[ReturnStatus(**row) for row in returns])

    async def customers(self) -> list[dict]:
        try:
            async with await psycopg.AsyncConnection.connect(
                    self.url, connect_timeout=self.connect_timeout, row_factory=dict_row, options=UTC_SESSION) as connection:
                return await (await connection.execute(
                    "SELECT id, handle, display_name FROM customers ORDER BY handle")).fetchall()
        except psycopg.Error as error:
            raise DatabaseUnavailable(type(error).__name__) from None


async def get_order_status(repository: OrderRepository, customer_id: int | None, arguments: str,
                           customer_order_ids: frozenset[str] | None = None) -> ToolResult:
    """customer_id comes from the server session; customer_order_ids from the customer's own messages."""
    started = time.monotonic()
    result = await _lookup(repository, customer_id, arguments, customer_order_ids)
    # Outcome and timing only: no order IDs, arguments, or customer data in logs.
    log.info("tool=get_order_status outcome=%s ms=%d", result.outcome, (time.monotonic() - started) * 1000)
    return result


async def _lookup(repository, customer_id, arguments, customer_order_ids) -> ToolResult:
    try:
        args = OrderStatusArgs.model_validate_json(arguments)
    except ValidationError:
        return ToolResult(outcome="invalid_arguments", detail="order_id must look like ORD-1234.")
    if customer_order_ids is not None and args.order_id not in customer_order_ids:
        # The model invented or guessed a number; nothing is queried.
        return ToolResult(outcome="invalid_arguments",
                          detail="Only order numbers the customer wrote can be looked up. Ask the customer for it.")
    if customer_id is None:
        return ToolResult(outcome="not_signed_in", order_id=args.order_id)
    try:
        order = await repository.order_status(customer_id, args.order_id)
    except DatabaseUnavailable:
        return ToolResult(outcome="unavailable", order_id=args.order_id)
    if order is None:
        return ToolResult(outcome="not_found", order_id=args.order_id)
    return ToolResult(outcome="found", order_id=args.order_id, order=order)
