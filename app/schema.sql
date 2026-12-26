CREATE TABLE IF NOT EXISTS refunds (
    id                  bigserial PRIMARY KEY,
    tenant              text NOT NULL,
    order_id            text NOT NULL,
    amount_bdt          integer NOT NULL CHECK (amount_bdt > 0),
    state               text NOT NULL CHECK (state IN
        ('pending_approval', 'ready', 'sending', 'succeeded', 'rejected', 'needs_human')),
    claimed_by          text,
    lease_expires_at    timestamptz,
    attempts            integer NOT NULL DEFAULT 0,
    provider_refund_id  text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    -- The rule that stops a second refund for the same order.
    UNIQUE (tenant, order_id)
);

-- Audit trail: every change of state, who made it and when.
CREATE TABLE IF NOT EXISTS refund_events (
    id          bigserial PRIMARY KEY,
    refund_id   bigint NOT NULL REFERENCES refunds,
    actor       text NOT NULL,
    from_state  text,
    to_state    text NOT NULL,
    detail      jsonb NOT NULL DEFAULT '{}',
    at          timestamptz NOT NULL DEFAULT now()
);

-- Jobs waiting to be published to the queue. Written in the same transaction
-- as the state change, so a crash cannot lose one.
CREATE TABLE IF NOT EXISTS outbox (
    id            bigserial PRIMARY KEY,
    refund_id     bigint NOT NULL REFERENCES refunds,
    available_at  timestamptz NOT NULL DEFAULT now(),
    published_at  timestamptz
);

-- The export is loaded here once. Cancellations and address changes are made to
-- this copy, so loading again must never overwrite a row.
CREATE TABLE IF NOT EXISTS orders (
    tenant      text NOT NULL,
    order_id    text NOT NULL,
    phone       text NOT NULL,
    item        text NOT NULL,
    qty         integer NOT NULL,
    total_bdt   integer,
    order_date  date,
    status      text,
    payment     text NOT NULL,
    flags       text[] NOT NULL DEFAULT '{}',
    address     text,
    cancelled_at timestamptz,   -- set only when this system did the cancelling
    PRIMARY KEY (tenant, order_id)
);
CREATE INDEX IF NOT EXISTS orders_owner ON orders (tenant, phone);

CREATE TABLE IF NOT EXISTS handovers (
    id           bigserial PRIMARY KEY,
    tenant       text NOT NULL,
    phone        text NOT NULL,
    order_id     text NOT NULL DEFAULT '',   -- empty: not about one order
    reason       text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    resolved_at  timestamptz
);
-- A repeated request does not open a second ticket.
CREATE UNIQUE INDEX IF NOT EXISTS one_open_handover
    ON handovers (tenant, phone, order_id) WHERE resolved_at IS NULL;

-- Audit trail for everything a customer asked for, refused or not.
CREATE TABLE IF NOT EXISTS action_log (
    id        bigserial PRIMARY KEY,
    actor     text NOT NULL,
    tenant    text NOT NULL,
    phone     text NOT NULL,
    order_id  text NOT NULL DEFAULT '',
    action    text NOT NULL,
    outcome   text NOT NULL,
    reason    text NOT NULL,
    at        timestamptz NOT NULL DEFAULT now()
);

-- One row per delivered message: what came in, what was understood, by whom,
-- under which policy version, and what was answered.
CREATE TABLE IF NOT EXISTS events (
    tenant          text NOT NULL,
    event_id        text NOT NULL,
    phone           text NOT NULL,
    seq             integer NOT NULL,
    sent_at         timestamptz NOT NULL,
    body            text NOT NULL,
    decided_by      text NOT NULL,
    intent          jsonb NOT NULL,
    policy_version  integer,
    response        jsonb NOT NULL,
    latency_ms      integer NOT NULL,
    cost_usd        numeric(12, 8) NOT NULL,
    at              timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant, event_id)
);
CREATE INDEX IF NOT EXISTS events_customer ON events (tenant, phone, seq);

CREATE TABLE IF NOT EXISTS policies (
    tenant          text NOT NULL,
    version         integer NOT NULL,
    effective_from  date NOT NULL,
    body            text NOT NULL,
    rules           jsonb NOT NULL,
    created_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant, version)
);

-- A customer's photo of the item and what the vision model saw in it. It informs
-- the approver and never changes the state of a refund.
CREATE TABLE IF NOT EXISTS refund_photos (
    refund_id   bigint NOT NULL REFERENCES refunds,
    sha256      text NOT NULL,
    mime        text NOT NULL,
    image       bytea NOT NULL,
    damage      text NOT NULL,     -- yes, no, unclear or not_checked
    shows_item  text NOT NULL,     -- yes, no, unclear or not_checked
    model       text NOT NULL,
    at          timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (refund_id, sha256)
);
