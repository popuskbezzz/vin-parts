-- VIN parts practice: PostgreSQL 18, schema and synthetic catalog.
-- Run in psql while connected to vin_parts_practice: \i vin_parts_db.sql
-- Re-running this initial setup preserves existing orders and offer stock.
-- Reference: https://www.postgresql.org/docs/18/ddl-constraints.html
\set ON_ERROR_STOP on
\encoding UTF8

BEGIN;

-- BEGIN_DATABASE_GUARD
DO $guard$
BEGIN
    IF current_database() <> 'vin_parts_practice' THEN
        RAISE EXCEPTION 'Connect to vin_parts_practice before running this file';
    END IF;
END;
$guard$;
-- END_DATABASE_GUARD

CREATE SCHEMA IF NOT EXISTS vin_parts;

CREATE TABLE IF NOT EXISTS vin_parts.configuration (
    configuration_id text PRIMARY KEY,
    description text NOT NULL CHECK (btrim(description) <> '')
);

CREATE TABLE IF NOT EXISTS vin_parts.vehicle (
    vin varchar(17) PRIMARY KEY,
    configuration_id text REFERENCES vin_parts.configuration(configuration_id),
    CONSTRAINT vehicle_vin_format CHECK (
        octet_length(vin) = 17
        AND vin COLLATE "C" ~ '^[A-HJ-NPR-Z0-9]{17}$'
    )
);

CREATE TABLE IF NOT EXISTS vin_parts.category (
    category_id text PRIMARY KEY,
    name text NOT NULL CHECK (btrim(name) <> ''),
    parent_id text,
    is_leaf boolean NOT NULL,
    -- Parents must be non-leaf categories; null parent denotes a root.
    parent_is_leaf boolean NOT NULL DEFAULT false CHECK (NOT parent_is_leaf),
    UNIQUE (category_id, is_leaf),
    FOREIGN KEY (parent_id, parent_is_leaf)
        REFERENCES vin_parts.category(category_id, is_leaf),
    CHECK (parent_id IS NULL OR parent_id <> category_id)
);

CREATE TABLE IF NOT EXISTS vin_parts.part (
    part_id text PRIMARY KEY,
    brand text NOT NULL CHECK (btrim(brand) <> ''),
    article text NOT NULL CHECK (btrim(article) <> ''),
    category_id text NOT NULL,
    -- This fixed flag lets a foreign key enforce a leaf category.
    category_is_leaf boolean NOT NULL DEFAULT true CHECK (category_is_leaf),
    UNIQUE (brand, article),
    FOREIGN KEY (category_id, category_is_leaf)
        REFERENCES vin_parts.category(category_id, is_leaf)
);

CREATE TABLE IF NOT EXISTS vin_parts.fitment (
    configuration_id text NOT NULL REFERENCES vin_parts.configuration(configuration_id),
    part_id text NOT NULL REFERENCES vin_parts.part(part_id),
    confirmed boolean NOT NULL DEFAULT false,
    PRIMARY KEY (configuration_id, part_id)
);

CREATE TABLE IF NOT EXISTS vin_parts.offer (
    offer_id text PRIMARY KEY,
    part_id text NOT NULL REFERENCES vin_parts.part(part_id),
    source text NOT NULL CHECK (source IN ('warehouse', 'supplier')),
    price_kop bigint NOT NULL CHECK (price_kop >= 0),
    available integer NOT NULL CHECK (available >= 0),
    delivery_days integer NOT NULL CHECK (delivery_days >= 0),
    CONSTRAINT warehouse_delivery CHECK (source <> 'warehouse' OR delivery_days = 0)
);

CREATE TABLE IF NOT EXISTS vin_parts.customer_order (
    order_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vin varchar(17) NOT NULL REFERENCES vin_parts.vehicle(vin),
    offer_id text NOT NULL REFERENCES vin_parts.offer(offer_id),
    quantity integer NOT NULL CHECK (quantity > 0),
    -- Capture terms at purchase time, independently of later catalog changes.
    price_kop bigint NOT NULL CHECK (price_kop >= 0),
    delivery_days integer NOT NULL CHECK (delivery_days >= 0),
    source text NOT NULL CHECK (source IN ('warehouse', 'supplier')),
    status text NOT NULL CHECK (status IN ('reserved', 'awaiting_supply')),
    total_kop numeric(30, 0) GENERATED ALWAYS AS
        (price_kop::numeric * quantity) STORED,
    created_at timestamptz NOT NULL DEFAULT current_timestamp,
    CONSTRAINT initial_order_status CHECK (
        (source = 'warehouse' AND status = 'reserved' AND delivery_days = 0)
        OR (source = 'supplier' AND status = 'awaiting_supply')
    )
);

