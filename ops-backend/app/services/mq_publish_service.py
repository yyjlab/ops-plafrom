import base64
import hashlib
import json
import logging
import threading
import time
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, build_opener

from sqlalchemy import func

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings
from app.core.timezone import beijing_now, format_datetime
from app.db.session import SessionLocal
from app.models.mq import MQPublishBatch, MQPublishItem


_worker_lock = threading.Lock()
_work_available = threading.Event()
_worker_thread: threading.Thread | None = None
logger = logging.getLogger(__name__)


def _cipher() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode("utf-8")).digest())
    return Fernet(key)


def _encrypt(value: str) -> str:
    return _cipher().encrypt(value.encode("utf-8")).decode("utf-8")


def _decrypt(value: str) -> str:
    try:
        return _cipher().decrypt(value.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("消息内容无法解密，请确认 SECRET_KEY 未变更") from exc


def validate_mq_settings() -> None:
    if not settings.rabbitmq_management_url or not settings.rabbitmq_username or not settings.rabbitmq_password:
        raise ValueError("未配置 RabbitMQ Management 地址、账号或密码")
    if not settings.rabbitmq_management_url.startswith(("http://", "https://")):
        raise ValueError("RABBITMQ_MANAGEMENT_URL 必须以 http:// 或 https:// 开头")


def build_payloads(payload_mode: str, messages_content: str, message_template: str) -> list[str]:
    lines = [line.strip() for line in messages_content.splitlines() if line.strip()]
    if not lines:
        raise ValueError("请至少输入一条消息")
    if len(lines) > 2000:
        raise ValueError("单批最多投递 2000 条消息")
    payloads = []
    for index, line in enumerate(lines, start=1):
        try:
            if payload_mode == "raw":
                value = json.loads(line)
            else:
                line_json = json.dumps(line, ensure_ascii=False)
                rendered = message_template.replace("{{line_json}}", line_json).replace("{{line}}", line_json[1:-1])
                value = json.loads(rendered)
            payloads.append(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"第 {index} 行消息格式错误：{exc}") from exc
    return payloads


def preview_payloads(payload_mode: str, messages_content: str, message_template: str) -> dict:
    payloads = build_payloads(payload_mode, messages_content, message_template)
    return {"total_count": len(payloads), "preview": payloads[:5]}


def create_batch(db, data, user) -> MQPublishBatch:
    validate_mq_settings()
    payloads = build_payloads(data.payload_mode, data.messages_content, data.message_template)
    batch = MQPublishBatch(
        exchange_name=data.exchange_name,
        routing_key=data.routing_key,
        headers_json=data.headers_json,
        payload_mode=data.payload_mode,
        message_template=data.message_template,
        interval_milliseconds=round(data.interval_seconds * 1000),
        delivery_mode=data.delivery_mode,
        total_count=len(payloads),
        created_by=user.id,
        created_name=user.username,
        create_user=user.id,
        update_user=user.id,
    )
    db.add(batch)
    db.flush()
    for sequence, payload in enumerate(payloads, start=1):
        db.add(MQPublishItem(
            batch_id=batch.id,
            sequence=sequence,
            payload_encrypted=_encrypt(payload),
            payload_hash=hashlib.sha256(payload.encode("utf-8")).hexdigest(),
            create_user=user.id,
            update_user=user.id,
        ))
    return batch


def batch_dict(db, batch: MQPublishBatch, include_items: bool = False, outcome_counts: dict[str, int] | None = None) -> dict:
    if outcome_counts is None:
        outcome_counts = dict(
            db.query(MQPublishItem.status, func.count(MQPublishItem.id))
            .filter(MQPublishItem.batch_id == batch.id, MQPublishItem.status.in_(("unknown", "interrupted")))
            .group_by(MQPublishItem.status)
            .all()
        )
    data = {
        "id": batch.id,
        "exchange_name": batch.exchange_name,
        "routing_key": batch.routing_key,
        "headers_json": batch.headers_json,
        "payload_mode": batch.payload_mode,
        "message_template": batch.message_template,
        "interval_seconds": batch.interval_milliseconds / 1000,
        "delivery_mode": batch.delivery_mode,
        "status": batch.status,
        "total_count": batch.total_count,
        "success_count": batch.success_count,
        "failure_count": batch.failure_count,
        "unknown_count": outcome_counts.get("unknown", 0),
        "interrupted_count": outcome_counts.get("interrupted", 0),
        "created_name": batch.created_name,
        "started_at": format_datetime(batch.started_at),
        "finished_at": format_datetime(batch.finished_at),
        "create_time": format_datetime(batch.create_time),
    }
    if include_items:
        items = db.query(MQPublishItem).filter(MQPublishItem.batch_id == batch.id).order_by(MQPublishItem.sequence.asc()).all()
        data["items"] = [{
            "id": item.id,
            "sequence": item.sequence,
            "payload_hash": item.payload_hash,
            "status": item.status,
            "http_status": item.http_status,
            "routed": item.routed,
            "response_message": item.response_message,
            "finished_at": format_datetime(item.finished_at),
        } for item in items]
    return data


def start_batch(batch_id: int) -> None:
    del batch_id  # The single worker always picks the oldest queued batch from storage.
    global _worker_thread
    _work_available.set()
    with _worker_lock:
        if _worker_thread and _worker_thread.is_alive():
            return
        _worker_thread = threading.Thread(target=_worker_loop, daemon=True, name="mq-publish-worker")
        _worker_thread.start()


def request_stop(db, batch: MQPublishBatch, user_id: int) -> int:
    now = beijing_now()
    count = db.query(MQPublishItem).filter(
        MQPublishItem.batch_id == batch.id,
        MQPublishItem.status == "queued",
    ).update({
        MQPublishItem.status: "stopped",
        MQPublishItem.response_message: "已停止后续投递",
        MQPublishItem.finished_at: now,
        MQPublishItem.update_user: user_id,
    }, synchronize_session=False)
    if not count:
        raise ValueError("没有可停止的后续消息")
    # Whichever side wins this conditional update owns the transition: a stopped
    # queued batch can never be changed back to running by the worker.
    if db.query(MQPublishBatch).filter(
        MQPublishBatch.id == batch.id,
        MQPublishBatch.status == "queued",
    ).update({
        MQPublishBatch.status: "stopped",
        MQPublishBatch.finished_at: now,
        MQPublishBatch.update_user: user_id,
    }, synchronize_session=False):
        return count
    db.query(MQPublishBatch).filter(
        MQPublishBatch.id == batch.id,
        MQPublishBatch.status == "running",
    ).update({
        MQPublishBatch.status: "stopping",
        MQPublishBatch.update_user: user_id,
    }, synchronize_session=False)
    return count


def _stop_requested(db, batch: MQPublishBatch) -> bool:
    db.commit()
    db.refresh(batch)
    return batch.status != "running"


def _publish(batch: MQPublishBatch, payload: str) -> tuple[int, str, str]:
    url = f"{settings.rabbitmq_management_url.rstrip('/')}/api/exchanges/{quote(settings.rabbitmq_vhost, safe='')}/{quote(batch.exchange_name, safe='')}/publish"
    properties = {"delivery_mode": batch.delivery_mode, "headers": json.loads(batch.headers_json)}
    body = json.dumps({"properties": properties, "routing_key": batch.routing_key, "payload": payload, "payload_encoding": "string"}, ensure_ascii=False).encode("utf-8")
    auth = base64.b64encode(f"{settings.rabbitmq_username}:{settings.rabbitmq_password}".encode("utf-8")).decode("ascii")
    request = Request(url, data=body, method="POST", headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"})
    try:
        with build_opener().open(request, timeout=settings.rabbitmq_timeout_seconds) as response:
            content = response.read().decode("utf-8", errors="replace")
            routed = bool(json.loads(content).get("routed"))
            return response.status, "success" if routed else "failed", "已路由到目标队列" if routed else "消息未路由到目标队列"
    except HTTPError as exc:
        return exc.code, "failed", exc.read().decode("utf-8", errors="replace")[:1000] or str(exc.reason)
    except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return 0, "unknown", f"无法确认 RabbitMQ 是否已接收消息：{exc}"[:1000]


def _recalculate(db, batch: MQPublishBatch) -> None:
    items = db.query(MQPublishItem).filter(MQPublishItem.batch_id == batch.id).all()
    batch.success_count = sum(item.status == "success" for item in items)
    batch.failure_count = sum(item.status == "failed" for item in items)
    unknown_count = sum(item.status == "unknown" for item in items)
    interrupted_count = sum(item.status == "interrupted" for item in items)
    active = any(item.status in {"queued", "running"} for item in items)
    if active:
        if batch.status != "stopping":
            batch.status = "running"
        return
    if unknown_count:
        batch.status = "uncertain"
    elif interrupted_count:
        batch.status = "interrupted"
    elif batch.status == "stopping":
        batch.status = "stopped"
    elif batch.failure_count == 0:
        batch.status = "success"
    elif batch.success_count:
        batch.status = "partial"
    else:
        batch.status = "failed"
    batch.finished_at = batch.finished_at or beijing_now()


def _interrupt_unfinished_items(db, batch: MQPublishBatch, reason: str) -> None:
    now = beijing_now()
    db.query(MQPublishItem).filter(
        MQPublishItem.batch_id == batch.id,
        MQPublishItem.status == "running",
    ).update({
        MQPublishItem.status: "unknown",
        MQPublishItem.response_message: f"{reason}；无法确认该消息是否已到达 RabbitMQ，请勿直接重复投递",
        MQPublishItem.finished_at: now,
    }, synchronize_session=False)
    db.query(MQPublishItem).filter(
        MQPublishItem.batch_id == batch.id,
        MQPublishItem.status == "queued",
    ).update({
        MQPublishItem.status: "interrupted",
        MQPublishItem.response_message: f"{reason}；消息未继续下发，请重新新建批次",
        MQPublishItem.finished_at: now,
    }, synchronize_session=False)
    _recalculate(db, batch)


def _run_batch(batch_id: int) -> None:
    db = SessionLocal()
    batch = None
    try:
        claimed = db.query(MQPublishBatch).filter(
            MQPublishBatch.id == batch_id,
            MQPublishBatch.status == "queued",
        ).update({
            MQPublishBatch.status: "running",
            MQPublishBatch.started_at: beijing_now(),
        }, synchronize_session=False)
        db.commit()
        if not claimed:
            return
        batch = db.query(MQPublishBatch).filter(MQPublishBatch.id == batch_id).first()
        if not batch:
            return
        try:
            items = db.query(MQPublishItem).filter(MQPublishItem.batch_id == batch.id).order_by(MQPublishItem.sequence.asc()).all()
            for index, item in enumerate(items):
                if _stop_requested(db, batch):
                    break
                # Claim the row atomically so a concurrent stop cannot mark it stopped
                # between the status check and the actual RabbitMQ request.
                claimed = db.query(MQPublishItem).filter(
                    MQPublishItem.id == item.id,
                    MQPublishItem.status == "queued",
                ).update({MQPublishItem.status: "running"}, synchronize_session=False)
                db.commit()
                if not claimed:
                    continue
                db.refresh(item)
                http_status, outcome, message = _publish(batch, _decrypt(item.payload_encrypted))
                item.http_status, item.response_message, item.finished_at = http_status or None, message, beijing_now()
                item.status = outcome
                item.routed = 1 if outcome == "success" else 0 if outcome == "failed" else None
                if outcome == "success":
                    batch.success_count += 1
                elif outcome == "failed":
                    batch.failure_count += 1
                db.commit()
                if index < len(items) - 1:
                    deadline = time.monotonic() + batch.interval_milliseconds / 1000
                    while time.monotonic() < deadline:
                        if _stop_requested(db, batch):
                            break
                        time.sleep(min(0.1, max(0, deadline - time.monotonic())))
                    if _stop_requested(db, batch):
                        break
            _recalculate(db, batch)
            db.commit()
        except Exception as exc:
            db.rollback()
            batch = db.query(MQPublishBatch).filter(MQPublishBatch.id == batch_id).first()
            if batch:
                _interrupt_unfinished_items(db, batch, "投递任务异常中断")
                db.commit()
            logger.exception("MQ publish batch %s failed unexpectedly: %s", batch_id, exc)
    finally:
        db.close()


def _next_queued_batch_id() -> int | None:
    db = SessionLocal()
    try:
        row = db.query(MQPublishBatch.id).filter(MQPublishBatch.status == "queued").order_by(MQPublishBatch.id.asc()).first()
        return row[0] if row else None
    finally:
        db.close()


def _worker_loop() -> None:
    while True:
        _work_available.wait()
        _work_available.clear()
        try:
            while True:
                batch_id = _next_queued_batch_id()
                if batch_id is None:
                    break
                _run_batch(batch_id)
        except Exception:
            # Keep the singleton worker alive through temporary database errors.
            logger.exception("MQ publish worker loop failed")
            time.sleep(1)
            _work_available.set()


def cleanup_expired_batches() -> int:
    cutoff = beijing_now() - timedelta(days=settings.mq_publish_retention_days)
    db = SessionLocal()
    try:
        terminal_statuses = ("success", "partial", "failed", "stopped", "uncertain", "interrupted")
        batch_ids = [row[0] for row in db.query(MQPublishBatch.id).filter(
            MQPublishBatch.create_time < cutoff,
            MQPublishBatch.status.in_(terminal_statuses),
        ).all()]
        if not batch_ids:
            return 0
        db.query(MQPublishItem).filter(MQPublishItem.batch_id.in_(batch_ids)).delete(synchronize_session=False)
        deleted = db.query(MQPublishBatch).filter(MQPublishBatch.id.in_(batch_ids)).delete(synchronize_session=False)
        db.commit()
        return deleted
    finally:
        db.close()


def recover_interrupted_batches() -> int:
    """Mark in-memory work as terminal after an application restart.

    This worker is process-local, so resuming blindly after a restart could duplicate a
    message that was already accepted by RabbitMQ before the process exited.
    """
    db = SessionLocal()
    try:
        batches = db.query(MQPublishBatch).filter(
            MQPublishBatch.status.in_(("queued", "running", "stopping")),
        ).all()
        for batch in batches:
            _interrupt_unfinished_items(db, batch, "运维平台服务重启")
        db.commit()
        if batches:
            logger.warning("Marked %s MQ publish batches as interrupted after startup", len(batches))
        return len(batches)
    except Exception:
        db.rollback()
        logger.exception("Failed to recover interrupted MQ publish batches")
        return 0
    finally:
        db.close()
