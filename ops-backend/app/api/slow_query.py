from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_db, require_slow_query_access, require_system_admin
from app.schemas.common import ApiResponse
from app.schemas.slow_query import (
    SlowQueryExportRequest,
    SlowQueryGovernanceUpdate,
    SlowQueryManualSyncRequest,
    SlowQueryWeeklyReportConfigUpdate,
)
from app.services.slow_query_service import SlowQueryExportService, SlowQueryReportService, SlowQuerySyncService
from app.services.system_config_service import (
    get_slow_query_weekly_report_config,
    save_slow_query_weekly_report_config,
)
from app.services.slow_query_scheduler import schedule_weekly_governance_report

router = APIRouter(prefix="/api/v1/database/slow-queries", tags=["数据库 - 慢 SQL"])


@router.get("/overview")
def overview(
    days: int = Query(7, ge=1, le=30),
    instance_id: str = Query("", max_length=128),
    database_name: str = Query("", max_length=128),
    project_group: str = Query("", max_length=100),
    status: str = Query("", pattern="^(|pending|processing|resolved|ignored)$"),
    keyword: str = Query("", max_length=200),
    active_days_min: int = Query(0, ge=0, le=30),
    _=Depends(require_slow_query_access),
):
    return ApiResponse.ok(data=SlowQueryReportService().overview(
        days, instance_id, database_name, project_group, status, keyword, active_days_min
    ))


@router.get("/trend")
def trend(
    days: int = Query(7, ge=1, le=30),
    instance_id: str = Query("", max_length=128),
    database_name: str = Query("", max_length=128),
    project_group: str = Query("", max_length=100),
    status: str = Query("", pattern="^(|pending|processing|resolved|ignored)$"),
    keyword: str = Query("", max_length=200),
    active_days_min: int = Query(0, ge=0, le=30),
    _=Depends(require_slow_query_access),
):
    return ApiResponse.ok(data=SlowQueryReportService().trend(
        days, instance_id, database_name, project_group, status, keyword, active_days_min
    ))


@router.get("/governance-summary")
def governance_summary(
    period: str = Query("quarter", pattern="^(quarter|year)$"),
    database_name: str = Query("", max_length=128),
    project_group: str = Query("", max_length=100),
    owner: str = Query("", max_length=100),
    keyword: str = Query("", max_length=200),
    effects_page: int = Query(1, ge=1),
    effects_page_size: int = Query(10, ge=1, le=100),
    effect_status: str = Query("", pattern="^(|observing|improved|recurring)$"),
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
        effect_status=effect_status,
    ))


@router.get("/filters")
def filters(_=Depends(require_slow_query_access)):
    return ApiResponse.ok(data=SlowQueryReportService().filters())


@router.get("/weekly-report-config")
def weekly_report_config(db: Session = Depends(get_db), _=Depends(require_system_admin)):
    return ApiResponse.ok(data=get_slow_query_weekly_report_config(db))


@router.put("/weekly-report-config")
def update_weekly_report_config(
    data: SlowQueryWeeklyReportConfigUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_system_admin),
):
    config = save_slow_query_weekly_report_config(db, data, current_user.id)
    schedule_weekly_governance_report(config)
    return ApiResponse.ok(
        data=config,
        msg="慢 SQL 治理周报设置已保存",
    )


@router.post("/project-group-refresh")
def refresh_project_groups(current_user=Depends(require_system_admin)):
    updated_count = SlowQueryReportService().refresh_unassigned_project_groups(
        current_user.id, current_user.username
    )
    return ApiResponse.ok(data={"updated_count": updated_count}, msg=f"已刷新 {updated_count} 条慢 SQL 的项目组归属")


@router.get("/sync-runs")
def sync_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    _=Depends(require_slow_query_access),
):
    return ApiResponse.ok(data=SlowQueryReportService().list_sync_runs(page, page_size))


@router.post("/sync-runs")
def start_sync(
    data: SlowQueryManualSyncRequest | None = None,
    current_user=Depends(require_system_admin),
):
    try:
        data = data or SlowQueryManualSyncRequest()
        service = SlowQuerySyncService()
        if data.mode == "previous_day":
            run_id = service.start_previous_day_manual(current_user.id, current_user.username)
            message = "已开始同步昨天完整慢 SQL 日志"
        elif data.mode == "custom":
            if not data.window_start or not data.window_end:
                raise ValueError("请填写自定义同步开始和结束时间")
            run_id = service.start_custom_manual(
                data.window_start, data.window_end, current_user.id, current_user.username
            )
            message = "已开始同步自定义时间范围的慢 SQL 日志"
        elif data.mode == "retry":
            if not data.retry_run_id:
                raise ValueError("请选择需要补拉的失败同步记录")
            run_id = service.retry_failed_run(data.retry_run_id, current_user.id, current_user.username)
            message = "已开始补拉失败同步记录的原始时间窗口"
        else:
            run_id = service.start_manual(current_user.id, current_user.username)
            message = f"已开始同步最近 {settings.slow_query_manual_sync_minutes} 分钟慢 SQL"
        return ApiResponse.ok(
            data={"run_id": run_id},
            msg=message,
        )
    except (ValueError, RuntimeError) as exc:
        return ApiResponse.error(str(exc))


@router.post("/export-runs")
def start_export(
    data: SlowQueryExportRequest,
    current_user=Depends(require_slow_query_access),
):
    try:
        run_id = SlowQueryExportService().start(
            data.model_dump(), current_user.id, current_user.username
        )
        return ApiResponse.ok(
            data={"run_id": run_id},
            msg="已创建后台导出任务，可在导出记录中查看进度并下载",
        )
    except (ValueError, RuntimeError) as exc:
        return ApiResponse.error(str(exc))


@router.get("/export-runs")
def export_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    current_user=Depends(require_slow_query_access),
):
    return ApiResponse.ok(data=SlowQueryExportService().list_runs(current_user, page, page_size))


@router.get("/export-runs/{run_id}/download")
def download_export(run_id: int, current_user=Depends(require_slow_query_access)):
    try:
        path, filename = SlowQueryExportService().file_for_download(run_id, current_user)
        return FileResponse(path, media_type="text/csv; charset=utf-8", filename=filename)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("")
def list_slow_queries(
    days: int = Query(7, ge=1, le=30),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    instance_id: str = Query("", max_length=128),
    database_name: str = Query("", max_length=128),
    project_group: str = Query("", max_length=100),
    status: str = Query("", pattern="^(|pending|processing|resolved|ignored)$"),
    keyword: str = Query("", max_length=200),
    active_days_min: int = Query(0, ge=0, le=30),
    rank_by: str = Query("total_time", pattern="^(total_time|count|max_time|rows|killed|active_days)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    _=Depends(require_slow_query_access),
):
    return ApiResponse.ok(data=SlowQueryReportService().list_fingerprints(
        days=days,
        page=page,
        page_size=page_size,
        instance_id=instance_id,
        database_name=database_name,
        project_group=project_group,
        status=status,
        keyword=keyword,
        active_days_min=active_days_min,
        rank_by=rank_by,
        sort_order=sort_order,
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
