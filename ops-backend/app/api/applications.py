from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, get_db, require_system_admin
from app.core.timezone import beijing_now, format_datetime
from app.db.session import engine
from app.models.application import Application, ReleaseBatch, ReleaseItem, ReleaseLog, ReleaseServiceTemplate
from app.schemas.application import ApplicationServiceCreate, ApplicationServiceUpdate, PreReleaseCreate, ReleaseServiceTemplateCreate
from app.schemas.common import ApiResponse
from app.services.release_service import default_interval, get_jenkins_console_tail, parse_jobs, precheck_release, refresh_jenkins_statuses, request_prod_release_stop, start_pre_release, start_prod_release, validate_confirmed_frontend_modes, validate_frontend_build_jobs, validate_pre_jenkins_settings, validate_prod_release_settings
from app.services.release_status_service import ReleaseStatusService

router = APIRouter(prefix="/api/v1", tags=["应用发布"])
_DATABASE_MAPPING_LOCK = "ops-platform:application-database-mapping"


def _service_dict(item: Application) -> dict:
    return {"id": item.id, "service_name": item.name, "project_name": item.project_name or "", "project_owner": item.project_owner or "", "project_group": item.project_group or "", "databases": _split_database_names(item.database_names), "repository_url": item.repository_url or "", "jenkins_url": item.jenkins_url or "", "remark": item.description or "", "create_time": format_datetime(item.create_time), "update_time": format_datetime(item.update_time)}


def _split_database_names(value: str | None) -> list[str]:
    return [name.strip().lower() for name in (value or "").split(",") if name.strip()]


def _duplicate_database_message(
    db: Session,
    database_names: list[str],
    project_group: str,
    excluded_id: int | None = None,
) -> str | None:
    if not database_names:
        return None
    query = db.query(Application).filter(Application.is_deleted == 0)
    if excluded_id is not None:
        query = query.filter(Application.id != excluded_id)
    wanted = set(database_names)
    target_group = project_group.strip()
    for item in query.all():
        duplicates = sorted(wanted.intersection(_split_database_names(item.database_names)))
        existing_group = (item.project_group or "").strip()
        if duplicates and existing_group != target_group:
            return (
                f"数据库 {', '.join(duplicates)} 已关联服务“{item.name}”"
                f"（项目组：{existing_group or '未分配'}），不能关联到项目组“{target_group or '未分配'}”"
            )
    return None


def _acquire_database_mapping_lock(db: Session):
    if db.bind.dialect.name != "mysql":
        return True
    connection = engine.raw_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT GET_LOCK(%s, %s)", (_DATABASE_MAPPING_LOCK, 5))
            acquired = cursor.fetchone()[0] == 1
        if acquired:
            return connection
    except Exception:
        connection.close()
        raise
    connection.close()
    return None


def _release_database_mapping_lock(lock_connection) -> None:
    if lock_connection is True:
        return
    try:
        with lock_connection.cursor() as cursor:
            cursor.execute("SELECT RELEASE_LOCK(%s)", (_DATABASE_MAPPING_LOCK,))
    finally:
        lock_connection.close()


def _apply_service_data(item: Application, data: ApplicationServiceCreate | ApplicationServiceUpdate) -> None:
    item.name, item.project_name, item.project_owner, item.project_group = data.service_name.strip(), data.project_name.strip(), data.project_owner.strip(), data.project_group.strip()
    item.database_names = ",".join(data.databases)
    item.repository_url, item.jenkins_url, item.description = data.repository_url, data.jenkins_url, data.remark.strip()


def _release_service_template_dict(item: ReleaseServiceTemplate) -> dict:
    return {
        "id": item.id,
        "release_type": item.release_type,
        "service_name": item.service_name,
        "sort_order": item.sort_order,
        "create_time": format_datetime(item.create_time),
    }


