"""Huawei LTS slow-query collection, normalization and local reporting."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
import csv
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
from typing import Any, Iterable, TypeVar

import sqlparse
from sqlparse import tokens as sql_tokens
from sqlparse.sql import Function
from sqlalchemy import func, or_, select

from app.core.config import settings
from app.core.timezone import BEIJING_TZ, beijing_now, format_datetime
from app.db.session import SessionLocal
from app.models.application import Application
from app.models.slow_query import SlowQueryEvent, SlowQueryExportRun, SlowQueryFingerprint, SlowQueryGovernanceHistory, SlowQuerySyncRun

logger = logging.getLogger(__name__)
_sync_lock = threading.Lock()
_export_lock = threading.Lock()
_T = TypeVar("_T")
_CUSTOM_SYNC_LOOKBACK_DAYS = 7
# Classify only raw incoming logs; a fingerprint's latest sample cannot prove
# the origin of all its historical events.
_GH_OST_LOCK_TABLES_PATTERN = r"(?i)^\s*LOCK\s*/\*\s*gh-ost\s*\*/\s*TABLES\b"
_GH_OST_LOCK_TABLES = re.compile(_GH_OST_LOCK_TABLES_PATTERN)


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return {}


def _number(value: Any, default: float = 0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _integer(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _format_duration(seconds: float) -> str:
    value = max(0.0, float(seconds or 0))
    if value >= 3600:
        return f"{value / 3600:.1f} 小时"
    if value >= 60:
        return f"{value / 60:.1f} 分钟"
    return f"{value:.1f} 秒"


def _database_key(value: str | None) -> str:
    return str(value or "").strip().lower()


def _application_database_groups(db, database_names: set[str]) -> dict[str, str]:
    """Return the active application-service project group for each requested database."""
    requested = {_database_key(name) for name in database_names if _database_key(name)}
    if not requested:
        return {}
    groups: dict[str, str] = {}
    rows = db.query(Application.database_names, Application.project_group).filter(
        Application.is_deleted == 0,
        Application.database_names != "",
        Application.project_group != "",
    ).all()
    for database_names_value, project_group in rows:
        group = str(project_group or "").strip()
        if not group:
            continue
        for name in str(database_names_value or "").split(","):
            database_name = _database_key(name)
            if database_name in requested:
                groups.setdefault(database_name, group)
    return groups


def _can_auto_assign_project_group(fingerprint: SlowQueryFingerprint) -> bool:
    return (
        fingerprint.governance_status == "pending"
        and not str(fingerprint.project_group or "").strip()
        and not str(fingerprint.owner or "").strip()
        and not str(fingerprint.remark or "").strip()
        and fingerprint.governance_updated_at is None
    )


def _normalized_token_value(token: Any) -> str:
    token_type = getattr(token, "ttype", None)
    if token_type in sql_tokens.Comment:
        return ""
    if token_type in sql_tokens.Literal.String or token_type in sql_tokens.Literal.Number:
        return "?"
    if isinstance(token, Function):
        value = "".join(_normalized_token_value(child) for child in token.tokens)
        name = token.get_name() or ""
        return re.sub(rf"^\s*{re.escape(name)}", name.upper(), value, count=1, flags=re.IGNORECASE)
    if getattr(token, "is_group", False):
        return "".join(_normalized_token_value(child) for child in token.tokens)
    return token.value


def normalize_sql(sql: str) -> str:
    """Return a stable SQL template without literal values or comments."""
    source = str(sql or "").strip()
    if not source:
        return ""
    statements = sqlparse.parse(source)
    if not statements:
        return ""
    normalized = " ".join(_normalized_token_value(statement) for statement in statements)
    normalized = sqlparse.format(
        normalized,
        keyword_case="upper",
        strip_comments=True,
        reindent=False,
        use_space_around_operators=True,
    )
    normalized = re.sub(r"\s+", " ", normalized).strip().rstrip(";")
    normalized = re.sub(r"\bIN\s*\(\s*\?(?:\s*,\s*\?)+\s*\)", "IN (?)", normalized, flags=re.IGNORECASE)
    return normalized[:65535]


def _payload_from_content(content: Any) -> dict[str, Any]:
    value = content
    for _ in range(3):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (TypeError, ValueError):
                return {}
        if not isinstance(value, dict):
            return {}
        if value.get("command_text"):
            return value
        nested = value.get("content") or value.get("message")
        if nested is None:
            return value
        value = nested
    return value if isinstance(value, dict) else {}


_SAMPLE_SQL_MAX_BYTES = 64 * 1024


def _truncate_sample_sql(sql: str) -> tuple[str, bool]:
    encoded = sql.encode("utf-8")
    if len(encoded) <= _SAMPLE_SQL_MAX_BYTES:
        return sql, False
    return encoded[:_SAMPLE_SQL_MAX_BYTES].decode("utf-8", errors="ignore"), True


def _event_time(value: Any, line_num: str = "") -> datetime | None:
    if value not in (None, ""):
        try:
            if isinstance(value, (int, float)) or str(value).isdigit():
                numeric = float(value)
                if numeric > 10**14:
                    numeric /= 10**9
                elif numeric > 10**11:
                    numeric /= 1000
                parsed = datetime.fromtimestamp(numeric, timezone.utc)
            else:
                text = str(value).strip().replace("Z", "+00:00")
                parsed = datetime.fromisoformat(text)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(BEIJING_TZ).replace(tzinfo=None)
        except (ValueError, OSError, OverflowError):
            pass
    if line_num and line_num.isdigit():
        try:
            parsed = datetime.fromtimestamp(int(line_num) / 10**9, timezone.utc)
            return parsed.astimezone(BEIJING_TZ).replace(tzinfo=None)
        except (ValueError, OSError, OverflowError):
            return None
    return None


def parse_lts_log(
    log: Any,
    source_stream_id: str = "",
    source_stream_name: str = "",
) -> dict[str, Any] | None:
    item = _as_dict(log)
    content = item.get("content")
    payload = _payload_from_content(content)
    sql = str(payload.get("command_text") or "").strip()
    if _GH_OST_LOCK_TABLES.match(sql):
        return None
    normalized = normalize_sql(sql)
    if not normalized:
        return None

    line_num = str(item.get("line_num") or "")
    occurred_at = _event_time(payload.get("start_time"), line_num)
    if not occurred_at:
        return None

    instance_id = str(payload.get("instance_id") or "")[:128]
    host = str(payload.get("host") or "")[:128]
    database_name = str(payload.get("database") or "")[:128]
    # Some LTS records omit instance_id. Keep hosts isolated instead of
    # accidentally merging identical SQL from unrelated database instances.
    fingerprint_scope = instance_id or host
    fingerprint_source = "\x1f".join((fingerprint_scope, database_name, normalized))
    fingerprint = hashlib.sha256(fingerprint_source.encode("utf-8")).hexdigest()
    content_hash = hashlib.sha256(str(content or "").encode("utf-8")).hexdigest()
    source_scope = source_stream_id or "unknown-stream"
    source_key = hashlib.sha256(
        f"{source_scope}\x1f{line_num}\x1f{content_hash}".encode("utf-8")
    ).hexdigest()
    operation_type = str(payload.get("operate_type") or normalized.split(" ", 1)[0]).upper()[:20]
    sample_raw_sql, sample_truncated = _truncate_sample_sql(sql)
    return {
        "source_key": source_key,
        "source_line_num": line_num[:64],
        "fingerprint": fingerprint,
        "instance_id": instance_id,
        "host": host,
        "database_name": database_name,
        "db_user": str(payload.get("user") or "")[:128],
        "operation_type": operation_type,
        "normalized_sql": normalized,
        "sample_raw_sql": sample_raw_sql,
        "sample_occurred_at": occurred_at,
        "sample_stream_name": source_stream_name[:128],
        "sample_truncated": 1 if sample_truncated else 0,
        "occurred_at": occurred_at,
        "query_time": max(0, _number(payload.get("query_time"))),
        "lock_time": max(0, _number(payload.get("lock_time"))),
        "rows_examined": max(0, _integer(payload.get("rows_examined"))),
        "rows_sent": max(0, _integer(payload.get("rows_sent"))),
        "killed": 1 if _integer(payload.get("killed")) else 0,
    }


def previous_beijing_day(now: datetime | None = None) -> tuple[datetime, datetime]:
    current = now or beijing_now()
    end = datetime.combine(current.date(), time.min)
    return end - timedelta(days=1), end


def _chunks(values: list[_T], size: int) -> Iterable[list[_T]]:
    for index in range(0, len(values), size):
        yield values[index:index + size]


class LtsLogPage(list[Any]):
    """A log page that retains its LTS source without changing list consumers."""

    def __init__(self, logs: list[Any], stream_name: str, source_stream_id: str) -> None:
        super().__init__(logs)
        self.stream_name = stream_name
        self.source_stream_id = source_stream_id


class HuaweiLtsSlowQueryGateway:
    def __init__(self) -> None:
        self.project_id = settings.huawei_lts_project_id.strip() or self._default_project_id()

    @staticmethod
    def _default_project_id() -> str:
        return next((item.strip() for item in settings.huawei_ecs_project_ids.split(",") if item.strip()), "")

    def validate_settings(self) -> None:
        if not settings.huawei_ecs_ak or not settings.huawei_ecs_sk:
            raise ValueError("未配置 HUAWEI_ECS_AK 或 HUAWEI_ECS_SK")
        if not self.project_id:
            raise ValueError("未配置 HUAWEI_LTS_PROJECT_ID，且 HUAWEI_ECS_PROJECT_IDS 为空")
        if not settings.huawei_lts_log_group_name or not self._stream_names():
            raise ValueError("未配置华为云 LTS 日志组或日志流名称")
        if not 1 <= settings.huawei_lts_page_size <= 5000:
            raise ValueError("HUAWEI_LTS_PAGE_SIZE 必须在 1 到 5000 之间")

    def _sdk(self) -> tuple[Any, Any]:
        try:
            from huaweicloudsdkcore.auth.credentials import BasicCredentials
            from huaweicloudsdkcore.http.http_config import HttpConfig
            from huaweicloudsdklts.v2 import LtsClient
            from huaweicloudsdklts.v2.region.lts_region import LtsRegion
        except ImportError as exc:
            raise RuntimeError("缺少华为云 LTS SDK，请执行 pip install -r requirements.txt") from exc

        config = HttpConfig.get_default_config()
        config.timeout = (settings.huawei_lts_timeout_seconds, settings.huawei_lts_timeout_seconds)
        config.retry_times = 0
        credentials = BasicCredentials(settings.huawei_ecs_ak, settings.huawei_ecs_sk, self.project_id)
        client = (
            LtsClient.new_builder()
            .with_credentials(credentials)
            .with_region(LtsRegion.value_of(settings.huawei_lts_region))
            .with_http_config(config)
            .build()
        )
        return client, credentials

    @staticmethod
    def _stream_names() -> list[str]:
        return list(dict.fromkeys(
            name.strip() for name in settings.huawei_lts_log_stream_names.split(",") if name.strip()
        ))

    def _resolve_streams(self, client: Any) -> list[tuple[str, str, str]]:
        stream_names = self._stream_names()
        from huaweicloudsdklts.v2 import ListLogGroupsRequest, ListLogStreamRequest

        group_id = settings.huawei_lts_log_group_id
        if not group_id:
            groups = client.list_log_groups(ListLogGroupsRequest()).log_groups or []
            group = next((item for item in groups if item.log_group_name == settings.huawei_lts_log_group_name), None)
            if not group:
                raise RuntimeError(f"LTS 日志组不存在：{settings.huawei_lts_log_group_name}")
            group_id = group.log_group_id
        stream_request = ListLogStreamRequest(log_group_id=group_id)
        streams = client.list_log_stream(stream_request).log_streams or []
        resolved = []
        for stream_name in stream_names:
            stream = next((item for item in streams if item.log_stream_name == stream_name), None)
            if not stream:
                raise RuntimeError(f"LTS 日志流不存在：{stream_name}")
            resolved.append((stream_name, group_id, stream.log_stream_id))
        return resolved

    def iter_log_pages(self, window_start: datetime, window_end: datetime) -> Iterable[list[Any]]:
        self.validate_settings()
        from huaweicloudsdklts.v2 import ListLogsRequest, QueryLtsLogParams

        client, _ = self._sdk()
        start_ms = int(window_start.replace(tzinfo=BEIJING_TZ).astimezone(timezone.utc).timestamp() * 1000)
        end_ms = int(window_end.replace(tzinfo=BEIJING_TZ).astimezone(timezone.utc).timestamp() * 1000) - 1
        for stream_name, group_id, stream_id in self._resolve_streams(client):
            total = 0
            cursor = ""
            seen_cursors: set[str] = set()
            for page_number in range(1, 1001):
                body = QueryLtsLogParams(
                    start_time=str(start_ms),
                    end_time=str(end_ms),
                    limit=settings.huawei_lts_page_size,
                    is_desc=True,
                    search_type="forwards" if cursor else "init",
                    line_num=cursor or None,
                    highlight=False,
                    is_count=False,
                )
                request = ListLogsRequest(log_group_id=group_id, log_stream_id=stream_id, body=body)
                response = client.list_logs(request)
                page = list(response.logs or [])
                total += len(page)
                logger.info(
                    "Huawei LTS slow-query page fetched: stream=%s page=%s page_count=%s total=%s",
                    stream_name, page_number, len(page), total,
                )
                complete = not page or len(page) < settings.huawei_lts_page_size or bool(
                    getattr(response, "is_query_complete", False)
                )
                next_cursor = ""
                if page and not complete:
                    next_cursor = str(
                        getattr(page[-1], "line_num", "") or _as_dict(page[-1]).get("line_num") or ""
                    )
                    if not next_cursor or next_cursor in seen_cursors:
                        raise RuntimeError(f"LTS 日志流 {stream_name} 分页游标未推进，已停止同步以避免无限请求")
                yield LtsLogPage(page, stream_name, f"{group_id}/{stream_id}")
                if complete:
                    break
                seen_cursors.add(next_cursor)
                cursor = next_cursor
            else:
                raise RuntimeError(f"LTS 日志流 {stream_name} 同步超过 1000 页安全上限")

    def list_logs(self, window_start: datetime, window_end: datetime) -> list[Any]:
        """Compatibility helper for callers that explicitly need all logs."""
        logs: list[Any] = []
        for page in self.iter_log_pages(window_start, window_end):
            logs.extend(page)
        return logs


class SlowQuerySyncService:
    def __init__(self, gateway: HuaweiLtsSlowQueryGateway | None = None) -> None:
        self.gateway = gateway or HuaweiLtsSlowQueryGateway()

    def validate_settings(self) -> None:
        self.gateway.validate_settings()

    @staticmethod
    def recover_interrupted_runs() -> int:
        """Mark process-local jobs interrupted by a previous backend shutdown."""
        db = SessionLocal()
        try:
            now = beijing_now()
            runs = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.status == "running").all()
            for run in runs:
                run.status = "failed"
                run.finished_at = now
                run.error_message = "后端进程中断，同步结果未知；可手动补拉原时间窗口"
            db.commit()
            return len(runs)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _create_run(self, trigger_type: str, window_start: datetime, window_end: datetime, user_id: int | None, username: str) -> int:
        db = SessionLocal()
        try:
            run = SlowQuerySyncRun(
                trigger_type=trigger_type,
                status="running",
                window_start=window_start,
                window_end=window_end,
                started_at=beijing_now(),
                create_user=user_id,
                update_user=user_id,
                created_by_name=username,
            )
            db.add(run)
            db.commit()
            db.refresh(run)
            return run.id
        finally:
            db.close()

    def start_manual(self, user_id: int, username: str) -> int:
        now = beijing_now()
        minutes = settings.slow_query_manual_sync_minutes
        return self._start_window("manual", now - timedelta(minutes=minutes), now, user_id, username)

    def start_previous_day_manual(self, user_id: int, username: str) -> int:
        window_start, window_end = previous_beijing_day()
        return self._start_window("manual", window_start, window_end, user_id, username)

    def start_custom_manual(
        self, window_start: datetime, window_end: datetime, user_id: int, username: str
    ) -> int:
        now = beijing_now()
        window_start = self._beijing_naive(window_start)
        window_end = self._beijing_naive(window_end)
        if window_start >= window_end:
            raise ValueError("同步开始时间必须早于结束时间")
        if window_end > now:
            raise ValueError("同步结束时间不能晚于当前时间")
        if window_end - window_start > timedelta(days=1):
            raise ValueError("自定义同步时间范围不能超过 24 小时")
        if window_start < now - timedelta(days=_CUSTOM_SYNC_LOOKBACK_DAYS):
            raise ValueError(f"自定义同步时间不能早于最近 {_CUSTOM_SYNC_LOOKBACK_DAYS} 天")
        return self._start_window("manual", window_start, window_end, user_id, username)

    def retry_failed_run(self, retry_run_id: int, user_id: int, username: str) -> int:
        db = SessionLocal()
        try:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == retry_run_id).first()
            if not run:
                raise ValueError("待补拉的同步记录不存在")
            if run.status != "failed":
                raise ValueError("仅失败的同步记录可以补拉")
            window_start, window_end = run.window_start, run.window_end
        finally:
            db.close()
        if window_start < beijing_now() - timedelta(days=settings.slow_query_retention_days):
            raise ValueError(f"失败同步窗口已超过最近 {settings.slow_query_retention_days} 天，无法补拉")
        return self._start_window("retry", window_start, window_end, user_id, username)

    @staticmethod
    def _beijing_naive(value: datetime) -> datetime:
        if value.tzinfo:
            return value.astimezone(BEIJING_TZ).replace(tzinfo=None)
        return value

    def _start_window(
        self, trigger_type: str, window_start: datetime, window_end: datetime, user_id: int, username: str
    ) -> int:
        self.validate_settings()
        if not _sync_lock.acquire(blocking=False):
            raise RuntimeError("慢 SQL 同步正在执行，请稍后再试")
        run_id = 0
        try:
            run_id = self._create_run(trigger_type, window_start, window_end, user_id, username)
            thread = threading.Thread(
                target=self._execute,
                args=(run_id,),
                kwargs={"lock_already_held": True},
                name=f"slow-query-sync-{run_id}",
                daemon=True,
            )
            thread.start()
            return run_id
        except Exception:
            _sync_lock.release()
            raise

    def sync_previous_day(self) -> int:
        self.validate_settings()
        if not _sync_lock.acquire(blocking=False):
            raise RuntimeError("慢 SQL 同步正在执行，请跳过本次定时任务")
        try:
            window_start, window_end = previous_beijing_day()
            run_id = self._create_run("scheduled", window_start, window_end, None, "scheduler")
        except Exception:
            _sync_lock.release()
            raise
        self._execute(run_id, lock_already_held=True, raise_errors=True)
        return run_id

    def _existing_source_keys(self, db: Any, keys: list[str]) -> set[str]:
        existing: set[str] = set()
        for batch in _chunks(keys, 500):
            existing.update(row[0] for row in db.query(SlowQueryEvent.source_key).filter(SlowQueryEvent.source_key.in_(batch)).all())
        return existing

    def _cleanup(self, db: Any, now: datetime) -> int:
        cutoff = now - timedelta(days=settings.slow_query_retention_days)
        deleted = db.query(SlowQueryEvent).filter(SlowQueryEvent.occurred_at < cutoff).delete(synchronize_session=False)
        db.query(SlowQueryFingerprint).filter(
            SlowQueryFingerprint.sample_occurred_at.isnot(None),
            SlowQueryFingerprint.sample_occurred_at < cutoff,
        ).update({
            SlowQueryFingerprint.sample_raw_sql: "",
            SlowQueryFingerprint.sample_occurred_at: None,
            SlowQueryFingerprint.sample_stream_name: "",
            SlowQueryFingerprint.sample_truncated: 0,
        }, synchronize_session=False)
        db.query(SlowQuerySyncRun).filter(
            SlowQuerySyncRun.started_at < cutoff,
            SlowQuerySyncRun.status != "running",
        ).delete(synchronize_session=False)
        db.query(SlowQueryFingerprint).filter(
            ~SlowQueryFingerprint.id.in_(select(SlowQueryEvent.fingerprint_id)),
            SlowQueryFingerprint.governance_updated_at.is_(None),
        ).delete(synchronize_session=False)
        return deleted

    @staticmethod
    def _finalize_governance_effects(
        db: Any,
        covered_until: datetime,
        now: datetime,
        current_window: tuple[datetime, datetime] | None = None,
    ) -> int:
        histories = db.query(SlowQueryGovernanceHistory).filter(
            SlowQueryGovernanceHistory.status == "resolved",
            SlowQueryGovernanceHistory.effect_status == "observing",
            SlowQueryGovernanceHistory.observation_window_end <= covered_until,
        ).all()
        histories = [
            history for history in histories
            if SlowQuerySyncService._is_window_fully_covered(
                db, history.changed_at, history.observation_window_end, current_window
            )
        ]
        if not histories:
            return 0
        history_ids = {history.fingerprint_id for history in histories}
        earliest = min(history.changed_at for history in histories)
        latest = max(history.observation_window_end for history in histories)
        events = db.query(
            SlowQueryEvent.fingerprint_id,
            SlowQueryEvent.occurred_at,
            SlowQueryEvent.query_time,
        ).filter(
            SlowQueryEvent.fingerprint_id.in_(history_ids),
            SlowQueryEvent.occurred_at >= earliest,
            SlowQueryEvent.occurred_at < latest,
        ).all()
        grouped: dict[int, list[Any]] = {fingerprint_id: [] for fingerprint_id in history_ids}
        for event in events:
            grouped[event.fingerprint_id].append(event)
        finalized = 0
        for history in histories:
            after = [
                event for event in grouped[history.fingerprint_id]
                if history.changed_at <= event.occurred_at < history.observation_window_end
            ]
            after_event_count = len(after)
            after_total_query_time = round(sum(float(event.query_time or 0) for event in after), 2)
            baseline_daily = float(history.baseline_total_query_time or 0) / 7
            after_daily = after_total_query_time / 7
            effect_status = "improved" if not after or (baseline_daily > 0 and after_daily <= baseline_daily * 0.5) else "recurring"
            finalized += db.query(SlowQueryGovernanceHistory).filter(
                SlowQueryGovernanceHistory.id == history.id,
                SlowQueryGovernanceHistory.effect_status == "observing",
            ).update({
                SlowQueryGovernanceHistory.after_event_count: after_event_count,
                SlowQueryGovernanceHistory.after_total_query_time: after_total_query_time,
                SlowQueryGovernanceHistory.effect_status: effect_status,
                SlowQueryGovernanceHistory.evaluated_at: now,
            }, synchronize_session=False)
        return finalized

    @staticmethod
    def _is_window_fully_covered(
        db: Any,
        window_start: datetime,
        window_end: datetime,
        current_window: tuple[datetime, datetime] | None = None,
    ) -> bool:
        intervals = [
            (row.window_start, row.window_end)
            for row in db.query(SlowQuerySyncRun.window_start, SlowQuerySyncRun.window_end).filter(
                SlowQuerySyncRun.status == "success",
                SlowQuerySyncRun.window_end > window_start,
                SlowQuerySyncRun.window_start < window_end,
            ).all()
        ]
        if current_window:
            intervals.append(current_window)
        cursor = window_start
        for start, end in sorted(intervals):
            if end <= cursor:
                continue
            if start > cursor:
                return False
            cursor = max(cursor, end)
            if cursor >= window_end:
                return True
        return False

    @staticmethod
    def _run_window(run_id: int) -> tuple[datetime, datetime, str]:
        db = SessionLocal()
        try:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).first()
            if not run:
                raise RuntimeError(f"慢 SQL 同步记录不存在：{run_id}")
            return run.window_start, run.window_end, run.trigger_type
        finally:
            db.close()

    def _persist_batch(
        self,
        run_id: int,
        parsed: list[dict[str, Any]],
        fetched_increment: int = 0,
        skipped_increment: int = 0,
    ) -> tuple[int, int]:
        db = SessionLocal()
        try:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).first()
            if not run or run.status != "running":
                raise RuntimeError(f"慢 SQL 同步记录状态异常：{run_id}")
            existing_keys = self._existing_source_keys(db, list({item["source_key"] for item in parsed}))
            seen_keys: set[str] = set(existing_keys)
            duplicate = 0
            pending: list[dict[str, Any]] = []
            for item in parsed:
                if item["source_key"] in seen_keys:
                    duplicate += 1
                    continue
                seen_keys.add(item["source_key"])
                pending.append(item)

            sample_candidates: dict[str, dict[str, Any]] = {}
            for item in parsed:
                current = sample_candidates.get(item["fingerprint"])
                if current is None or item["sample_occurred_at"] > current["sample_occurred_at"]:
                    sample_candidates[item["fingerprint"]] = item

            fingerprint_samples: dict[str, dict[str, Any]] = {}
            for item in pending:
                current = fingerprint_samples.get(item["fingerprint"])
                if current is None or item["sample_occurred_at"] > current["sample_occurred_at"]:
                    fingerprint_samples[item["fingerprint"]] = item
            fingerprint_cache: dict[str, SlowQueryFingerprint] = {}
            for fingerprint_keys in _chunks(list(sample_candidates), 500):
                fingerprints = db.query(SlowQueryFingerprint).filter(
                    SlowQueryFingerprint.fingerprint.in_(fingerprint_keys)
                ).all()
                fingerprint_cache.update({item.fingerprint: item for item in fingerprints})
            database_groups = _application_database_groups(
                db, {item["database_name"] for item in sample_candidates.values()}
            )
            new_fingerprints = []
            for fingerprint_key, item in fingerprint_samples.items():
                if fingerprint_key in fingerprint_cache:
                    continue
                fingerprint = SlowQueryFingerprint(
                    fingerprint=fingerprint_key,
                    instance_id=item["instance_id"],
                    host=item["host"],
                    database_name=item["database_name"],
                    db_user=item["db_user"],
                    operation_type=item["operation_type"],
                    normalized_sql=item["normalized_sql"],
                    sample_raw_sql=item["sample_raw_sql"],
                    sample_occurred_at=item["sample_occurred_at"],
                    sample_stream_name=item["sample_stream_name"],
                    sample_truncated=item["sample_truncated"],
                    project_group=database_groups.get(_database_key(item["database_name"]), ""),
                    first_seen_at=item["occurred_at"],
                    last_seen_at=item["occurred_at"],
                )
                fingerprint_cache[fingerprint_key] = fingerprint
                new_fingerprints.append(fingerprint)
            if new_fingerprints:
                db.add_all(new_fingerprints)
                db.flush()

            # Existing events stay deduplicated. Their raw LTS payload can still
            # backfill a missing sample after this feature is deployed.
            for fingerprint_key, item in sample_candidates.items():
                fingerprint = fingerprint_cache.get(fingerprint_key)
                if not fingerprint:
                    continue
                project_group = database_groups.get(_database_key(item["database_name"]), "")
                if project_group and _can_auto_assign_project_group(fingerprint):
                    fingerprint.project_group = project_group
                if (
                    fingerprint.sample_occurred_at is None
                    or item["sample_occurred_at"] > fingerprint.sample_occurred_at
                ):
                    fingerprint.sample_raw_sql = item["sample_raw_sql"]
                    fingerprint.sample_occurred_at = item["sample_occurred_at"]
                    fingerprint.sample_stream_name = item["sample_stream_name"]
                    fingerprint.sample_truncated = item["sample_truncated"]

            for item in pending:
                fingerprint = fingerprint_cache[item["fingerprint"]]
                fingerprint.first_seen_at = min(fingerprint.first_seen_at, item["occurred_at"])
                fingerprint.last_seen_at = max(fingerprint.last_seen_at, item["occurred_at"])
                db.add(SlowQueryEvent(
                    fingerprint_id=fingerprint.id,
                    source_key=item["source_key"],
                    source_line_num=item["source_line_num"],
                    occurred_at=item["occurred_at"],
                    query_time=item["query_time"],
                    lock_time=item["lock_time"],
                    rows_examined=item["rows_examined"],
                    rows_sent=item["rows_sent"],
                    killed=item["killed"],
                ))
            inserted = len(pending)

            run.fetched_count += fetched_increment
            run.inserted_count += inserted
            run.duplicate_count += duplicate
            run.skipped_count += skipped_increment
            db.commit()
            return inserted, duplicate
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _complete_run(self, run_id: int) -> None:
        db = SessionLocal()
        try:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).first()
            if not run or run.status != "running":
                raise RuntimeError(f"慢 SQL 同步记录状态异常：{run_id}")
            now = beijing_now()
            finalized = self._finalize_governance_effects(
                db, run.window_end, now, (run.window_start, run.window_end)
            )
            run.deleted_count = self._cleanup(db, now)
            run.status = "success"
            run.finished_at = now
            db.commit()
            logger.info(
                "Slow-query sync completed: run_id=%s fetched=%s inserted=%s duplicate=%s skipped=%s deleted=%s governance_finalized=%s",
                run.id,
                run.fetched_count,
                run.inserted_count,
                run.duplicate_count,
                run.skipped_count,
                run.deleted_count,
                finalized,
            )
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _fail_run(run_id: int, exc: Exception) -> None:
        db = SessionLocal()
        try:
            failed = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).first()
            if failed and failed.status == "running":
                failed.status = "failed"
                failed.finished_at = beijing_now()
                failed.error_message = str(exc)[:1000]
                db.commit()
        except Exception:
            db.rollback()
            logger.exception("Failed to persist slow-query sync failure: run_id=%s", run_id)
        finally:
            db.close()

    def _execute(self, run_id: int, lock_already_held: bool = False, raise_errors: bool = False) -> None:
        acquired_here = False
        if not lock_already_held:
            acquired_here = _sync_lock.acquire(blocking=False)
            if not acquired_here:
                raise RuntimeError("慢 SQL 同步正在执行")
        try:
            window_start, window_end, trigger_type = self._run_window(run_id)
            logger.info(
                "Slow-query sync started: run_id=%s trigger=%s window=%s..%s db_batch_size=%s",
                run_id,
                trigger_type,
                window_start,
                window_end,
                settings.slow_query_db_batch_size,
            )
            for page in self.gateway.iter_log_pages(window_start, window_end):
                parsed: list[dict[str, Any]] = []
                skipped = 0
                source_stream_id = getattr(page, "source_stream_id", "")
                source_stream_name = getattr(page, "stream_name", "")
                for log in page:
                    event = parse_lts_log(log, source_stream_id, source_stream_name)
                    if event:
                        parsed.append(event)
                    else:
                        skipped += 1
                batches: Iterable[list[dict[str, Any]]] = _chunks(
                    parsed, settings.slow_query_db_batch_size
                ) if parsed else ([],)
                for index, batch in enumerate(batches):
                    inserted, duplicate = self._persist_batch(
                        run_id,
                        batch,
                        fetched_increment=len(page) if index == 0 else 0,
                        skipped_increment=skipped if index == 0 else 0,
                    )
                    logger.info(
                        "Slow-query DB batch committed: run_id=%s batch_count=%s inserted=%s duplicate=%s",
                        run_id,
                        len(batch),
                        inserted,
                        duplicate,
                    )
            self._complete_run(run_id)
        except Exception as exc:
            logger.exception("Slow-query sync failed: run_id=%s", run_id)
            self._fail_run(run_id, exc)
            if raise_errors:
                raise
        finally:
            if lock_already_held or acquired_here:
                _sync_lock.release()


class SlowQueryReportService:
    def refresh_unassigned_project_groups(
        self, user_id: int, user_name: str = "", batch_size: int = 500
    ) -> int:
        """Backfill only untouched pending fingerprints from application database mappings."""
        db = SessionLocal()
        try:
            candidates = db.query(SlowQueryFingerprint).filter(
                SlowQueryFingerprint.governance_status == "pending",
                SlowQueryFingerprint.database_name != "",
                SlowQueryFingerprint.project_group == "",
                SlowQueryFingerprint.owner == "",
                SlowQueryFingerprint.remark == "",
                SlowQueryFingerprint.governance_updated_at.is_(None),
            )
            database_names = {row[0] for row in candidates.with_entities(
                SlowQueryFingerprint.database_name
            ).distinct().all()}
            database_groups = _application_database_groups(db, database_names)
            if not database_groups:
                return 0

            updated = 0
            last_id = 0
            while True:
                rows = candidates.filter(SlowQueryFingerprint.id > last_id).order_by(
                    SlowQueryFingerprint.id.asc()
                ).limit(batch_size).all()
                if not rows:
                    break
                last_id = rows[-1].id
                changed = 0
                for fingerprint in rows:
                    project_group = database_groups.get(_database_key(fingerprint.database_name), "")
                    if project_group and _can_auto_assign_project_group(fingerprint):
                        fingerprint.project_group = project_group
                        fingerprint.update_user = user_id
                        changed += 1
                if changed:
                    db.commit()
                    updated += changed
            logger.info(
                "Slow-query project-group refresh completed: user=%s updated=%s", user_name, updated
            )
            return updated
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _window_start(days: int) -> datetime:
        return datetime.combine(beijing_now().date() - timedelta(days=days - 1), time.min)

    @staticmethod
    def _window_bounds(days: int) -> tuple[datetime, datetime | None]:
        today = beijing_now().date()
        if days == 1:
            end = datetime.combine(today, time.min)
            return end - timedelta(days=1), end
        return datetime.combine(today - timedelta(days=days - 1), time.min), None

    @staticmethod
    def _governance_period_start(period: str, now: datetime) -> datetime:
        if period == "year":
            return datetime(now.year, 1, 1)
        quarter_month = ((now.month - 1) // 3) * 3 + 1
        return datetime(now.year, quarter_month, 1)

    @staticmethod
    def _latest_run(db: Any) -> dict[str, Any] | None:
        run = db.query(SlowQuerySyncRun).order_by(SlowQuerySyncRun.id.desc()).first()
        if not run:
            return None
        return {
            "id": run.id,
            "trigger_type": run.trigger_type,
            "status": run.status,
            "window_start": format_datetime(run.window_start),
            "window_end": format_datetime(run.window_end),
            "started_at": format_datetime(run.started_at),
            "finished_at": format_datetime(run.finished_at),
            "fetched_count": run.fetched_count,
            "inserted_count": run.inserted_count,
            "duplicate_count": run.duplicate_count,
            "skipped_count": run.skipped_count,
            "error_message": run.error_message,
        }

    @staticmethod
    def _filtered_fingerprint_ids(
        db: Any,
        start: datetime,
        instance_id: str = "",
        database_name: str = "",
        project_group: str = "",
        status: str = "",
        keyword: str = "",
        active_days_min: int = 0,
        end: datetime | None = None,
    ):
        stats = db.query(
            SlowQueryEvent.fingerprint_id.label("fingerprint_id"),
            func.count(func.distinct(func.date(SlowQueryEvent.occurred_at))).label("active_days"),
        ).filter(SlowQueryEvent.occurred_at >= start)
        if end is not None:
            stats = stats.filter(SlowQueryEvent.occurred_at < end)
        stats = stats.group_by(
            SlowQueryEvent.fingerprint_id
        ).subquery()
        query = db.query(stats.c.fingerprint_id).join(
            SlowQueryFingerprint, SlowQueryFingerprint.id == stats.c.fingerprint_id
        ).filter(SlowQueryFingerprint.database_name != "")
        if instance_id:
            query = query.filter(SlowQueryFingerprint.instance_id == instance_id)
        if database_name:
            query = query.filter(SlowQueryFingerprint.database_name == database_name)
        if project_group:
            query = query.filter(SlowQueryFingerprint.project_group == project_group.strip())
        if status:
            query = query.filter(SlowQueryFingerprint.governance_status == status)
        if active_days_min:
            query = query.filter(stats.c.active_days >= active_days_min)
        if keyword:
            term = f"%{keyword.strip()}%"
            query = query.filter(or_(
                SlowQueryFingerprint.normalized_sql.like(term),
                SlowQueryFingerprint.instance_id.like(term),
                SlowQueryFingerprint.database_name.like(term),
                SlowQueryFingerprint.project_group.like(term),
                SlowQueryFingerprint.owner.like(term),
            ))
        return query.subquery()

    def overview(
        self,
        days: int,
        instance_id: str = "",
        database_name: str = "",
        project_group: str = "",
        status: str = "",
        keyword: str = "",
        active_days_min: int = 0,
    ) -> dict[str, Any]:
        db = SessionLocal()
        try:
            start, end = self._window_bounds(days)
            fingerprint_ids = self._filtered_fingerprint_ids(
                db, start, instance_id, database_name, project_group, status, keyword, active_days_min, end
            )
            totals = db.query(
                func.count(SlowQueryEvent.id),
                func.count(func.distinct(SlowQueryEvent.fingerprint_id)),
                func.coalesce(func.sum(SlowQueryEvent.query_time), 0),
                func.coalesce(func.sum(SlowQueryEvent.killed), 0),
            ).filter(
                SlowQueryEvent.occurred_at >= start,
                SlowQueryEvent.fingerprint_id.in_(db.query(fingerprint_ids.c.fingerprint_id)),
            )
            if end is not None:
                totals = totals.filter(SlowQueryEvent.occurred_at < end)
            totals = totals.one()
            recurring = 0
            if days > 1:
                recurring = db.query(SlowQueryEvent.fingerprint_id).filter(
                    SlowQueryEvent.occurred_at >= start,
                    SlowQueryEvent.fingerprint_id.in_(db.query(fingerprint_ids.c.fingerprint_id)),
                ).group_by(SlowQueryEvent.fingerprint_id).having(
                    func.count(func.distinct(func.date(SlowQueryEvent.occurred_at))) >= min(5, days)
                ).count()
            databases = db.query(func.count(func.distinct(SlowQueryFingerprint.database_name))).filter(
                SlowQueryFingerprint.id.in_(db.query(fingerprint_ids.c.fingerprint_id))
            ).scalar() or 0
            return {
                "days": days,
                "event_count": totals[0] or 0,
                "fingerprint_count": totals[1] or 0,
                "total_query_time": round(float(totals[2] or 0), 2),
                "killed_count": totals[3] or 0,
                "recurring_count": recurring,
                "database_count": databases,
                "latest_sync": self._latest_run(db),
                "retention_days": settings.slow_query_retention_days,
                "manual_sync_minutes": settings.slow_query_manual_sync_minutes,
                "scheduled_sync_enabled": settings.huawei_lts_slow_query_enabled,
            }
        finally:
            db.close()

    def trend(
        self,
        days: int,
        instance_id: str = "",
        database_name: str = "",
        project_group: str = "",
        status: str = "",
        keyword: str = "",
        active_days_min: int = 0,
    ) -> list[dict[str, Any]]:
        db = SessionLocal()
        try:
            start, end = self._window_bounds(days)
            fingerprint_ids = self._filtered_fingerprint_ids(
                db, start, instance_id, database_name, project_group, status, keyword, active_days_min, end
            )
            rows = db.query(
                func.date(SlowQueryEvent.occurred_at).label("day"),
                func.count(SlowQueryEvent.id).label("event_count"),
                func.coalesce(func.sum(SlowQueryEvent.query_time), 0).label("total_query_time"),
                func.coalesce(func.sum(SlowQueryEvent.killed), 0).label("killed_count"),
            ).filter(
                SlowQueryEvent.occurred_at >= start,
                SlowQueryEvent.fingerprint_id.in_(db.query(fingerprint_ids.c.fingerprint_id)),
            )
            if end is not None:
                rows = rows.filter(SlowQueryEvent.occurred_at < end)
            rows = rows.group_by(
                func.date(SlowQueryEvent.occurred_at)
            ).order_by(func.date(SlowQueryEvent.occurred_at)).all()
            values = {str(row.day): row for row in rows}
            result = []
            for offset in range(days):
                day = (start.date() + timedelta(days=offset)).isoformat()
                row = values.get(day)
                result.append({
                    "date": day,
                    "event_count": int(row.event_count) if row else 0,
                    "total_query_time": round(float(row.total_query_time), 2) if row else 0,
                    "killed_count": int(row.killed_count) if row else 0,
                })
            return result
        finally:
            db.close()

    def governance_summary(
        self,
        period: str = "quarter",
        database_name: str = "",
        keyword: str = "",
        owner: str = "",
        project_group: str = "",
        effects_page: int = 1,
        effects_page_size: int = 10,
        effect_status: str = "",
    ) -> dict[str, Any]:
        """Summarize the current queue and durable outcomes for a governance reporting period."""
        db = SessionLocal()
        try:
            now = beijing_now()
            active_start = datetime.combine(
                now.date() - timedelta(days=settings.slow_query_retention_days - 1), time.min
            )
            report_start = self._governance_period_start(period, now)
            active_stats = db.query(
                SlowQueryEvent.fingerprint_id.label("fingerprint_id"),
                func.count(SlowQueryEvent.id).label("event_count"),
                func.coalesce(func.sum(SlowQueryEvent.query_time), 0).label("total_query_time"),
            ).filter(SlowQueryEvent.occurred_at >= active_start).group_by(
                SlowQueryEvent.fingerprint_id
            ).subquery()
            query = db.query(SlowQueryFingerprint, active_stats).join(
                active_stats, active_stats.c.fingerprint_id == SlowQueryFingerprint.id
            ).filter(SlowQueryFingerprint.database_name != "")
            if database_name:
                query = query.filter(SlowQueryFingerprint.database_name == database_name)
            if project_group:
                query = query.filter(SlowQueryFingerprint.project_group == project_group.strip())
            if owner:
                query = query.filter(SlowQueryFingerprint.owner == owner.strip())
            if keyword:
                term = f"%{keyword.strip()}%"
                query = query.filter(or_(
                    SlowQueryFingerprint.normalized_sql.like(term),
                    SlowQueryFingerprint.database_name.like(term),
                    SlowQueryFingerprint.project_group.like(term),
                    SlowQueryFingerprint.owner.like(term),
                ))
            rows = query.all()

            summary = {status: 0 for status in ("pending", "processing", "resolved", "ignored")}
            summary["unassigned_count"] = 0
            summary["unassigned_group_count"] = 0
            owners: dict[str, dict[str, Any]] = {}
            groups: dict[str, dict[str, Any]] = {}
            for row in rows:
                item = row[0]
                status = item.governance_status or "pending"
                if status in summary:
                    summary[status] += 1
                owner_name = item.owner.strip() or "未分配"
                if owner_name == "未分配" and status in ("pending", "processing"):
                    summary["unassigned_count"] += 1
                owner_row = owners.setdefault(owner_name, {
                    "owner": owner_name, "total": 0, "pending": 0, "processing": 0,
                    "resolved": 0, "ignored": 0, "total_query_time": 0.0,
                })
                owner_row["total"] += 1
                if status in ("pending", "processing", "resolved", "ignored"):
                    owner_row[status] += 1
                owner_row["total_query_time"] += float(row.total_query_time or 0)
                group_name = item.project_group.strip() or "未分配项目组"
                if group_name == "未分配项目组" and status in ("pending", "processing"):
                    summary["unassigned_group_count"] += 1
                group_row = groups.setdefault(group_name, {
                    "project_group": group_name, "total": 0, "pending": 0, "processing": 0,
                    "resolved": 0, "ignored": 0, "total_query_time": 0.0,
                })
                group_row["total"] += 1
                if status in ("pending", "processing", "resolved", "ignored"):
                    group_row[status] += 1
                group_row["total_query_time"] += float(row.total_query_time or 0)
            history_query = db.query(SlowQueryGovernanceHistory, SlowQueryFingerprint).join(
                SlowQueryFingerprint, SlowQueryFingerprint.id == SlowQueryGovernanceHistory.fingerprint_id
            ).filter(
                SlowQueryGovernanceHistory.status == "resolved",
                SlowQueryGovernanceHistory.effect_status.in_(("observing", "improved", "recurring")),
                SlowQueryGovernanceHistory.changed_at >= report_start,
                SlowQueryFingerprint.database_name != "",
            )
            if database_name:
                history_query = history_query.filter(SlowQueryFingerprint.database_name == database_name)
            if project_group:
                history_query = history_query.filter(
                    SlowQueryGovernanceHistory.project_group == project_group.strip()
                )
            if owner:
                history_query = history_query.filter(SlowQueryGovernanceHistory.owner == owner.strip())
            if keyword:
                term = f"%{keyword.strip()}%"
                history_query = history_query.filter(or_(
                    SlowQueryFingerprint.normalized_sql.like(term),
                    SlowQueryFingerprint.database_name.like(term),
                    SlowQueryGovernanceHistory.project_group.like(term),
                    SlowQueryGovernanceHistory.owner.like(term),
                ))
            summary["completed_count"] = history_query.filter(
                SlowQueryGovernanceHistory.effect_status.in_(("improved", "recurring"))
            ).count()
            summary["improved_count"] = history_query.filter(
                SlowQueryGovernanceHistory.effect_status == "improved"
            ).count()
            summary["recurring_count"] = history_query.filter(
                SlowQueryGovernanceHistory.effect_status == "recurring"
            ).count()
            summary["observing_count"] = history_query.filter(
                SlowQueryGovernanceHistory.effect_status == "observing"
            ).count()
            if effect_status:
                history_query = history_query.filter(SlowQueryGovernanceHistory.effect_status == effect_status)
            effects_total = history_query.count()
            history_rows = history_query.order_by(
                SlowQueryGovernanceHistory.changed_at.desc()
            ).offset((effects_page - 1) * effects_page_size).limit(effects_page_size).all()
            effects = self._governance_effects(db, history_rows, now)
            owner_items = sorted(
                owners.values(),
                key=lambda item: (item["pending"] + item["processing"], item["total_query_time"]),
                reverse=True,
            )
            for item in owner_items:
                item["total_query_time"] = round(item["total_query_time"], 2)
            group_items = sorted(
                groups.values(),
                key=lambda item: (item["pending"] + item["processing"], item["total_query_time"]),
                reverse=True,
            )
            for item in group_items:
                item["total_query_time"] = round(item["total_query_time"], 2)
            return {
                "period": period,
                "period_start": format_datetime(report_start),
                "summary": summary,
                "groups": group_items,
                "owners": owner_items,
                "effects": effects,
                "effects_total": effects_total,
                "effects_page": effects_page,
                "effects_page_size": effects_page_size,
                "comparison_days": 7,
                "comparison_basis": "每次保存已解决状态的治理时间",
            }
        finally:
            db.close()

    def weekly_project_group_distribution(self) -> dict[str, Any]:
        """Return only the active project-group backlog needed for the weekly email."""
        db = SessionLocal()
        try:
            now = beijing_now()
            active_days = min(30, settings.slow_query_retention_days)
            start = datetime.combine(
                now.date() - timedelta(days=active_days - 1), time.min
            )
            active_stats = db.query(
                SlowQueryEvent.fingerprint_id.label("fingerprint_id"),
                func.count(SlowQueryEvent.id).label("event_count"),
                func.coalesce(func.sum(SlowQueryEvent.query_time), 0).label("total_query_time"),
            ).filter(SlowQueryEvent.occurred_at >= start).group_by(
                SlowQueryEvent.fingerprint_id
            ).subquery()
            rows = db.query(
                SlowQueryFingerprint.project_group,
                SlowQueryFingerprint.governance_status,
                active_stats.c.event_count,
                active_stats.c.total_query_time,
            ).join(active_stats, active_stats.c.fingerprint_id == SlowQueryFingerprint.id).filter(
                SlowQueryFingerprint.database_name != ""
            ).all()
            summary = {status: 0 for status in ("pending", "processing", "resolved", "ignored")}
            summary["unassigned_group_count"] = 0
            groups: dict[str, dict[str, Any]] = {}
            for project_group, status, _event_count, total_query_time in rows:
                status = status or "pending"
                if status in summary:
                    summary[status] += 1
                group_name = str(project_group or "").strip() or "未分配项目组"
                if group_name == "未分配项目组" and status in ("pending", "processing"):
                    summary["unassigned_group_count"] += 1
                group = groups.setdefault(group_name, {
                    "project_group": group_name, "total": 0, "pending": 0, "processing": 0,
                    "resolved": 0, "ignored": 0, "total_query_time": 0.0,
                })
                group["total"] += 1
                if status in ("pending", "processing", "resolved", "ignored"):
                    group[status] += 1
                group["total_query_time"] += float(total_query_time or 0)
            items = sorted(
                groups.values(),
                key=lambda item: (item["pending"] + item["processing"], item["total_query_time"]),
                reverse=True,
            )
            for item in items:
                item["total_query_time"] = round(item["total_query_time"], 2)
                item["total_query_time_label"] = _format_duration(item["total_query_time"])
            return {
                "generated_at": format_datetime(now),
                "window_start": format_datetime(start),
                "window_end": format_datetime(now),
                "active_days": active_days,
                "summary": summary,
                "groups": items,
            }
        finally:
            db.close()

    @staticmethod
    def _governance_effects(db: Any, rows: list[Any], now: datetime) -> list[dict[str, Any]]:
        if not rows:
            return []
        observing = [row[0] for row in rows if row[0].effect_status == "observing"]
        fingerprint_ids = {history.fingerprint_id for history in observing}
        earliest = min((history.changed_at for history in observing), default=now)
        latest = max((min(now, history.observation_window_end) for history in observing), default=now)
        events = db.query(
            SlowQueryEvent.fingerprint_id,
            SlowQueryEvent.occurred_at,
            SlowQueryEvent.query_time,
        ).filter(
            SlowQueryEvent.fingerprint_id.in_(fingerprint_ids),
            SlowQueryEvent.occurred_at >= earliest,
            SlowQueryEvent.occurred_at < latest,
        ).all()
        grouped: dict[int, list[Any]] = {fingerprint_id: [] for fingerprint_id in fingerprint_ids}
        for event in events:
            grouped[event.fingerprint_id].append(event)

        result = []
        for history, item in rows:
            window_end = min(now, history.observation_window_end)
            observed_days = max(0.0, (window_end - history.changed_at).total_seconds() / 86400)
            if history.effect_status == "observing":
                after = [
                    event for event in grouped.get(item.id, [])
                    if history.changed_at <= event.occurred_at < window_end
                ]
                after_count = len(after)
                after_time = sum(float(event.query_time or 0) for event in after)
            else:
                after_count = history.after_event_count
                after_time = float(history.after_total_query_time or 0)
            result.append({
                "id": item.id,
                "fingerprint": item.fingerprint,
                "normalized_sql": item.normalized_sql,
                "database_name": item.database_name,
                "project_group": history.project_group.strip() or "未分配项目组",
                "owner": history.owner.strip() or "未分配",
                "resolved_at": format_datetime(history.changed_at),
                "observed_days": round(observed_days, 1),
                "before_event_count": history.baseline_event_count,
                "after_event_count": after_count,
                "before_total_query_time": round(float(history.baseline_total_query_time or 0), 2),
                "after_total_query_time": round(after_time, 2),
                "effect_status": history.effect_status,
                "evaluated_at": format_datetime(history.evaluated_at),
            })
        return result

    def list_fingerprints(
        self,
        days: int,
        page: int,
        page_size: int,
        instance_id: str = "",
        database_name: str = "",
        project_group: str = "",
        status: str = "",
        keyword: str = "",
        active_days_min: int = 0,
        rank_by: str = "total_time",
        sort_order: str = "desc",
    ) -> dict[str, Any]:
        db = SessionLocal()
        try:
            start, end = self._window_bounds(days)
            stats = db.query(
                SlowQueryEvent.fingerprint_id.label("fingerprint_id"),
                func.count(SlowQueryEvent.id).label("event_count"),
                func.count(func.distinct(func.date(SlowQueryEvent.occurred_at))).label("active_days"),
                func.sum(SlowQueryEvent.query_time).label("total_query_time"),
                func.avg(SlowQueryEvent.query_time).label("avg_query_time"),
                func.max(SlowQueryEvent.query_time).label("max_query_time"),
                func.avg(SlowQueryEvent.rows_examined).label("avg_rows_examined"),
                func.max(SlowQueryEvent.rows_examined).label("max_rows_examined"),
                func.sum(SlowQueryEvent.killed).label("killed_count"),
                func.max(SlowQueryEvent.occurred_at).label("last_seen_at"),
            ).filter(SlowQueryEvent.occurred_at >= start)
            if end is not None:
                stats = stats.filter(SlowQueryEvent.occurred_at < end)
            stats = stats.group_by(SlowQueryEvent.fingerprint_id).subquery()
            query = db.query(SlowQueryFingerprint, stats).join(
                stats, stats.c.fingerprint_id == SlowQueryFingerprint.id
            ).filter(SlowQueryFingerprint.database_name != "")
            if instance_id:
                query = query.filter(SlowQueryFingerprint.instance_id == instance_id)
            if database_name:
                query = query.filter(SlowQueryFingerprint.database_name == database_name)
            if project_group:
                query = query.filter(SlowQueryFingerprint.project_group == project_group.strip())
            if status:
                query = query.filter(SlowQueryFingerprint.governance_status == status)
            if active_days_min:
                query = query.filter(stats.c.active_days >= active_days_min)
            if keyword:
                term = f"%{keyword.strip()}%"
                query = query.filter(or_(
                    SlowQueryFingerprint.normalized_sql.like(term),
                    SlowQueryFingerprint.instance_id.like(term),
                    SlowQueryFingerprint.database_name.like(term),
                    SlowQueryFingerprint.project_group.like(term),
                    SlowQueryFingerprint.owner.like(term),
                ))
            total = query.count()
            order_columns = {
                "count": stats.c.event_count,
                "max_time": stats.c.max_query_time,
                "rows": stats.c.max_rows_examined,
                "killed": stats.c.killed_count,
                "active_days": stats.c.active_days,
                "total_time": stats.c.total_query_time,
            }
            order_column = order_columns[rank_by]
            rows = query.order_by(
                order_column.asc() if sort_order == "asc" else order_column.desc(),
                stats.c.last_seen_at.desc(),
                SlowQueryFingerprint.id.asc(),
            ).offset(
                (page - 1) * page_size
            ).limit(page_size).all()
            items = []
            for row in rows:
                item = row[0]
                result = {
                    "id": item.id,
                    "fingerprint": item.fingerprint,
                    "instance_id": item.instance_id,
                    "host": item.host,
                    "database_name": item.database_name,
                    "db_user": item.db_user,
                    "operation_type": item.operation_type,
                    "normalized_sql": item.normalized_sql,
                    "governance_status": item.governance_status,
                    "owner": item.owner,
                    "project_group": item.project_group,
                    "remark": item.remark,
                    "event_count": int(row.event_count or 0),
                    "active_days": int(row.active_days or 0),
                    "total_query_time": round(float(row.total_query_time or 0), 2),
                    "avg_query_time": round(float(row.avg_query_time or 0), 3),
                    "max_query_time": round(float(row.max_query_time or 0), 3),
                    "avg_rows_examined": round(float(row.avg_rows_examined or 0)),
                    "max_rows_examined": int(row.max_rows_examined or 0),
                    "killed_count": int(row.killed_count or 0),
                    "last_seen_at": format_datetime(row.last_seen_at),
                }
                items.append(result)
            return {"total": total, "items": items}
        finally:
            db.close()

    def detail(self, fingerprint_id: int, days: int) -> dict[str, Any]:
        db = SessionLocal()
        try:
            item = db.query(SlowQueryFingerprint).filter(
                SlowQueryFingerprint.id == fingerprint_id,
                SlowQueryFingerprint.database_name != "",
            ).first()
            if not item:
                raise ValueError("慢 SQL 指纹不存在")
            start, end = self._window_bounds(days)
            stats = db.query(
                func.count(SlowQueryEvent.id),
                func.count(func.distinct(func.date(SlowQueryEvent.occurred_at))),
                func.coalesce(func.sum(SlowQueryEvent.query_time), 0),
                func.coalesce(func.avg(SlowQueryEvent.query_time), 0),
                func.coalesce(func.max(SlowQueryEvent.query_time), 0),
                func.coalesce(func.avg(SlowQueryEvent.rows_examined), 0),
                func.coalesce(func.max(SlowQueryEvent.rows_examined), 0),
                func.coalesce(func.sum(SlowQueryEvent.killed), 0),
            ).filter(SlowQueryEvent.fingerprint_id == fingerprint_id, SlowQueryEvent.occurred_at >= start)
            if end is not None:
                stats = stats.filter(SlowQueryEvent.occurred_at < end)
            stats = stats.one()
            events = db.query(SlowQueryEvent).filter(
                SlowQueryEvent.fingerprint_id == fingerprint_id,
                SlowQueryEvent.occurred_at >= start,
            )
            if end is not None:
                events = events.filter(SlowQueryEvent.occurred_at < end)
            events = events.order_by(SlowQueryEvent.occurred_at.desc()).limit(5).all()
            return {
                "id": item.id,
                "fingerprint": item.fingerprint,
                "instance_id": item.instance_id,
                "host": item.host,
                "database_name": item.database_name,
                "db_user": item.db_user,
                "operation_type": item.operation_type,
                "normalized_sql": item.normalized_sql,
                "sample_raw_sql": item.sample_raw_sql,
                "sample_occurred_at": format_datetime(item.sample_occurred_at),
                "sample_stream_name": item.sample_stream_name,
                "sample_truncated": bool(item.sample_truncated),
                "governance_status": item.governance_status,
                "owner": item.owner,
                "project_group": item.project_group,
                "remark": item.remark,
                "first_seen_at": format_datetime(item.first_seen_at),
                "last_seen_at": format_datetime(item.last_seen_at),
                "event_count": int(stats[0] or 0),
                "active_days": int(stats[1] or 0),
                "total_query_time": round(float(stats[2] or 0), 2),
                "avg_query_time": round(float(stats[3] or 0), 3),
                "max_query_time": round(float(stats[4] or 0), 3),
                "avg_rows_examined": round(float(stats[5] or 0)),
                "max_rows_examined": int(stats[6] or 0),
                "killed_count": int(stats[7] or 0),
                "events": [{
                    "id": event.id,
                    "occurred_at": format_datetime(event.occurred_at),
                    "query_time": event.query_time,
                    "lock_time": event.lock_time,
                    "rows_examined": event.rows_examined,
                    "rows_sent": event.rows_sent,
                    "killed": bool(event.killed),
                } for event in events],
            }
        finally:
            db.close()

    def filters(self) -> dict[str, list[str]]:
        db = SessionLocal()
        try:
            start = self._window_start(settings.slow_query_retention_days)
            base = db.query(SlowQueryFingerprint).join(
                SlowQueryEvent, SlowQueryEvent.fingerprint_id == SlowQueryFingerprint.id
            ).filter(
                SlowQueryEvent.occurred_at >= start,
                SlowQueryFingerprint.database_name != "",
            )
            instances = [row[0] for row in base.with_entities(SlowQueryFingerprint.instance_id).filter(
                SlowQueryFingerprint.instance_id != ""
            ).distinct().order_by(SlowQueryFingerprint.instance_id).all()]
            active_databases = {row[0] for row in base.with_entities(
                SlowQueryFingerprint.database_name
            ).distinct().all()}
            history_databases = {row[0] for row in db.query(SlowQueryFingerprint.database_name).join(
                SlowQueryGovernanceHistory,
                SlowQueryGovernanceHistory.fingerprint_id == SlowQueryFingerprint.id,
            ).filter(SlowQueryFingerprint.database_name != "").distinct().all()}
            current_owners = {
                row[0].strip() for row in db.query(SlowQueryFingerprint.owner).filter(
                    SlowQueryFingerprint.owner != "",
                    SlowQueryFingerprint.database_name != "",
                ).distinct().all() if row[0].strip()
            }
            history_owners = {
                row[0].strip() for row in db.query(SlowQueryGovernanceHistory.owner).join(
                    SlowQueryFingerprint,
                    SlowQueryFingerprint.id == SlowQueryGovernanceHistory.fingerprint_id,
                ).filter(
                    SlowQueryGovernanceHistory.owner != "",
                    SlowQueryFingerprint.database_name != "",
                ).distinct().all() if row[0].strip()
            }
            current_groups = {
                row[0].strip() for row in db.query(SlowQueryFingerprint.project_group).filter(
                    SlowQueryFingerprint.project_group != "",
                    SlowQueryFingerprint.database_name != "",
                ).distinct().all() if row[0].strip()
            }
            history_groups = {
                row[0].strip() for row in db.query(SlowQueryGovernanceHistory.project_group).join(
                    SlowQueryFingerprint,
                    SlowQueryFingerprint.id == SlowQueryGovernanceHistory.fingerprint_id,
                ).filter(
                    SlowQueryGovernanceHistory.project_group != "",
                    SlowQueryFingerprint.database_name != "",
                ).distinct().all() if row[0].strip()
            }
            application_groups = {
                row[0].strip() for row in db.query(Application.project_group).filter(
                    Application.is_deleted == 0,
                    Application.project_group != "",
                ).distinct().all() if row[0].strip()
            }
            return {
                "instances": instances,
                "databases": sorted(active_databases | history_databases),
                "owners": sorted(current_owners | history_owners),
                "project_groups": sorted(current_groups | history_groups | application_groups),
            }
        finally:
            db.close()

    def update_governance(
        self,
        fingerprint_id: int,
        status: str,
        owner: str,
        remark: str,
        user_id: int,
        user_name: str = "",
        project_group: str = "",
    ) -> None:
        db = SessionLocal()
        try:
            item = db.query(SlowQueryFingerprint).filter(
                SlowQueryFingerprint.id == fingerprint_id,
                SlowQueryFingerprint.database_name != "",
            ).first()
            if not item:
                raise ValueError("慢 SQL 指纹不存在")
            owner = owner.strip()
            project_group = project_group.strip()
            remark = remark.strip()
            starts_resolution_cycle = status == "resolved" and item.governance_status != "resolved"
            latest = db.query(SlowQueryGovernanceHistory).filter(
                SlowQueryGovernanceHistory.fingerprint_id == fingerprint_id
            ).order_by(SlowQueryGovernanceHistory.id.desc()).first()
            if (
                latest
                and latest.status == status
                and latest.owner == owner
                and latest.project_group == project_group
                and latest.remark == remark
            ):
                return
            now = beijing_now()
            if item.governance_status == "resolved" and status != "resolved":
                db.query(SlowQueryGovernanceHistory).filter(
                    SlowQueryGovernanceHistory.fingerprint_id == fingerprint_id,
                    SlowQueryGovernanceHistory.status == "resolved",
                    SlowQueryGovernanceHistory.effect_status == "observing",
                ).update({
                    SlowQueryGovernanceHistory.effect_status: "reopened",
                    SlowQueryGovernanceHistory.evaluated_at: now,
                }, synchronize_session=False)
            baseline_start = None
            baseline_count = 0
            baseline_time = 0.0
            observation_end = None
            effect_status = ""
            if starts_resolution_cycle:
                baseline_start = now - timedelta(days=7)
                baseline = db.query(
                    func.count(SlowQueryEvent.id),
                    func.coalesce(func.sum(SlowQueryEvent.query_time), 0),
                ).filter(
                    SlowQueryEvent.fingerprint_id == fingerprint_id,
                    SlowQueryEvent.occurred_at >= baseline_start,
                    SlowQueryEvent.occurred_at < now,
                ).one()
                baseline_count = int(baseline[0] or 0)
                baseline_time = round(float(baseline[1] or 0), 2)
                observation_end = now + timedelta(days=7)
                effect_status = "observing"
            db.add(SlowQueryGovernanceHistory(
                fingerprint_id=fingerprint_id,
                status=status,
                owner=owner,
                project_group=project_group,
                remark=remark,
                changed_at=now,
                changed_by_name=user_name,
                baseline_window_start=baseline_start,
                baseline_window_end=now if starts_resolution_cycle else None,
                baseline_event_count=baseline_count,
                baseline_total_query_time=baseline_time,
                observation_window_end=observation_end,
                effect_status=effect_status,
                create_user=user_id,
            ))
            item.governance_status = status
            item.owner = owner
            item.project_group = project_group
            item.remark = remark
            item.update_user = user_id
            item.governance_updated_at = now
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def list_sync_runs(self, page: int, page_size: int) -> dict[str, Any]:
        db = SessionLocal()
        try:
            query = db.query(SlowQuerySyncRun)
            total = query.count()
            runs = query.order_by(SlowQuerySyncRun.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
            return {"total": total, "items": [self._latest_run_row(run) for run in runs]}
        finally:
            db.close()

    @staticmethod
    def _latest_run_row(run: SlowQuerySyncRun) -> dict[str, Any]:
        return {
            "id": run.id,
            "trigger_type": run.trigger_type,
            "status": run.status,
            "window_start": format_datetime(run.window_start),
            "window_end": format_datetime(run.window_end),
            "started_at": format_datetime(run.started_at),
            "finished_at": format_datetime(run.finished_at),
            "fetched_count": run.fetched_count,
            "inserted_count": run.inserted_count,
            "duplicate_count": run.duplicate_count,
            "skipped_count": run.skipped_count,
            "deleted_count": run.deleted_count,
            "error_message": run.error_message,
            "created_by_name": run.created_by_name,
        }


class SlowQueryExportService:
    """Generate bounded CSV exports outside request handling."""

    _status_labels = {
        "pending": "待认领",
        "processing": "治理中",
        "resolved": "已解决",
        "ignored": "已忽略",
    }

    @staticmethod
    def _is_admin(user: Any) -> bool:
        return any(getattr(role, "name", "") == "system_admin" for role in getattr(user, "roles", []))

    @staticmethod
    def _safe_csv_value(value: Any) -> str:
        text = str(value if value is not None else "")
        if text.lstrip().startswith(("=", "+", "-", "@")):
            return f"'{text}"
        return text

    @staticmethod
    def _file_path(run_id: int) -> Path:
        directory = Path(settings.slow_query_export_dir)
        return directory / f"slow-query-ranking-{run_id}.csv"

    @staticmethod
    def _run_row(run: SlowQueryExportRun) -> dict[str, Any]:
        return {
            "id": run.id,
            "status": run.status,
            "total_count": run.total_count,
            "exported_count": run.exported_count,
            "file_name": run.file_name,
            "file_size": run.file_size,
            "error_message": run.error_message,
            "started_at": format_datetime(run.started_at),
            "finished_at": format_datetime(run.finished_at),
            "expires_at": format_datetime(run.expires_at),
            "created_by_name": run.created_by_name,
        }

    @staticmethod
    def _cleanup_expired(db: Any, now: datetime) -> None:
        expired = db.query(SlowQueryExportRun).filter(
            SlowQueryExportRun.status == "success",
            SlowQueryExportRun.expires_at.is_not(None),
            SlowQueryExportRun.expires_at <= now,
        ).all()
        changed = False
        export_dir = Path(settings.slow_query_export_dir).resolve()
        for run in expired:
            path = Path(run.file_path).resolve() if run.file_path else None
            if path and export_dir in path.parents:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Unable to remove expired slow-query export: %s", path, exc_info=True)
            run.status = "expired"
            run.file_path = ""
            changed = True
        if changed:
            db.commit()

    @staticmethod
    def recover_interrupted_runs() -> int:
        db = SessionLocal()
        try:
            now = beijing_now()
            export_dir = Path(settings.slow_query_export_dir).resolve()
            runs = db.query(SlowQueryExportRun).filter(
                SlowQueryExportRun.status.in_(("queued", "running"))
            ).all()
            for run in runs:
                run.status = "failed"
                run.finished_at = now
                run.error_message = "后端进程中断，导出未完成；请重新创建导出任务"
            expired = db.query(SlowQueryExportRun).filter(
                SlowQueryExportRun.status == "success"
            ).all()
            for run in expired:
                path = Path(run.file_path).resolve() if run.file_path else None
                if not path or export_dir not in path.parents or not path.is_file():
                    run.status = "expired"
                    run.file_path = ""
                    run.error_message = "临时导出文件已清理，请重新创建导出任务"
            if runs or expired:
                db.commit()
            return len(runs)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def start(self, filters: dict[str, Any], user_id: int, username: str) -> int:
        if not _export_lock.acquire(blocking=False):
            raise RuntimeError("已有慢 SQL 导出任务正在生成，请完成后再创建")
        try:
            db = SessionLocal()
            try:
                now = beijing_now()
                self._cleanup_expired(db, now)
                active = db.query(SlowQueryExportRun.id).filter(
                    SlowQueryExportRun.status.in_(("queued", "running"))
                ).first()
                if active:
                    raise RuntimeError("已有慢 SQL 导出任务正在生成，请完成后再创建")
                watermark = db.query(func.max(SlowQueryEvent.id)).scalar() or 0
                run = SlowQueryExportRun(
                    status="queued",
                    filters_json=json.dumps(filters, ensure_ascii=False, separators=(",", ":")),
                    event_watermark_id=int(watermark),
                    created_by_name=username[:50],
                    create_user=user_id,
                    update_user=user_id,
                )
                db.add(run)
                db.commit()
                db.refresh(run)
                run_id = run.id
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()
            worker = threading.Thread(target=self._execute, args=(run_id,), daemon=True)
            worker.start()
            return run_id
        finally:
            _export_lock.release()

    @staticmethod
    def _selection(db: Any, filters: dict[str, Any], watermark: int) -> list[dict[str, Any]]:
        start, end = SlowQueryReportService._window_bounds(int(filters["days"]))
        stats = db.query(
            SlowQueryEvent.fingerprint_id.label("fingerprint_id"),
            func.count(SlowQueryEvent.id).label("event_count"),
            func.count(func.distinct(func.date(SlowQueryEvent.occurred_at))).label("active_days"),
            func.sum(SlowQueryEvent.query_time).label("total_query_time"),
            func.avg(SlowQueryEvent.query_time).label("avg_query_time"),
            func.max(SlowQueryEvent.query_time).label("max_query_time"),
            func.max(SlowQueryEvent.rows_examined).label("max_rows_examined"),
            func.sum(SlowQueryEvent.killed).label("killed_count"),
            func.max(SlowQueryEvent.occurred_at).label("last_seen_at"),
        ).filter(
            SlowQueryEvent.occurred_at >= start,
            SlowQueryEvent.id <= watermark,
        )
        if end is not None:
            stats = stats.filter(SlowQueryEvent.occurred_at < end)
        stats = stats.group_by(SlowQueryEvent.fingerprint_id).subquery()
        query = db.query(
            SlowQueryFingerprint.id.label("fingerprint_id"),
            stats.c.event_count,
            stats.c.active_days,
            stats.c.total_query_time,
            stats.c.avg_query_time,
            stats.c.max_query_time,
            stats.c.max_rows_examined,
            stats.c.killed_count,
            stats.c.last_seen_at,
        ).join(stats, stats.c.fingerprint_id == SlowQueryFingerprint.id).filter(
            SlowQueryFingerprint.database_name != ""
        )
        instance_id = filters.get("instance_id", "")
        database_name = filters.get("database_name", "")
        project_group = str(filters.get("project_group", "")).strip()
        status = filters.get("status", "")
        keyword = str(filters.get("keyword", "")).strip()
        active_days_min = int(filters.get("active_days_min", 0) or 0)
        if instance_id:
            query = query.filter(SlowQueryFingerprint.instance_id == instance_id)
        if database_name:
            query = query.filter(SlowQueryFingerprint.database_name == database_name)
        if project_group:
            query = query.filter(SlowQueryFingerprint.project_group == project_group)
        if status:
            query = query.filter(SlowQueryFingerprint.governance_status == status)
        if active_days_min:
            query = query.filter(stats.c.active_days >= active_days_min)
        if keyword:
            term = f"%{keyword}%"
            query = query.filter(or_(
                SlowQueryFingerprint.normalized_sql.like(term),
                SlowQueryFingerprint.instance_id.like(term),
                SlowQueryFingerprint.database_name.like(term),
                SlowQueryFingerprint.project_group.like(term),
                SlowQueryFingerprint.owner.like(term),
            ))
        order_columns = {
            "count": stats.c.event_count,
            "max_time": stats.c.max_query_time,
            "rows": stats.c.max_rows_examined,
            "killed": stats.c.killed_count,
            "active_days": stats.c.active_days,
            "total_time": stats.c.total_query_time,
        }
        order_column = order_columns[filters["rank_by"]]
        rows = query.order_by(
            order_column.asc() if filters["sort_order"] == "asc" else order_column.desc(),
            stats.c.last_seen_at.desc(),
            SlowQueryFingerprint.id.asc(),
        ).limit(settings.slow_query_export_max_rows + 1).all()
        if len(rows) > settings.slow_query_export_max_rows:
            raise ValueError(
                f"当前筛选结果超过 {settings.slow_query_export_max_rows} 条，请缩小筛选范围后导出"
            )
        return [{
            "id": int(row.fingerprint_id),
            "event_count": int(row.event_count or 0),
            "active_days": int(row.active_days or 0),
            "total_query_time": round(float(row.total_query_time or 0), 2),
            "avg_query_time": round(float(row.avg_query_time or 0), 3),
            "max_query_time": round(float(row.max_query_time or 0), 3),
            "max_rows_examined": int(row.max_rows_examined or 0),
            "killed_count": int(row.killed_count or 0),
            "last_seen_at": format_datetime(row.last_seen_at),
        } for row in rows]

    def _mark_failed(self, run_id: int, message: str) -> None:
        db = SessionLocal()
        try:
            run = db.query(SlowQueryExportRun).filter(SlowQueryExportRun.id == run_id).first()
            if run:
                run.status = "failed"
                run.finished_at = beijing_now()
                run.error_message = message[:1000]
                db.commit()
        except Exception:
            db.rollback()
            logger.exception("Unable to save slow-query export failure: run=%s", run_id)
        finally:
            db.close()

    def _execute(self, run_id: int) -> None:
        _export_lock.acquire()
        temporary_path: Path | None = None
        try:
            db = SessionLocal()
            try:
                run = db.query(SlowQueryExportRun).filter(SlowQueryExportRun.id == run_id).first()
                if not run:
                    return
                run.status = "running"
                run.started_at = beijing_now()
                run.error_message = ""
                db.commit()
                filters = json.loads(run.filters_json)
                selection = self._selection(db, filters, run.event_watermark_id)
                if not selection:
                    raise ValueError("当前筛选条件下没有可导出的慢 SQL")
                run.selection_json = json.dumps(selection, ensure_ascii=False, separators=(",", ":"))
                run.total_count = len(selection)
                db.commit()

                file_path = self._file_path(run_id)
                file_path.parent.mkdir(parents=True, exist_ok=True)
                temporary_path = file_path.with_suffix(".csv.part")
                header = [
                    "SQL 模板", "实例", "数据库", "项目组", "负责人", "治理状态",
                    "出现次数", "活跃天数", "累计耗时（秒）", "平均耗时（秒）", "最大耗时（秒）",
                    "最大扫描行", "被 Kill 次数", "最近出现", "定位样本时间", "定位样本日志流",
                    "定位样本 SQL", "样本是否截断",
                ]
                with temporary_path.open("w", encoding="utf-8-sig", newline="") as csv_file:
                    writer = csv.writer(csv_file, lineterminator="\r\n")
                    writer.writerow(header)
                    for chunk in _chunks(selection, settings.slow_query_export_batch_size):
                        fingerprint_ids = [row["id"] for row in chunk]
                        fingerprints = db.query(SlowQueryFingerprint).filter(
                            SlowQueryFingerprint.id.in_(fingerprint_ids)
                        ).all()
                        by_id = {item.id: item for item in fingerprints}
                        for metric in chunk:
                            item = by_id.get(metric["id"])
                            if not item:
                                continue
                            writer.writerow([self._safe_csv_value(value) for value in [
                                item.normalized_sql,
                                item.instance_id,
                                item.database_name,
                                item.project_group or "未分配",
                                item.owner or "未分配",
                                self._status_labels.get(item.governance_status, item.governance_status),
                                metric["event_count"],
                                metric["active_days"],
                                metric["total_query_time"],
                                metric["avg_query_time"],
                                metric["max_query_time"],
                                metric["max_rows_examined"],
                                metric["killed_count"],
                                metric["last_seen_at"],
                                format_datetime(item.sample_occurred_at),
                                item.sample_stream_name,
                                item.sample_raw_sql,
                                "是（LTS 样本已按 64 KB 截断）" if item.sample_truncated else "否",
                            ]])
                        csv_file.flush()
                        if csv_file.tell() > settings.slow_query_export_max_bytes:
                            raise ValueError(
                                f"导出文件超过 {settings.slow_query_export_max_bytes // (1024 * 1024)} MB 安全上限，请缩小筛选范围"
                            )
                        run.exported_count += sum(1 for metric in chunk if metric["id"] in by_id)
                        db.commit()
                os.replace(temporary_path, file_path)
                run.status = "success"
                run.file_name = f"慢SQL排行_近{filters['days']}天_{run.id}.csv"
                run.file_path = str(file_path)
                run.file_size = file_path.stat().st_size
                run.finished_at = beijing_now()
                run.expires_at = run.finished_at + timedelta(hours=settings.slow_query_export_retention_hours)
                db.commit()
                logger.info("Slow-query export completed: run=%s rows=%s bytes=%s", run_id, run.exported_count, run.file_size)
            except Exception as exc:
                db.rollback()
                if temporary_path:
                    temporary_path.unlink(missing_ok=True)
                self._mark_failed(run_id, str(exc) or "导出失败")
                logger.exception("Slow-query export failed: run=%s", run_id)
            finally:
                db.close()
        finally:
            _export_lock.release()

    def list_runs(self, current_user: Any, page: int, page_size: int) -> dict[str, Any]:
        db = SessionLocal()
        try:
            self._cleanup_expired(db, beijing_now())
            query = db.query(SlowQueryExportRun)
            if not self._is_admin(current_user):
                query = query.filter(SlowQueryExportRun.create_user == current_user.id)
            total = query.count()
            rows = query.order_by(SlowQueryExportRun.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
            return {"total": total, "items": [self._run_row(row) for row in rows]}
        finally:
            db.close()

    def file_for_download(self, run_id: int, current_user: Any) -> tuple[Path, str]:
        db = SessionLocal()
        try:
            self._cleanup_expired(db, beijing_now())
            run = db.query(SlowQueryExportRun).filter(SlowQueryExportRun.id == run_id).first()
            if not run or (not self._is_admin(current_user) and run.create_user != current_user.id):
                raise ValueError("导出任务不存在或无权下载")
            if run.status != "success":
                raise ValueError("导出文件尚未生成或已过期")
            path = Path(run.file_path).resolve()
            export_dir = Path(settings.slow_query_export_dir).resolve()
            if export_dir not in path.parents or not path.is_file():
                raise ValueError("导出文件不存在或已过期")
            return path, run.file_name or path.name
        finally:
            db.close()
