-- Fictional development data. Re-running is safe: existing rows are kept unchanged.
INSERT INTO customers (handle, display_name, email, phone) VALUES
    ('ayu', 'Ayu (demo)', 'ayu@example.test', '+62-800-0000-0001'),
    ('budi', 'Budi (demo)', 'budi@example.test', '+62-800-0000-0002'),
    ('citra', 'Citra (demo, no orders)', 'citra@example.test', NULL)
ON CONFLICT (handle) DO NOTHING;

INSERT INTO products (sku, name, price_idr) VALUES
    ('DP-TP58', 'DemoPrint TP-58 thermal printer', 650000),
    ('DP-TP80', 'DemoPrint TP-80 thermal printer', 1150000),
    ('DS-BS100', 'DemoScan BS-100 barcode scanner', 480000),
    ('DC-CD40', 'DemoCash CD-40 cash drawer', 890000),
    ('DP-ROLL58', 'Thermal paper 58 mm (10 rolls)', 75000)
ON CONFLICT (sku) DO NOTHING;

INSERT INTO orders (order_number, customer_id, status, placed_at, shipping_address, total_idr)
SELECT o.order_number, c.id, o.status, o.placed_at, o.shipping_address, o.total_idr
FROM (VALUES
    ('ORD-1001', 'ayu', 'shipped', timestamptz '2026-12-10 03:15:00+00', 'Jl. Contoh No. 1, Jakarta (fictional)', 725000),
    ('ORD-1002', 'ayu', 'delivered', timestamptz '2026-11-20 08:00:00+00', 'Jl. Contoh No. 1, Jakarta (fictional)', 480000),
    ('ORD-1003', 'budi', 'processing', timestamptz '2026-12-15 02:30:00+00', 'Jl. Percobaan No. 2, Bandung (fictional)', 1150000),
    ('ORD-1004', 'budi', 'cancelled', timestamptz '2026-12-01 05:45:00+00', 'Jl. Percobaan No. 2, Bandung (fictional)', 890000),
    ('ORD-1005', 'ayu', 'pending_payment', timestamptz '2026-12-16 11:20:00+00', 'Jl. Contoh No. 1, Jakarta (fictional)', 75000)
) AS o (order_number, handle, status, placed_at, shipping_address, total_idr)
JOIN customers c ON c.handle = o.handle
ON CONFLICT (order_number) DO NOTHING;

INSERT INTO order_items (order_id, product_id, quantity, unit_price_idr)
SELECT o.id, p.id, i.quantity, p.price_idr
FROM (VALUES
    ('ORD-1001', 'DP-TP58', 1), ('ORD-1001', 'DP-ROLL58', 1),
    ('ORD-1002', 'DS-BS100', 1),
    ('ORD-1003', 'DP-TP80', 1),
    ('ORD-1004', 'DC-CD40', 1),
    ('ORD-1005', 'DP-ROLL58', 1)
) AS i (order_number, sku, quantity)
JOIN orders o ON o.order_number = i.order_number
JOIN products p ON p.sku = i.sku
ON CONFLICT (order_id, product_id) DO NOTHING;

INSERT INTO shipments (order_id, carrier, tracking_number, status, shipped_at, estimated_delivery, delivered_at)
SELECT o.id, s.carrier, s.tracking_number, s.status, s.shipped_at, s.estimated_delivery, s.delivered_at
FROM (VALUES
    ('ORD-1001', 'DemoExpress', 'DX-TEST-0001', 'in_transit', timestamptz '2026-12-11 07:00:00+00', date '2026-12-18', NULL::timestamptz),
    ('ORD-1002', 'DemoExpress', 'DX-TEST-0002', 'delivered', timestamptz '2026-11-21 06:00:00+00', date '2026-11-24', timestamptz '2026-11-23 09:30:00+00')
) AS s (order_number, carrier, tracking_number, status, shipped_at, estimated_delivery, delivered_at)
JOIN orders o ON o.order_number = s.order_number
ON CONFLICT (order_id) DO NOTHING;

INSERT INTO returns (order_id, status, reason, requested_at)
SELECT o.id, 'requested', 'Scanner does not read 2D codes (fictional)', timestamptz '2026-12-02 04:00:00+00'
FROM orders o
WHERE o.order_number = 'ORD-1002'
  AND NOT EXISTS (SELECT FROM returns r WHERE r.order_id = o.id);