def _item_dict(item: ReleaseItem) -> dict:
    return {"id": item.id, "job_name": item.job_name, "sequence": item.sequence, "status": item.status, "http_status": item.http_status, "jenkins_queue_url": item.jenkins_queue_url, "jenkins_queue_id": item.jenkins_queue_id, "jenkins_build_number": item.jenkins_build_number, "jenkins_build_url": item.jenkins_build_url, "jenkins_result": item.jenkins_result, "jenkins_building": item.jenkins_building, "response_message": item.response_message, "triggered_at": format_datetime(item.triggered_at), "finished_at": format_datetime(item.finished_at), "deploy_mode": item.deploy_mode, "frontend_publish_mode": item.frontend_publish_mode, "namespace": item.namespace, "container_name": item.container_name, "previous_image": item.previous_image, "target_image": item.target_image, "rollout_status": item.rollout_status}


def _release_result(status: str) -> tuple[str, str]:
    labels = {
        "queued": ("等待执行", "info"),
        "triggering": ("处理中", "warning"),
        "triggered": ("已触发", "success"),
        "running": ("构建中", "warning"),
        "rolling": ("滚动中", "warning"),
        "success": ("发布完成", "success"),
        "failed": ("失败", "danger"),
        "stopped": ("已停止", "info"),
    }
    return labels.get(status, (status or "未知", "info"))


def _format_release_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} 秒"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} 分 {seconds} 秒"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} 小时 {minutes} 分"
    days, hours = divmod(hours, 24)
    return f"{days} 天 {hours} 小时"


def _release_duration(batch: ReleaseBatch) -> tuple[int | None, str]:
    if not batch.create_time:
        return None, "-"
    if batch.finished_at:
        end_time = batch.finished_at
    elif batch.status in {"queued", "running", "stopping"}:
        end_time = beijing_now()
    else:
        return None, "-"
    seconds = max(0, int((end_time - batch.create_time).total_seconds()))
    return seconds, _format_release_duration(seconds)


def _batch_dict(batch: ReleaseBatch, include_items: bool = False, db: Session | None = None) -> dict:
    duration_seconds, duration_label = _release_duration(batch)
    data = {"id": batch.id, "batch_no": batch.batch_no or str(batch.id), "environment": batch.environment, "release_type": batch.release_type, "branch": batch.branch, "interval_seconds": batch.interval_seconds, "status": batch.status, "total_count": batch.total_count, "success_count": batch.success_count, "failure_count": batch.failure_count, "triggered_name": batch.triggered_name, "started_at": format_datetime(batch.started_at), "finished_at": format_datetime(batch.finished_at), "create_time": format_datetime(batch.create_time), "duration_seconds": duration_seconds, "duration_label": duration_label}
    if db:
        items = db.query(ReleaseItem).filter(ReleaseItem.release_batch_id == batch.id).order_by(ReleaseItem.sequence.asc()).all()
        data["service_names"] = [item.job_name for item in items]
    if include_items and db:
        data["source_content"] = batch.source_content
        data["items"] = [_item_dict(item) for item in items]
        data["logs"] = [{"id": log.id, "level": log.level, "message": log.message, "create_time": format_datetime(log.create_time)} for log in db.query(ReleaseLog).filter(ReleaseLog.release_batch_id == batch.id).order_by(ReleaseLog.id.asc()).all()]
    return data


def _next_batch_no(db: Session) -> str:
    """Allocate a readable per-hour number; the unique index resolves concurrent requests."""
    prefix = beijing_now().strftime("%Y%m%d%H")
    suffixes = []
    for (value,) in db.query(ReleaseBatch.batch_no).filter(ReleaseBatch.batch_no.like(f"{prefix}-%")).all():
        try:
            suffixes.append(int(value.rsplit("-", 1)[1]))
        except (AttributeError, IndexError, ValueError):
            continue
    return f"{prefix}-{max(suffixes, default=0) + 1:02d}"


def _new_release_batch(db: Session, **kwargs) -> ReleaseBatch:
    for _ in range(3):
        batch = ReleaseBatch(batch_no=_next_batch_no(db), **kwargs)
        db.add(batch)
        try:
            db.flush()
            return batch
        except IntegrityError:
            # Another request consumed the same hourly sequence; retry with a new one.
            db.rollback()
    raise ValueError("生成发布批次号失败，请重试")


