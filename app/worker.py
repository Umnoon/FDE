"""Publishes outbox jobs to RabbitMQ and sends the refunds.

Run: python -m app.worker      (several copies may run at once)

The queue only says "look at refund N". The ledger decides whether anything
happens, so a lost, late or repeated message cannot move money twice.
"""
import logging
import os
import socket
import time

import pika
import psycopg

from app.refunds import ledger
from app.refunds.payments import NotPaid, Provider, Refused, Unknown

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://support:local-dev-only@127.0.0.1:5433/support")
RABBITMQ_URL = os.environ.get("RABBITMQ_URL", "amqp://guest:guest@127.0.0.1:5672/%2F")
PAYMENTS_URL = os.environ.get("PAYMENTS_URL", "http://127.0.0.1:9000")
QUEUE = os.environ.get("QUEUE_NAME", "refunds")
PAYMENT_TIMEOUT = float(os.environ.get("PAYMENT_TIMEOUT", "5"))
# Must be longer than the three provider calls one attempt can make.
LEASE_SECONDS = int(os.environ.get("LEASE_SECONDS", "60"))
BACKOFF_SECONDS = float(os.environ.get("BACKOFF_SECONDS", "5"))

log = logging.getLogger("worker")


def already_paid(provider, refund) -> str | None:
    """The provider's refund ID, None if it has no refund for this order."""
    found = provider.find(refund["tenant"], refund["order_id"])
    if not found:
        return None
    if len(found) == 1 and found[0]["amount_bdt"] == refund["amount_bdt"]:
        return found[0]["refund_id"]
    raise Refused(f"provider shows {len(found)} refund(s) that do not match ours")


def process(conn, refund_id: int, worker: str, provider: Provider) -> str:
    """Make one attempt at a refund and return what happened."""
    refund = ledger.claim(conn, refund_id, worker, LEASE_SECONDS)
    if refund is None:
        return "skipped"  # finished, not approved, or another worker has it
    delay = BACKOFF_SECONDS * 2 ** (refund["attempts"] - 1)
    try:
        # Always ask first: an earlier attempt may have paid and not recorded it.
        paid = already_paid(provider, refund)
        if paid is None:
            try:
                paid = provider.send(refund["tenant"], refund["order_id"],
                                     refund["amount_bdt"],
                                     ledger.idempotency_key(refund))
            except Unknown:
                paid = already_paid(provider, refund)
                if paid is None:
                    raise
    except (NotPaid, Unknown) as e:
        state = ledger.release(conn, refund_id, worker,
                               f"{type(e).__name__}: {e}", delay)
        return state or "skipped"
    except Refused as e:
        ledger.hand_over(conn, refund_id, worker, str(e))
        return "needs_human"
    ledger.mark_succeeded(conn, refund_id, worker, paid)
    return "succeeded"


def publish_due(conn, channel, queue: str, batch: int = 50) -> int:
    """Move due outbox rows to the queue.

    A crash after publishing but before the commit publishes a row twice, which
    is harmless. Marking it first could lose it.
    """
    with conn.transaction():
        rows = conn.execute(
            "SELECT id, refund_id FROM outbox "
            "WHERE published_at IS NULL AND available_at <= now() "
            "ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED", (batch,)).fetchall()
        for outbox_id, refund_id in rows:
            channel.basic_publish(
                "", queue, str(refund_id).encode(),
                pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent),
                mandatory=True)  # with confirms on, this raises if not accepted
            conn.execute("UPDATE outbox SET published_at = now() WHERE id = %s",
                         (outbox_id,))
    return len(rows)


def serve(worker: str):
    provider = Provider(PAYMENTS_URL, PAYMENT_TIMEOUT)
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn, \
            pika.BlockingConnection(pika.URLParameters(RABBITMQ_URL)) as rabbit:
        ledger.create_tables(conn)
        channel = rabbit.channel()
        channel.queue_declare(QUEUE, durable=True)
        channel.confirm_delivery()
        channel.basic_qos(prefetch_count=1)
        log.info("%s listening on %s", worker, QUEUE)

        for method, _, body in channel.consume(QUEUE, inactivity_timeout=0.5):
            ledger.requeue_stuck(conn)
            publish_due(conn, channel, QUEUE)
            if method is None:
                continue
            if body.isdigit():
                result = process(conn, int(body), worker, provider)
                log.info("refund %s: %s", int(body), result)
            # Acknowledge last. If we die before this, RabbitMQ redelivers.
            channel.basic_ack(method.delivery_tag)


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("pika").setLevel(logging.WARNING)
    worker = f"{socket.gethostname()}:{os.getpid()}"
    while True:
        try:
            serve(worker)
        except (psycopg.OperationalError, pika.exceptions.AMQPError) as e:
            # Unacknowledged messages return to the queue with the connection.
            log.error("lost a connection, retrying: %r", e)
            time.sleep(2)


if __name__ == "__main__":
    main()
