-- Step 06: fictional commerce data for read-only order tools. Never loaded into the RAG index.
CREATE TABLE customers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    handle text NOT NULL UNIQUE CHECK (handle ~ '^[a-z][a-z0-9-]{1,30}$'),
    display_name text NOT NULL,
    email text NOT NULL UNIQUE,
    phone text,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE products (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sku text NOT NULL UNIQUE,
    name text NOT NULL,
    price_idr integer NOT NULL CHECK (price_idr >= 0)
);

CREATE TABLE orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_number text NOT NULL UNIQUE CHECK (order_number ~ '^ORD-[0-9]{4,8}$'),
    customer_id bigint NOT NULL REFERENCES customers (id),
    status text NOT NULL CHECK (status IN ('pending_payment', 'processing', 'shipped', 'delivered', 'cancelled')),
    placed_at timestamptz NOT NULL,
    shipping_address text NOT NULL,
    total_idr integer NOT NULL CHECK (total_idr >= 0)
);
CREATE INDEX orders_customer_id_idx ON orders (customer_id);

CREATE TABLE order_items (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id bigint NOT NULL REFERENCES orders (id),
    product_id bigint NOT NULL REFERENCES products (id),
    quantity integer NOT NULL CHECK (quantity > 0),
    unit_price_idr integer NOT NULL CHECK (unit_price_idr >= 0),
    UNIQUE (order_id, product_id)
);

CREATE TABLE shipments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id bigint NOT NULL UNIQUE REFERENCES orders (id),
    carrier text NOT NULL,
    tracking_number text NOT NULL,
    status text NOT NULL CHECK (status IN ('label_created', 'in_transit', 'out_for_delivery', 'delivered', 'exception')),
    shipped_at timestamptz,
    estimated_delivery date,
    delivered_at timestamptz
);

CREATE TABLE returns (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id bigint NOT NULL REFERENCES orders (id),
    status text NOT NULL CHECK (status IN ('requested', 'approved', 'received', 'refunded', 'rejected')),
    reason text NOT NULL,
    requested_at timestamptz NOT NULL,
    resolved_at timestamptz
);
CREATE INDEX returns_order_id_idx ON returns (order_id);
