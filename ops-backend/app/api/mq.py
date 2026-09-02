from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_system_admin
from app.models.mq import MQPublishBatch, MQPublishItem
from app.schemas.common import ApiResponse
from app.schemas.mq import MQPublishCreate
from app.services.mq_publish_service import batch_dict, create_batch, preview_payloads, request_stop, start_batch, validate_mq_settings


router = APIRouter(prefix="/api/v1/mq-publish", tags=["应用工具 - MQ 消息批量投递"])


@router.get("/defaults")
def defaults(_=Depends(require_system_admin)):
    try:
        validate_mq_settings()
        configured = True
        message = "RabbitMQ 连接已配置"
    except ValueError as exc:
        configured = False
        message = str(exc)
    return ApiResponse.ok(data={"configured": configured, "message": message, "exchange_name": "amq.default", "interval_seconds": 0.5, "delivery_mode": 2})


@router.post("/preview")
def preview(data: MQPublishCreate, _=Depends(require_system_admin)):
    try:
        return ApiResponse.ok(data=preview_payloads(data.payload_mode, data.messages_content, data.message_template))
    except ValueError as exc:
        return ApiResponse.error(str(exc))


@router.get("")
def list_batches(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), _=Depends(require_system_admin)):
    query = db.query(MQPublishBatch)
    total = query.count()
    batches = query.order_by(MQPublishBatch.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    batch_ids = [batch.id for batch in batches]
    outcome_counts: dict[int, dict[str, int]] = {}
    if batch_ids:
        rows = db.query(MQPublishItem.batch_id, MQPublishItem.status, func.count(MQPublishItem.id)).filter(
            MQPublishItem.batch_id.in_(batch_ids),
            MQPublishItem.status.in_(("unknown", "interrupted")),
        ).group_by(MQPublishItem.batch_id, MQPublishItem.status).all()
        for batch_id, status, count in rows:
            outcome_counts.setdefault(batch_id, {})[status] = count
    return ApiResponse.ok(data={"total": total, "items": [batch_dict(db, batch, outcome_counts=outcome_counts.get(batch.id, {})) for batch in batches]})


@router.get("/{batch_id}")
def get_batch(batch_id: int, db: Session = Depends(get_db), _=Depends(require_system_admin)):
    batch = db.query(MQPublishBatch).filter(MQPublishBatch.id == batch_id).first()
    if not batch:
        return ApiResponse.error("投递批次不存在")
    return ApiResponse.ok(data=batch_dict(db, batch, include_items=True))


@router.post("")
def publish(data: MQPublishCreate, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    try:
        batch = create_batch(db, data, current_user)
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    db.commit()
    db.refresh(batch)
    start_batch(batch.id)
    return ApiResponse.ok(data=batch_dict(db, batch), msg=f"已创建投递批次，共 {batch.total_count} 条消息")


@router.post("/{batch_id}/stop")
def stop(batch_id: int, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    batch = db.query(MQPublishBatch).filter(MQPublishBatch.id == batch_id).first()
    if not batch:
        return ApiResponse.error("投递批次不存在")
    try:
        count = request_stop(db, batch, current_user.id)
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    db.commit()
    db.refresh(batch)
    return ApiResponse.ok(data=batch_dict(db, batch, include_items=True), msg=f"已停止 {count} 条后续消息")
