-- The chat server connects as this role: it can read order tables and nothing else.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'saas_app_reader') THEN
        CREATE ROLE saas_app_reader LOGIN;
    END IF;
END
$$;
ALTER ROLE saas_app_reader SET default_transaction_read_only = on;
ALTER ROLE saas_app_reader SET statement_timeout = '2s';
GRANT CONNECT ON DATABASE saas_chatbot TO saas_app_reader;
GRANT USAGE ON SCHEMA public TO saas_app_reader;
GRANT SELECT ON customers, products, orders, order_items, shipments, returns TO saas_app_reader;
