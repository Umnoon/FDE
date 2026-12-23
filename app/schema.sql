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