CREATE INDEX IF NOT EXISTS category_parent_idx ON vin_parts.category(parent_id);
CREATE INDEX IF NOT EXISTS part_category_idx ON vin_parts.part(category_id);
CREATE INDEX IF NOT EXISTS offer_part_idx ON vin_parts.offer(part_id);
CREATE INDEX IF NOT EXISTS order_vin_idx ON vin_parts.customer_order(vin);

INSERT INTO vin_parts.configuration VALUES
    ('C1', 'Учебный автомобиль, конфигурация 1'),
    ('C2', 'Учебный автомобиль, конфигурация 2')
ON CONFLICT DO NOTHING;

INSERT INTO vin_parts.vehicle VALUES
    ('XTA00000000000001', 'C1'),
    ('XTA00000000000002', 'C2'),
    ('XTA00000000000003', NULL)
ON CONFLICT DO NOTHING;

INSERT INTO vin_parts.category (category_id, name, parent_id, is_leaf) VALUES
    ('brakes', 'Тормозная система', NULL, false),
    ('front-pads', 'Передние колодки', 'brakes', true),
    ('rear-pads', 'Задние колодки', 'brakes', true)
ON CONFLICT DO NOTHING;

INSERT INTO vin_parts.part (part_id, brand, article, category_id) VALUES
    ('P1', 'Учебный бренд', 'DEMO-A1', 'front-pads'),
    ('P2', 'Учебный бренд', 'DEMO-B1', 'front-pads'),
    ('P3', 'Учебный бренд', 'DEMO-C1', 'rear-pads')
ON CONFLICT DO NOTHING;

INSERT INTO vin_parts.fitment VALUES
    ('C1', 'P1', true), ('C1', 'P2', false),
    ('C1', 'P3', true), ('C2', 'P2', true)
ON CONFLICT DO NOTHING;

INSERT INTO vin_parts.offer VALUES
    ('O1', 'P1', 'warehouse', 350000, 2, 0),
    ('O2', 'P1', 'supplier', 310000, 5, 3),
    ('O3', 'P2', 'warehouse', 260000, 3, 0),
    ('O4', 'P3', 'warehouse', 180000, 0, 0)
ON CONFLICT DO NOTHING;

-- The view exposes confirmed fitments with positive stock.
-- The requested quantity and category must still be applied by a query.
CREATE OR REPLACE VIEW vin_parts.confirmed_offers AS
SELECT v.vin, v.configuration_id, p.category_id, p.part_id, p.brand, p.article,
       o.offer_id, o.source, o.price_kop, o.available, o.delivery_days
FROM vin_parts.vehicle AS v
JOIN vin_parts.fitment AS f
    ON f.configuration_id = v.configuration_id AND f.confirmed
JOIN vin_parts.part AS p ON p.part_id = f.part_id
JOIN vin_parts.offer AS o ON o.part_id = p.part_id
WHERE o.available > 0;

COMMENT ON SCHEMA vin_parts IS
    'Учебный каталог. Данные синтетические; внешние VIN-сервисы не подключены.';
COMMENT ON TABLE vin_parts.customer_order IS
    'Один заказ содержит одно предложение. Оформление с проверкой применимости и уменьшением остатка реализуется отдельной операцией.';

COMMIT;

SELECT 'SCHEMA_AND_DEMO_DATA_READY' AS setup_result;
SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'vin_parts' AND table_type = 'BASE TABLE'
ORDER BY table_name;

SELECT offer_id, article, round(price_kop / 100.0, 2) AS price_rub,
       source, available, delivery_days
FROM vin_parts.confirmed_offers
WHERE vin = 'XTA00000000000001'
  AND category_id = 'front-pads' AND available >= 1
ORDER BY price_kop, delivery_days, offer_id;