def _select_releasable_jobs(jobs: list[str], precheck: dict, skip_failed: bool) -> tuple[list[str], list[dict]]:
    failed_items = [item for item in precheck.get("items", []) if not item.get("ok")]
    if failed_items and not skip_failed:
        return [], failed_items
    failed_names = {item.get("name") for item in failed_items}
    return [job_name for job_name in jobs if job_name not in failed_names], failed_items


def _record_skipped_precheck_jobs(db: Session, batch: ReleaseBatch, failed_items: list[dict], user_id: int) -> None:
    for item in failed_items:
        failed_checks = [check for check in item.get("checks", []) if not check.get("ok")]
        reason = "；".join(f"{check.get('name', '检查')}：{check.get('message', '未通过')}" for check in failed_checks) or "发布前检查未通过"
        db.add(ReleaseLog(
            release_batch_id=batch.id,
            level="WARNING",
            message=f"发布前检查未通过，已跳过服务 {item.get('name', '-')}：{reason}"[:4000],
            create_user=user_id,
            update_user=user_id,
        ))


@router.get("/application-services")
def list_application_services(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    keyword: str = Query(""),
    project_group: str = Query(""),
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    query = db.query(Application).filter(Application.is_deleted == 0)
    if keyword:
        query = query.filter(or_(
            Application.name.contains(keyword),
            Application.project_name.contains(keyword),
            Application.project_owner.contains(keyword),
            Application.project_group.contains(keyword),
            Application.database_names.contains(keyword),
        ))
    if project_group:
        query = query.filter(Application.project_group == project_group)
    total = query.count()
    items = query.order_by(Application.name.asc()).offset((page - 1) * page_size).limit(page_size).all()
    return ApiResponse.ok(data={"total": total, "items": [_service_dict(item) for item in items]})


@router.get("/application-service-groups")
def list_application_service_groups(db: Session = Depends(get_db), _=Depends(get_current_user)):
    rows = (
        db.query(Application.project_group)
        .filter(Application.is_deleted == 0, Application.project_group != "")
        .distinct()
        .order_by(Application.project_group.asc())
        .all()
    )
    return ApiResponse.ok(data=[row[0] for row in rows])


@router.get("/release-service-templates")
def list_release_service_templates(
    release_type: str = Query("", pattern="^(|frontend|backend)$"),
    db: Session = Depends(get_db),
    _=Depends(require_system_admin),
):
    query = db.query(ReleaseServiceTemplate)
    if release_type:
        query = query.filter(ReleaseServiceTemplate.release_type == release_type)
    items = query.order_by(
        ReleaseServiceTemplate.release_type.asc(),
        ReleaseServiceTemplate.sort_order.asc(),
        ReleaseServiceTemplate.id.asc(),
    ).all()
    return ApiResponse.ok(data=[_release_service_template_dict(item) for item in items])


@router.post("/release-service-templates")
def create_release_service_template(
    data: ReleaseServiceTemplateCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_system_admin),
):
    if db.query(ReleaseServiceTemplate).filter(
        ReleaseServiceTemplate.release_type == data.release_type,
        ReleaseServiceTemplate.service_name == data.service_name,
    ).first():
        return ApiResponse.error("该发布类型下的服务名称已存在")
    item = ReleaseServiceTemplate(
        release_type=data.release_type,
        service_name=data.service_name,
        sort_order=(
            db.query(func.max(ReleaseServiceTemplate.sort_order))
            .filter(ReleaseServiceTemplate.release_type == data.release_type)
            .scalar()
            or 0
        ) + 1,
        create_user=current_user.id,
        update_user=current_user.id,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return ApiResponse.error("该发布类型下的服务名称已存在")
    db.refresh(item)
    return ApiResponse.ok(data=_release_service_template_dict(item), msg="发布服务已加入模板")


@router.post("/application-services")
def create_application_service(data: ApplicationServiceCreate, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    service_name = data.service_name.strip()
    lock_connection = _acquire_database_mapping_lock(db)
    if not lock_connection:
        return ApiResponse.error("数据库归属正在被其他操作更新，请稍后重试")
    try:
        if db.query(Application).filter(Application.name == service_name, Application.is_deleted == 0).first():
            return ApiResponse.error("服务名称已存在")
        duplicate_message = _duplicate_database_message(db, data.databases, data.project_group)
        if duplicate_message:
            return ApiResponse.error(duplicate_message)
        item = Application(create_user=current_user.id, update_user=current_user.id)
        _apply_service_data(item, data)
        db.add(item)
        db.commit()
        db.refresh(item)
        return ApiResponse.ok(data=_service_dict(item), msg="应用服务已创建")
    except IntegrityError:
        db.rollback()
        return ApiResponse.error("服务名称或数据库归属已被其他操作更新，请刷新后重试")
    finally:
        _release_database_mapping_lock(lock_connection)


@router.put("/application-services/{application_id}")
def update_application_service(application_id: int, data: ApplicationServiceUpdate, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    lock_connection = _acquire_database_mapping_lock(db)
    if not lock_connection:
        return ApiResponse.error("数据库归属正在被其他操作更新，请稍后重试")
    try:
        item = db.query(Application).filter(Application.id == application_id, Application.is_deleted == 0).first()
        if not item:
            return ApiResponse.error("应用服务不存在")
        service_name = data.service_name.strip()
        if db.query(Application).filter(Application.id != application_id, Application.name == service_name, Application.is_deleted == 0).first():
            return ApiResponse.error("服务名称已存在")
        duplicate_message = _duplicate_database_message(
            db, data.databases, data.project_group, excluded_id=application_id
        )
        if duplicate_message:
            return ApiResponse.error(duplicate_message)
        _apply_service_data(item, data)
        item.update_user = current_user.id
        db.commit()
        return ApiResponse.ok(data=_service_dict(item), msg="应用服务已更新")
    except IntegrityError:
        db.rollback()
        return ApiResponse.error("服务名称或数据库归属已被其他操作更新，请刷新后重试")
    finally:
        _release_database_mapping_lock(lock_connection)


@router.delete("/application-services/{application_id}")
def delete_application_service(application_id: int, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    item = db.query(Application).filter(Application.id == application_id, Application.is_deleted == 0).first()
    if not item:
        return ApiResponse.error("应用服务不存在")
    item.is_deleted, item.delete_user, item.delete_time, item.update_user = 1, current_user.id, beijing_now(), current_user.id
    db.commit()
    return ApiResponse.ok(msg="应用服务已删除")


@router.get("/pre-releases")
def list_pre_releases(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100), db: Session = Depends(get_db), _=Depends(require_system_admin)):
    query = db.query(ReleaseBatch).filter(ReleaseBatch.environment == "pre")
    total = query.count()
    batches = query.order_by(ReleaseBatch.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ApiResponse.ok(data={"total": total, "items": [_batch_dict(batch, db=db) for batch in batches]})


@router.get("/pre-releases/defaults")
def pre_release_defaults(_=Depends(require_system_admin)):
    return ApiResponse.ok(data={"branch": "origin/master", "frontend_interval_seconds": default_interval("frontend"), "backend_interval_seconds": default_interval("backend")})


@router.get("/pre-releases/{batch_id}")
def get_pre_release(batch_id: int, db: Session = Depends(get_db), _=Depends(require_system_admin)):
    batch = db.query(ReleaseBatch).filter(ReleaseBatch.id == batch_id, ReleaseBatch.environment == "pre").first()
    if not batch:
        return ApiResponse.error("发布批次不存在")
    return ApiResponse.ok(data=_batch_dict(batch, include_items=True, db=db))


@router.post("/pre-releases/precheck")
def precheck_pre_release(data: PreReleaseCreate, _=Depends(require_system_admin)):
    try:
        if data.build_jobs:
            raise ValueError("预发发布不支持指定生产前端编译方式")
        validate_pre_jenkins_settings()
        jobs = parse_jobs(data.jobs_content)
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    return ApiResponse.ok(data=precheck_release("pre", data.release_type, jobs), msg="发布前检查完成")


@router.post("/pre-releases/{batch_id}/refresh-jenkins-status")
def refresh_pre_release_jenkins_status(batch_id: int, db: Session = Depends(get_db), _=Depends(require_system_admin)):
    batch = db.query(ReleaseBatch).filter(ReleaseBatch.id == batch_id, ReleaseBatch.environment == "pre").first()
    if not batch:
        return ApiResponse.error("发布批次不存在")
    refresh_jenkins_statuses(db, batch, refresh_finished=True)
    db.refresh(batch)
    return ApiResponse.ok(data=_batch_dict(batch, include_items=True, db=db), msg="Jenkins 状态已刷新")


@router.get("/pre-releases/items/{item_id}/jenkins-console")
def get_pre_release_jenkins_console(item_id: int, lines: int = Query(500, ge=50, le=2000), db: Session = Depends(get_db), _=Depends(require_system_admin)):
    row = db.query(ReleaseItem, ReleaseBatch).join(ReleaseBatch, ReleaseBatch.id == ReleaseItem.release_batch_id).filter(ReleaseItem.id == item_id, ReleaseBatch.environment == "pre").first()
    if not row:
        return ApiResponse.error("发布明细不存在")
    item, batch = row
    try:
        refresh_jenkins_statuses(db, batch)
        db.refresh(item)
        return ApiResponse.ok(data=get_jenkins_console_tail(batch, item, lines))
    except ValueError as exc:
        return ApiResponse.error(str(exc))


@router.post("/pre-releases")
def create_pre_release(data: PreReleaseCreate, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    try:
        if data.build_jobs:
            raise ValueError("预发发布不支持指定生产前端编译方式")
        validate_pre_jenkins_settings()
        jobs = parse_jobs(data.jobs_content)
        precheck = precheck_release("pre", data.release_type, jobs)
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    jobs_to_release, failed_items = _select_releasable_jobs(jobs, precheck, data.skip_failed_precheck)
    if failed_items and not data.skip_failed_precheck:
        return ApiResponse.error("发布前检查未通过，请先点击发布前检查查看失败项")
    if not jobs_to_release:
        return ApiResponse.error("发布前检查未通过，没有可发布的 Job")
    batch = _new_release_batch(db, environment="pre", release_type=data.release_type, branch=data.branch.strip(), interval_seconds=data.interval_seconds, source_content="\n".join(jobs_to_release), total_count=len(jobs_to_release), triggered_by=current_user.id, triggered_name=current_user.username, create_user=current_user.id, update_user=current_user.id)
    for sequence, job_name in enumerate(jobs_to_release, start=1):
        db.add(ReleaseItem(release_batch_id=batch.id, job_name=job_name, sequence=sequence, create_user=current_user.id, update_user=current_user.id))
    _record_skipped_precheck_jobs(db, batch, failed_items, current_user.id)
    db.commit()
    db.refresh(batch)
    start_pre_release(batch.id)
    skip_message = f"，已跳过 {len(failed_items)} 个检查未通过 Job" if failed_items else ""
    return ApiResponse.ok(data=_batch_dict(batch), msg=f"已创建发布批次，共 {len(jobs_to_release)} 个 Job{skip_message}")


@router.get("/release-dashboard")
def release_dashboard(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    start_date: date | None = None,
    end_date: date | None = None,
    environment: str = Query("", pattern="^(|pre|prod)$"),
    release_type: str = Query("", pattern="^(|frontend|backend)$"),
    keyword: str = Query(""),
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    published_time = ReleaseBatch.create_time
    query = db.query(ReleaseItem, ReleaseBatch).join(ReleaseBatch, ReleaseBatch.id == ReleaseItem.release_batch_id)
    if start_date:
        query = query.filter(published_time >= datetime.combine(start_date, time.min))
    if end_date:
        query = query.filter(published_time < datetime.combine(end_date + timedelta(days=1), time.min))
    if environment:
        query = query.filter(ReleaseBatch.environment == environment)
    if release_type:
        query = query.filter(ReleaseBatch.release_type == release_type)
    if keyword:
        query = query.filter(ReleaseItem.job_name.contains(keyword))
    latest_items = query.with_entities(
        ReleaseItem.id.label("item_id"),
        func.row_number().over(
            partition_by=(ReleaseBatch.environment, ReleaseBatch.release_type, ReleaseItem.job_name),
            order_by=(ReleaseBatch.create_time.desc(), ReleaseBatch.id.desc(), ReleaseItem.id.desc()),
        ).label("release_rank"),
    ).subquery()
    query = query.join(latest_items, latest_items.c.item_id == ReleaseItem.id).filter(latest_items.c.release_rank == 1)
    total = query.count()
    summary = query.with_entities(
        func.sum(case((ReleaseItem.status == "success", 1), else_=0)),
        func.sum(case((ReleaseItem.status == "failed", 1), else_=0)),
        func.sum(case((ReleaseItem.status.in_(["queued", "triggering", "triggered", "running", "rolling"]), 1), else_=0)),
        func.sum(case((ReleaseItem.status == "stopped", 1), else_=0)),
    ).one()
    records = query.order_by(published_time.desc(), ReleaseItem.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ApiResponse.ok(data={
        "total": total,
        "summary": {"completed": int(summary[0] or 0), "failed": int(summary[1] or 0), "processing": int(summary[2] or 0), "stopped": int(summary[3] or 0)},
        "items": [
            {
                "id": item.id,
                "batch_id": batch.id,
                "batch_no": batch.batch_no or str(batch.id),
                "service_name": item.job_name,
                "environment": batch.environment,
                "release_type": batch.release_type,
                "published_time": format_datetime(batch.create_time),
                "status": item.status,
                "result_label": _release_result(item.status)[0],
                "result_type": _release_result(item.status)[1],
                "publisher": batch.triggered_name,
            }
            for item, batch in records
        ],
    })


@router.get("/backend-service-status")
def backend_service_status(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    start_date: date | None = None,
    end_date: date | None = None,
    environment: str = Query("pre", pattern="^(|pre|prod)$"),
    keyword: str = Query(""),
    _=Depends(require_system_admin),
):
    return ApiResponse.ok(data=ReleaseStatusService().list_backend_status(
        page=page,
        page_size=page_size,
        start_date=start_date,
        end_date=end_date,
        environment=environment,
        keyword=keyword,
    ))


@router.get("/backend-service-status/pods")
def backend_service_pods(
    environment: str = Query(..., pattern="^(pre|prod)$"),
    service_name: str = Query(..., min_length=1, max_length=200),
    expected_image: str = Query("", max_length=1000),
    _=Depends(require_system_admin),
):
    return ApiResponse.ok(data=ReleaseStatusService().get_backend_pod_details(environment=environment, service_name=service_name, expected_image=expected_image))


@router.get("/prod-releases")
def list_prod_releases(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100), db: Session = Depends(get_db), _=Depends(require_system_admin)):
    query = db.query(ReleaseBatch).filter(ReleaseBatch.environment == "prod")
    total = query.count()
    batches = query.order_by(ReleaseBatch.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ApiResponse.ok(data={"total": total, "items": [_batch_dict(batch, db=db) for batch in batches]})


@router.get("/prod-releases/defaults")
def prod_release_defaults(_=Depends(require_system_admin)):
    return ApiResponse.ok(data={"branch": "origin/master", "frontend_interval_seconds": settings.jenkins_prod_frontend_interval_seconds, "backend_interval_seconds": settings.jenkins_prod_backend_interval_seconds, "namespace": settings.k8s_prod_namespace})


@router.get("/prod-releases/{batch_id}")
def get_prod_release(batch_id: int, db: Session = Depends(get_db), _=Depends(require_system_admin)):
    batch = db.query(ReleaseBatch).filter(ReleaseBatch.id == batch_id, ReleaseBatch.environment == "prod").first()
    if not batch:
        return ApiResponse.error("发布批次不存在")
    return ApiResponse.ok(data=_batch_dict(batch, include_items=True, db=db))


@router.post("/prod-releases/{batch_id}/stop")
def stop_prod_release(batch_id: int, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    batch = db.query(ReleaseBatch).filter(ReleaseBatch.id == batch_id, ReleaseBatch.environment == "prod").first()
    if not batch:
        return ApiResponse.error("发布批次不存在")
    try:
        stopped_count = request_prod_release_stop(db, batch, current_user.id)
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    db.commit()
    db.refresh(batch)
    return ApiResponse.ok(data=_batch_dict(batch, include_items=True, db=db), msg=f"已停止 {stopped_count} 个后续服务的下发")


@router.post("/prod-releases/precheck")
def precheck_prod_release(data: PreReleaseCreate, _=Depends(require_system_admin)):
    try:
        jobs = parse_jobs(data.jobs_content)
        build_jobs = validate_frontend_build_jobs(data.release_type, jobs, data.build_jobs)
        validate_prod_release_settings(data.release_type, jobs)
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    return ApiResponse.ok(data=precheck_release("prod", data.release_type, jobs, build_jobs), msg="发布前检查完成")


@router.post("/prod-releases/{batch_id}/refresh-jenkins-status")
def refresh_prod_release_jenkins_status(batch_id: int, db: Session = Depends(get_db), _=Depends(require_system_admin)):
    batch = db.query(ReleaseBatch).filter(ReleaseBatch.id == batch_id, ReleaseBatch.environment == "prod").first()
    if not batch:
        return ApiResponse.error("发布批次不存在")
    refresh_jenkins_statuses(db, batch, refresh_finished=True)
    db.refresh(batch)
    return ApiResponse.ok(data=_batch_dict(batch, include_items=True, db=db), msg="Jenkins 状态已刷新")


@router.get("/prod-releases/items/{item_id}/jenkins-console")
def get_prod_release_jenkins_console(item_id: int, lines: int = Query(500, ge=50, le=2000), db: Session = Depends(get_db), _=Depends(require_system_admin)):
    row = db.query(ReleaseItem, ReleaseBatch).join(ReleaseBatch, ReleaseBatch.id == ReleaseItem.release_batch_id).filter(ReleaseItem.id == item_id, ReleaseBatch.environment == "prod").first()
    if not row:
        return ApiResponse.error("发布明细不存在")
    item, batch = row
    try:
        refresh_jenkins_statuses(db, batch)
        db.refresh(item)
        return ApiResponse.ok(data=get_jenkins_console_tail(batch, item, lines))
    except ValueError as exc:
        return ApiResponse.error(str(exc))


@router.post("/prod-releases")
def create_prod_release(data: PreReleaseCreate, db: Session = Depends(get_db), current_user=Depends(require_system_admin)):
    try:
        jobs = parse_jobs(data.jobs_content)
        build_jobs = validate_frontend_build_jobs(data.release_type, jobs, data.build_jobs)
        validate_prod_release_settings(data.release_type, jobs)
        precheck = precheck_release("prod", data.release_type, jobs, build_jobs)
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    jobs_to_release, failed_items = _select_releasable_jobs(jobs, precheck, data.skip_failed_precheck)
    if failed_items and not data.skip_failed_precheck:
        return ApiResponse.error("发布前检查未通过，请先点击发布前检查查看失败项")
    if not jobs_to_release:
        return ApiResponse.error("发布前检查未通过，没有可发布的服务")
    try:
        checked_modes = validate_confirmed_frontend_modes(jobs_to_release, data.confirmed_frontend_modes, precheck) if data.release_type == "frontend" else {}
    except ValueError as exc:
        return ApiResponse.error(str(exc))
    batch = _new_release_batch(db, environment="prod", release_type=data.release_type, branch=data.branch.strip(), interval_seconds=data.interval_seconds, source_content="\n".join(jobs_to_release), total_count=len(jobs_to_release), triggered_by=current_user.id, triggered_name=current_user.username, create_user=current_user.id, update_user=current_user.id)
    for sequence, job_name in enumerate(jobs_to_release, start=1):
        mode = "jenkins" if data.release_type == "frontend" or job_name == "mall-back" else "k8s"
        db.add(ReleaseItem(release_batch_id=batch.id, job_name=job_name, sequence=sequence, deploy_mode=mode, frontend_publish_mode=checked_modes[job_name] if data.release_type == "frontend" else "", create_user=current_user.id, update_user=current_user.id))
    _record_skipped_precheck_jobs(db, batch, failed_items, current_user.id)
    db.commit()
    db.refresh(batch)
    start_prod_release(batch.id)
    skip_message = f"，已跳过 {len(failed_items)} 个检查未通过服务" if failed_items else ""
    return ApiResponse.ok(data=_batch_dict(batch), msg=f"已创建生产发布批次，共 {len(jobs_to_release)} 个服务{skip_message}")
