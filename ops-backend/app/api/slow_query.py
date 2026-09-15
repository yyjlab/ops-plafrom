from fastapi import APIRouter, Depends, Query

from app.core.config import settings
from app.core.deps import require_slow_query_access, require_system_admin
from app.schemas.common import ApiResponse
from app.schemas.slow_query import SlowQueryGovernanceUpdate
from app.services.slow_query_service import SlowQueryReportService, SlowQuerySyncService

router = APIRouter(prefix="/api/v1/database/slow-queries", tags=["数据库 - 慢 SQL"])


@router.get("/overview")
def overview(days: int = Query(7, ge=1, le=30), _=Depends(require_slow_query_access)):
    return ApiResponse.ok(data=SlowQueryReportService().overview(days))


@router.get("/trend")
def trend(days: int = Query(7, ge=1, le=30), _=Depends(require_slow_query_access)):
    return ApiResponse.ok(data=SlowQueryReportService().trend(days))


@router.get("/governance-summary")
def governance_summary(
    period: str = Query("quarter", pattern="^(quarter|year)$"),
    database_name: str = Query("", max_length=128),
    project_group: str = Query("", max_length=100),
    owner: str = Query("", max_length=100),
    keyword: str = Query("", max_length=200),
    effects_page: int = Query(1, ge=1),
    effects_page_size: int = Query(10, ge=1, le=100),
    _=Depends(require_slow_query_access),
):
    return ApiResponse.ok(data=SlowQueryReportService().governance_summary(
        period=period,
        database_name=database_name,
        project_group=project_group,
        keyword=keyword,
        owner=owner,
        effects_page=effects_page,
        effects_page_size=effects_page_size,
    ))


@router.get("/filters")
def filters(_=Depends(require_slow_query_access)):
    return ApiResponse.ok(data=SlowQueryReportService().filters())


@router.get("/sync-runs")
def sync_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    _=Depends(require_slow_query_access),
):
    return ApiResponse.ok(data=SlowQueryReportService().list_sync_runs(page, page_size))


@router.post("/sync-runs")
def start_sync(current_user=Depends(require_system_admin)):
    try:
        run_id = SlowQuerySyncService().start_manual(current_user.id, current_user.username)
        return ApiResponse.ok(
            data={"run_id": run_id},
            msg=f"已开始同步最近 {settings.slow_query_manual_sync_minutes} 分钟慢 SQL",
        )
    except (ValueError, RuntimeError) as exc:
        return ApiResponse.error(str(exc))


@router.get("")
def list_slow_queries(
    days: int = Query(7, ge=1, le=30),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    instance_id: str = Query("", max_length=128),
    database_name: str = Query("", max_length=128),
    status: str = Query("", pattern="^(|pending|processing|resolved|ignored)$"),
    keyword: str = Query("", max_length=200),
    active_days_min: int = Query(0, ge=0, le=30),
    rank_by: str = Query("total_time", pattern="^(total_time|count|max_time|rows|killed|active_days)$"),
    _=Depends(require_slow_query_access),
):
    return ApiResponse.ok(data=SlowQueryReportService().list_fingerprints(
        days=days,
        page=page,
        page_size=page_size,
        instance_id=instance_id,
        database_name=database_name,
        status=status,
        keyword=keyword,
        active_days_min=active_days_min,
        rank_by=rank_by,
    ))


@router.get("/{fingerprint_id}")
def detail(fingerprint_id: int, days: int = Query(7, ge=1, le=30), _=Depends(require_slow_query_access)):
    try:
        return ApiResponse.ok(data=SlowQueryReportService().detail(fingerprint_id, days))
    except ValueError as exc:
        return ApiResponse.error(str(exc), code="4004")


@router.patch("/{fingerprint_id}/governance")
def update_governance(
    fingerprint_id: int,
    data: SlowQueryGovernanceUpdate,
    current_user=Depends(require_slow_query_access),
):
    try:
        SlowQueryReportService().update_governance(
            fingerprint_id=fingerprint_id,
            status=data.status,
            owner=data.owner,
            remark=data.remark,
            user_id=current_user.id,
            user_name=current_user.username,
            project_group=data.project_group,
        )
        return ApiResponse.ok(msg="治理状态已更新")
    except ValueError as exc:
        return ApiResponse.error(str(exc), code="4004")
