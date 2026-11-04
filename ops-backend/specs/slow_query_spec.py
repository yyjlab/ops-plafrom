import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.slow_query import SlowQueryEvent, SlowQueryExportRun, SlowQueryFingerprint, SlowQueryGovernanceHistory, SlowQuerySyncRun
from app.models.application import Application
from app.core.deps import require_slow_query_access, require_system_admin
from app.schemas.slow_query import SlowQueryGovernanceUpdate
from app.services import slow_query_scheduler
from app.services.slow_query_service import (
    HuaweiLtsSlowQueryGateway,
    LtsLogPage,
    SlowQueryReportService,
    SlowQueryExportService,
    SlowQuerySyncService,
    normalize_sql,
    parse_lts_log,
    previous_beijing_day,
)


GH_OST_LOCK_CASES = (
    ("lock /* gh-ost */ tables `market`.`device` write", True),
    ("LOCK /* GH-OST */ TABLES `market`.`device` WRITE", True),
    ("LOCK  /* gh-ost */  TABLES `market`.`device` WRITE", True),
    ("LOCK /*gh-ost*/ TABLES `market`.`device` WRITE", True),
    ("LOCK/*gh-ost*/TABLES `market`.`device` WRITE", True),
    ("\t LoCk\n/*\tGh-OsT\r\n*/\tTaBlEs `market`.`device` WRITE", True),
    ("LOCK TABLES `market`.`device` WRITE", False),
    ("ALTER /* gh-ost */ TABLE `market`.`device` ADD COLUMN flag INT", False),
    ("LOCK /* gh-ost-other */ TABLES `market`.`device` WRITE", False),
    ("LOCK /* gh-ost */ TABLESPACE example", False),
    ("SELECT 'LOCK /* gh-ost */ TABLES example'", False),
    ("", False),
)


class SlowQuerySchemaSpec(unittest.TestCase):
    def test_governance_status_accepts_only_supported_values(self):
        self.assertEqual(SlowQueryGovernanceUpdate(status="resolved").status, "resolved")
        with self.assertRaises(ValidationError):
            SlowQueryGovernanceUpdate(status="unknown")


class SlowQuerySchedulerSpec(unittest.TestCase):
    def test_scheduled_sync_runs_at_four_am_beijing_time(self):
        with patch.object(slow_query_scheduler, "_scheduler") as scheduler, patch.object(
            SlowQuerySyncService, "recover_interrupted_runs", return_value=0
        ), patch("app.services.slow_query_scheduler.settings.huawei_lts_slow_query_enabled", True):
            scheduler.running = False
            slow_query_scheduler.start_scheduler()

        sync_triggers = [call.args[1] for call in scheduler.add_job.call_args_list if call.kwargs.get("id") == "huawei_lts_slow_query_sync"]
        self.assertEqual(len(sync_triggers), 1)
        self.assertIn("hour='4'", str(sync_triggers[0]))
        self.assertIn("minute='0'", str(sync_triggers[0]))
        self.assertEqual(str(sync_triggers[0].timezone), "Asia/Shanghai")


class SlowQueryNormalizationSpec(unittest.TestCase):
    def test_literal_values_and_in_list_lengths_share_one_template(self):
        first = normalize_sql(
            "select count(1) from device where id=123 and mobile='13800138000' and status in (1,2,3)"
        )
        second = normalize_sql(
            "SELECT COUNT(1) FROM device WHERE id=999 AND mobile='13900000000' AND status IN (8,9)"
        )

        self.assertEqual(first, second)
        self.assertNotIn("13800138000", first)
        self.assertEqual(first, "SELECT COUNT(?) FROM device WHERE id = ? AND mobile = ? AND status IN (?)")

    def test_comments_do_not_change_template(self):
        self.assertEqual(
            normalize_sql("SELECT * FROM orders WHERE id = 1 # request 123"),
            normalize_sql("SELECT * FROM orders WHERE id = 2 # request 456"),
        )

class SlowQueryPermissionSpec(unittest.TestCase):
    def test_normal_user_can_govern_but_cannot_start_manual_sync(self):
        user = SimpleNamespace(roles=[SimpleNamespace(name="normal_user")])

        self.assertIs(require_slow_query_access(user), user)
        with self.assertRaises(HTTPException) as context:
            require_system_admin(user)
        self.assertEqual(context.exception.status_code, 403)


class SlowQueryLogParsingSpec(unittest.TestCase):
    def _log(self, database="storage", instance_id="rds-1"):
        return {
            "line_num": "1787709890859000000",
            "content": json.dumps({
                "content": {
                    "query_time": 6.389,
                    "command_text": "SELECT * FROM device WHERE id = 123 AND mobile = '13800138000'",
                    "database": database,
                    "host": "10.2.0.233",
                    "instance_id": instance_id,
                    "lock_time": 0.001,
                    "operate_type": "SELECT",
                    "rows_examined": 12133,
                    "rows_sent": 1,
                    "start_time": "2026-08-26T02:04:50.000",
                    "user": "sysdb",
                    "killed": 0,
                }
            }),
        }

    def test_rds_utc_start_time_is_stored_as_beijing_time(self):
        event = parse_lts_log(self._log())

        self.assertIsNotNone(event)
        self.assertEqual(event["occurred_at"], datetime(2026, 8, 26, 10, 4, 50))
        self.assertEqual(event["rows_examined"], 12133)
        self.assertNotIn("13800138000", event["normalized_sql"])

    def test_database_and_instance_are_part_of_fingerprint(self):
        first = parse_lts_log(self._log(database="storage", instance_id="rds-1"))
        second = parse_lts_log(self._log(database="orders", instance_id="rds-1"))
        third = parse_lts_log(self._log(database="storage", instance_id="rds-2"))

        self.assertNotEqual(first["fingerprint"], second["fingerprint"])
        self.assertNotEqual(first["fingerprint"], third["fingerprint"])

    def test_host_separates_fingerprints_when_instance_id_is_missing(self):
        first_log = self._log(instance_id="")
        second_log = self._log(instance_id="")
        first_payload = json.loads(first_log["content"])
        second_payload = json.loads(second_log["content"])
        first_payload["content"]["host"] = "10.2.0.10"
        second_payload["content"]["host"] = "10.2.0.11"
        first_log["content"] = json.dumps(first_payload)
        second_log["content"] = json.dumps(second_payload)

        first = parse_lts_log(first_log)
        second = parse_lts_log(second_log)

        self.assertNotEqual(first["fingerprint"], second["fingerprint"])

    def test_unparseable_or_missing_sql_is_skipped(self):
        self.assertIsNone(parse_lts_log({"line_num": "1", "content": "not-json"}))
        self.assertIsNone(parse_lts_log({"line_num": "1", "content": "{}"}))

    def test_only_gh_ost_lock_tables_is_skipped(self):
        log = self._log()
        payload = json.loads(log["content"])
        for sql, should_skip in GH_OST_LOCK_CASES:
            if not sql:
                continue
            with self.subTest(sql=sql):
                payload["content"]["command_text"] = sql
                log["content"] = json.dumps(payload)
                self.assertEqual(parse_lts_log(log) is None, should_skip)

    def test_same_lts_event_has_stable_source_key(self):
        self.assertEqual(parse_lts_log(self._log())["source_key"], parse_lts_log(self._log())["source_key"])

    def test_same_log_from_different_streams_has_distinct_source_keys(self):
        first = parse_lts_log(self._log(), "group/pro-stream")
        second = parse_lts_log(self._log(), "group/mall-stream")

        self.assertNotEqual(first["source_key"], second["source_key"])

    def test_location_sample_keeps_original_sql_within_64_kb(self):
        log = self._log()
        payload = json.loads(log["content"])
        payload["content"]["command_text"] = "SELECT '" + ("x" * (64 * 1024)) + "'"
        log["content"] = json.dumps(payload)

        event = parse_lts_log(log, "group/pro-id", "long-query-pro")

        self.assertEqual(event["sample_stream_name"], "long-query-pro")
        self.assertTrue(event["sample_truncated"])
        self.assertLessEqual(len(event["sample_raw_sql"].encode("utf-8")), 64 * 1024)
        self.assertNotEqual(event["sample_raw_sql"], event["normalized_sql"])


class SlowQueryWindowSpec(unittest.TestCase):
    def test_previous_day_is_a_beijing_calendar_day(self):
        start, end = previous_beijing_day(datetime(2026, 9, 11, 2, 0, 0))

        self.assertEqual(start, datetime(2026, 9, 10, 0, 0, 0))
        self.assertEqual(end, datetime(2026, 9, 11, 0, 0, 0))

    def test_governance_period_uses_calendar_quarter_or_year(self):
        now = datetime(2026, 9, 14, 12)

        self.assertEqual(SlowQueryReportService._governance_period_start("quarter", now), datetime(2026, 7, 1))
        self.assertEqual(SlowQueryReportService._governance_period_start("year", now), datetime(2026, 1, 1))

    def test_one_day_uses_complete_previous_beijing_day(self):
        with patch("app.services.slow_query_service.beijing_now", return_value=datetime(2026, 10, 29, 12)):
            self.assertEqual(
                SlowQueryReportService._window_bounds(1),
                (datetime(2026, 10, 28), datetime(2026, 10, 29)),
            )
            self.assertEqual(
                SlowQueryReportService._window_bounds(7),
                (datetime(2026, 10, 23), None),
            )


class HuaweiLtsPaginationSpec(unittest.TestCase):
    def test_multi_stream_config_deduplicates_names(self):
        gateway = HuaweiLtsSlowQueryGateway()
        with patch("app.services.slow_query_service.settings.huawei_lts_log_stream_names", "long-query-pro, long-query-mall-pro,long-query-pro"):
            self.assertEqual(gateway._stream_names(), ["long-query-pro", "long-query-mall-pro"])

    def test_pages_forward_from_last_line_number(self):
        responses = [
            SimpleNamespace(logs=[SimpleNamespace(line_num="100"), SimpleNamespace(line_num="101")], is_query_complete=False),
            SimpleNamespace(logs=[SimpleNamespace(line_num="102")], is_query_complete=True),
        ]

        class FakeClient:
            def __init__(self):
                self.requests = []

            def list_logs(self, request):
                self.requests.append(request)
                return responses.pop(0)

        client = FakeClient()
        gateway = HuaweiLtsSlowQueryGateway()
        with patch.object(gateway, "validate_settings"), patch.object(gateway, "_sdk", return_value=(client, None)), patch.object(gateway, "_resolve_streams", return_value=[("pro", "group", "stream")]), patch("app.services.slow_query_service.settings.huawei_lts_page_size", 2):
            logs = gateway.list_logs(datetime(2026, 9, 10), datetime(2026, 9, 11))

        self.assertEqual(len(logs), 3)
        self.assertEqual(client.requests[0].body.search_type, "init")
        self.assertIsNone(client.requests[0].body.line_num)
        self.assertEqual(client.requests[1].body.search_type, "forwards")
        self.assertEqual(client.requests[1].body.line_num, "101")

    def test_pages_are_read_from_each_configured_log_stream(self):
        responses = [
            SimpleNamespace(logs=[SimpleNamespace(line_num="100")], is_query_complete=True),
            SimpleNamespace(logs=[SimpleNamespace(line_num="100")], is_query_complete=True),
        ]

        class FakeClient:
            def __init__(self):
                self.requests = []

            def list_logs(self, request):
                self.requests.append(request)
                return responses.pop(0)

        client = FakeClient()
        gateway = HuaweiLtsSlowQueryGateway()
        with patch.object(gateway, "validate_settings"), patch.object(
            gateway, "_sdk", return_value=(client, None)
        ), patch.object(
            gateway, "_resolve_streams", return_value=[("pro", "group", "pro-id"), ("mall", "group", "mall-id")]
        ), patch("app.services.slow_query_service.settings.huawei_lts_page_size", 2):
            logs = gateway.list_logs(datetime(2026, 9, 10), datetime(2026, 9, 11))

        self.assertEqual(len(logs), 2)
        self.assertEqual([request.log_stream_id for request in client.requests], ["pro-id", "mall-id"])


class SlowQuerySyncTransactionSpec(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        statements = [
            """CREATE TABLE application (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name VARCHAR(100) NOT NULL,
                description VARCHAR(500) NOT NULL DEFAULT '', project_name VARCHAR(100) NOT NULL DEFAULT '',
                project_owner VARCHAR(100) NOT NULL DEFAULT '', project_group VARCHAR(100) NOT NULL DEFAULT '',
                database_names VARCHAR(1000) NOT NULL DEFAULT '', repository_url VARCHAR(500) NOT NULL DEFAULT '',
                jenkins_url VARCHAR(500) NOT NULL DEFAULT '', is_deleted INTEGER NOT NULL DEFAULT 0,
                delete_user BIGINT, delete_time DATETIME, create_user BIGINT,
                create_time DATETIME DEFAULT CURRENT_TIMESTAMP, update_user BIGINT,
                update_time DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE slow_query_fingerprint (
                id INTEGER PRIMARY KEY AUTOINCREMENT, fingerprint VARCHAR(64) NOT NULL UNIQUE,
                instance_id VARCHAR(128) NOT NULL DEFAULT '', host VARCHAR(128) NOT NULL DEFAULT '',
                database_name VARCHAR(128) NOT NULL DEFAULT '', db_user VARCHAR(128) NOT NULL DEFAULT '',
                operation_type VARCHAR(20) NOT NULL DEFAULT '', normalized_sql TEXT NOT NULL,
                sample_raw_sql TEXT NOT NULL DEFAULT '', sample_occurred_at DATETIME,
                sample_stream_name VARCHAR(128) NOT NULL DEFAULT '', sample_truncated INTEGER NOT NULL DEFAULT 0,
                governance_status VARCHAR(20) NOT NULL DEFAULT 'pending', owner VARCHAR(100) NOT NULL DEFAULT '',
                project_group VARCHAR(100) NOT NULL DEFAULT '', remark VARCHAR(500) NOT NULL DEFAULT '', governance_updated_at DATETIME,
                first_seen_at DATETIME NOT NULL, last_seen_at DATETIME NOT NULL,
                create_user BIGINT, create_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                update_user BIGINT, update_time DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE slow_query_event (
                id INTEGER PRIMARY KEY AUTOINCREMENT, fingerprint_id BIGINT NOT NULL,
                source_key VARCHAR(64) NOT NULL UNIQUE, source_line_num VARCHAR(64) NOT NULL DEFAULT '',
                occurred_at DATETIME NOT NULL, query_time DOUBLE NOT NULL DEFAULT 0,
                lock_time DOUBLE NOT NULL DEFAULT 0, rows_examined BIGINT NOT NULL DEFAULT 0,
                rows_sent BIGINT NOT NULL DEFAULT 0, killed INTEGER NOT NULL DEFAULT 0,
                create_user BIGINT, create_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                update_user BIGINT, update_time DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE slow_query_sync_run (
                id INTEGER PRIMARY KEY AUTOINCREMENT, trigger_type VARCHAR(20) NOT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'running', window_start DATETIME NOT NULL,
                window_end DATETIME NOT NULL, started_at DATETIME NOT NULL, finished_at DATETIME,
                fetched_count INTEGER NOT NULL DEFAULT 0, inserted_count INTEGER NOT NULL DEFAULT 0,
                duplicate_count INTEGER NOT NULL DEFAULT 0, skipped_count INTEGER NOT NULL DEFAULT 0,
                deleted_count INTEGER NOT NULL DEFAULT 0, error_message VARCHAR(1000) NOT NULL DEFAULT '',
                created_by_name VARCHAR(50) NOT NULL DEFAULT '', create_user BIGINT,
                create_time DATETIME DEFAULT CURRENT_TIMESTAMP, update_user BIGINT,
                update_time DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE slow_query_export_run (
                id INTEGER PRIMARY KEY AUTOINCREMENT, status VARCHAR(20) NOT NULL DEFAULT 'queued',
                filters_json TEXT NOT NULL DEFAULT '{}', selection_json TEXT NOT NULL DEFAULT '[]',
                event_watermark_id BIGINT NOT NULL DEFAULT 0, total_count INTEGER NOT NULL DEFAULT 0,
                exported_count INTEGER NOT NULL DEFAULT 0, file_name VARCHAR(255) NOT NULL DEFAULT '',
                file_path VARCHAR(500) NOT NULL DEFAULT '', file_size BIGINT NOT NULL DEFAULT 0,
                error_message VARCHAR(1000) NOT NULL DEFAULT '', started_at DATETIME, finished_at DATETIME,
                expires_at DATETIME, created_by_name VARCHAR(50) NOT NULL DEFAULT '', create_user BIGINT,
                create_time DATETIME DEFAULT CURRENT_TIMESTAMP, update_user BIGINT,
                update_time DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE slow_query_governance_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT, fingerprint_id BIGINT NOT NULL,
                status VARCHAR(20) NOT NULL, owner VARCHAR(100) NOT NULL DEFAULT '',
                project_group VARCHAR(100) NOT NULL DEFAULT '', remark VARCHAR(500) NOT NULL DEFAULT '', changed_at DATETIME NOT NULL,
                changed_by_name VARCHAR(50) NOT NULL DEFAULT '', baseline_window_start DATETIME,
                baseline_window_end DATETIME, baseline_event_count INTEGER NOT NULL DEFAULT 0,
                baseline_total_query_time DOUBLE NOT NULL DEFAULT 0, observation_window_end DATETIME,
                after_event_count INTEGER NOT NULL DEFAULT 0, after_total_query_time DOUBLE NOT NULL DEFAULT 0,
                effect_status VARCHAR(20) NOT NULL DEFAULT '', evaluated_at DATETIME,
                create_user BIGINT, create_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                update_user BIGINT, update_time DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
        ]
        with self.engine.begin() as connection:
            for statement in statements:
                connection.exec_driver_sql(statement)
        self.Session = sessionmaker(bind=self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_one_day_report_excludes_day_before_and_today_at_midnight(self):
        now = datetime(2026, 10, 29, 12)
        with self.Session() as db:
            fingerprint = SlowQueryFingerprint(
                fingerprint="a" * 64, instance_id="rds-1", database_name="market",
                normalized_sql="SELECT * FROM device WHERE id = ?",
                first_seen_at=datetime(2026, 10, 27, 23, 59, 59), last_seen_at=now,
            )
            db.add(fingerprint)
            db.flush()
            for index, occurred_at in enumerate((
                datetime(2026, 10, 27, 23, 59, 59),
                datetime(2026, 10, 28),
                datetime(2026, 10, 28, 23, 59, 59),
                datetime(2026, 10, 29),
            )):
                db.add(SlowQueryEvent(
                    fingerprint_id=fingerprint.id, source_key=f"window-{index}",
                    occurred_at=occurred_at, query_time=1,
                ))
            db.commit()
            fingerprint_id = fingerprint.id
            watermark = db.query(func.max(SlowQueryEvent.id)).scalar()

        report = SlowQueryReportService()
        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            self.assertEqual(report.overview(1)["event_count"], 2)
            self.assertEqual(report.overview(1)["recurring_count"], 0)
            self.assertEqual(report.trend(1), [{
                "date": "2026-10-28", "event_count": 2,
                "total_query_time": 2.0, "killed_count": 0,
            }])
            self.assertEqual(report.list_fingerprints(1, 1, 10)["items"][0]["event_count"], 2)
            self.assertEqual(report.detail(fingerprint_id, 1)["event_count"], 2)
            with self.Session() as db:
                selection = SlowQueryExportService._selection(db, {
                    "days": 1, "rank_by": "total_time", "sort_order": "desc"
                }, watermark)
            self.assertEqual(selection[0]["event_count"], 2)
            self.assertEqual(report.overview(7)["event_count"], 4)

    def _create_run(self, now, window_start=None, window_end=None):
        window_start = window_start or datetime(2026, 8, 26, 10, 0)
        window_end = window_end or window_start + timedelta(minutes=30)
        with self.Session() as db:
            run = SlowQuerySyncRun(
                trigger_type="manual",
                status="running",
                window_start=window_start,
                window_end=window_end,
                started_at=now,
                created_by_name="tester",
            )
            db.add(run)
            db.commit()
            return run.id

    @staticmethod
    def _logs(count, unique_sql=False):
        logs = []
        for index in range(count):
            log = SlowQueryLogParsingSpec()._log()
            log["line_num"] = str(1787709890859000000 + index)
            if unique_sql:
                payload = json.loads(log["content"])
                payload["content"]["command_text"] = f"SELECT * FROM device_{index} WHERE id = 123"
                log["content"] = json.dumps(payload)
            logs.append(log)
        return logs

    def test_new_event_is_flushed_before_orphan_fingerprint_cleanup(self):
        now = datetime(2026, 9, 14, 11, 20)
        run_id = self._create_run(now)

        gateway = SimpleNamespace(iter_log_pages=lambda *_: [self._logs(1)])
        service = SlowQuerySyncService(gateway=gateway)
        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            service._execute(run_id)

        with self.Session() as db:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).one()
            self.assertEqual(run.status, "success")
            self.assertEqual(run.inserted_count, 1)
            self.assertEqual(db.query(SlowQueryFingerprint).count(), 1)
            self.assertEqual(db.query(SlowQueryEvent).count(), 1)

    def test_gh_ost_lock_is_counted_as_skipped_during_sync(self):
        now = datetime(2026, 9, 14, 11, 20)
        run_id = self._create_run(now)
        business_log = self._logs(1)[0]
        lock_log = self._logs(1)[0]
        lock_log["line_num"] = "1787709890859000001"
        payload = json.loads(lock_log["content"])
        payload["content"]["command_text"] = "lock /* gh-ost */ tables `market`.`device` write"
        lock_log["content"] = json.dumps(payload)
        service = SlowQuerySyncService(gateway=SimpleNamespace(iter_log_pages=lambda *_: [[business_log, lock_log]]))

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            service._execute(run_id)

        with self.Session() as db:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).one()
            self.assertEqual((run.fetched_count, run.inserted_count, run.skipped_count), (2, 1, 1))
            self.assertEqual(db.query(SlowQueryEvent).count(), 1)

    def test_historical_lock_samples_do_not_hide_events_or_governance(self):
        now = datetime(2026, 8, 26, 11, 0)
        examples = (
            ("LOCK TABLES `market`.`device` WRITE", "lock /* gh-ost */ tables `market`.`device` write"),
            ("LOCK TABLES `market`.`other` WRITE", "LOCK TABLES `market`.`other` WRITE"),
            ("SELECT * FROM `market`.`device` WHERE id = ?", "SELECT * FROM `market`.`device` WHERE id = 1"),
        )
        with self.Session() as db:
            for index, (normalized, raw) in enumerate(examples, 1):
                fingerprint = SlowQueryFingerprint(
                    fingerprint=f"{index:064x}", instance_id="rds-1", database_name="market",
                    normalized_sql=normalized, sample_raw_sql=raw,
                    governance_status="resolved" if index == 1 else "pending",
                    owner="dba" if index == 1 else "",
                    project_group="维护组" if index == 1 else "",
                    first_seen_at=now, last_seen_at=now,
                )
                db.add(fingerprint)
                db.flush()
                if index == 1:
                    db.add(SlowQueryGovernanceHistory(
                        fingerprint_id=fingerprint.id, status="resolved", owner="dba",
                        project_group="维护组", changed_at=now - timedelta(days=8),
                        observation_window_end=now - timedelta(days=1), effect_status="improved",
                    ))
                    # Legacy events have no source classification. A gh-ost
                    # sample must not hide a normal lock sharing this template.
                    db.add(SlowQueryEvent(
                        fingerprint_id=fingerprint.id, source_key="historical-ordinary-lock",
                        occurred_at=now, query_time=6,
                    ))
                db.add(SlowQueryEvent(
                    fingerprint_id=fingerprint.id, source_key=f"existing-{index}",
                    occurred_at=now, query_time=6,
                ))
            db.commit()
        report = SlowQueryReportService()
        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            listing = report.list_fingerprints(7, 1, 20)
            overview = report.overview(7)
            trend = report.trend(7)
            governance = report.governance_summary()
            weekly = report.weekly_project_group_distribution()
            filters = report.filters()
            with self.Session() as db:
                watermark = db.query(func.max(SlowQueryEvent.id)).scalar()
                selection = SlowQueryExportService._selection(
                    db, {"days": 7, "rank_by": "total_time", "sort_order": "desc"}, watermark
                )
            self.assertEqual(report.detail(1, 7)["event_count"], 2)
            report.update_governance(1, "processing", "dba", "Ordinary locks remain visible", 1, project_group="维护组")

        self.assertEqual(listing["total"], 3)
        self.assertEqual({item["normalized_sql"] for item in listing["items"]}, {item[0] for item in examples})
        self.assertEqual(overview["event_count"], 4)
        self.assertEqual(sum(item["event_count"] for item in trend), 4)
        self.assertEqual(governance["summary"]["pending"], 2)
        self.assertEqual(governance["summary"]["resolved"], 1)
        self.assertEqual(governance["effects_total"], 1)
        self.assertEqual(weekly["summary"]["pending"], 2)
        self.assertEqual(weekly["summary"]["resolved"], 1)
        self.assertIn("dba", filters["owners"])
        self.assertIn("维护组", filters["project_groups"])
        self.assertEqual({item["id"] for item in selection}, {1, 2, 3})
        with self.Session() as db:
            self.assertEqual(db.query(SlowQueryEvent).count(), 4)
            self.assertEqual(db.query(SlowQueryFingerprint).filter(SlowQueryFingerprint.id == 1).one().governance_status, "processing")

    def test_historical_visibility_does_not_depend_on_sample_format(self):
        now = datetime(2026, 8, 26, 11, 0)
        expected_visible_ids = set()
        with self.Session() as db:
            for index, (sql, excluded) in enumerate(GH_OST_LOCK_CASES, 1):
                log = SlowQueryLogParsingSpec()._log(database="market")
                payload = json.loads(log["content"])
                payload["content"]["command_text"] = sql
                log["content"] = json.dumps(payload)
                if sql:
                    self.assertEqual(parse_lts_log(log) is None, excluded)
                fingerprint = SlowQueryFingerprint(
                    fingerprint=f"{index:064x}", instance_id="rds-1", database_name="market",
                    normalized_sql=normalize_sql(sql) or "LOCK TABLES unknown WRITE",
                    sample_raw_sql=sql, first_seen_at=now, last_seen_at=now,
                )
                db.add(fingerprint)
                db.flush()
                expected_visible_ids.add(fingerprint.id)
                db.add(SlowQueryEvent(
                    fingerprint_id=fingerprint.id, source_key=f"format-variant-{index}",
                    occurred_at=now, query_time=6,
                ))
            db.commit()
        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            report = SlowQueryReportService()
            listing = report.list_fingerprints(7, 1, 100)
            self.assertEqual({item["id"] for item in listing["items"]}, expected_visible_ids)
            self.assertEqual(report.overview(7)["event_count"], len(expected_visible_ids))
            with self.Session() as db:
                selection = SlowQueryExportService._selection(
                    db, {"days": 7, "rank_by": "total_time", "sort_order": "desc"}, len(GH_OST_LOCK_CASES)
                )
                self.assertEqual({item["id"] for item in selection}, expected_visible_ids)
                self.assertEqual(db.query(SlowQueryEvent).count(), len(GH_OST_LOCK_CASES))

    def test_mixed_lock_fingerprint_stays_visible_when_sample_changes_or_expires(self):
        now = datetime(2026, 8, 26, 11, 0)
        ordinary = "LOCK TABLES `market`.`device` WRITE"
        ghost = "LOCK /* gh-ost */ TABLES `market`.`device` WRITE"
        self.assertEqual(normalize_sql(ordinary), normalize_sql(ghost))
        with self.Session() as db:
            fingerprint = SlowQueryFingerprint(
                fingerprint="a" * 64, database_name="market", normalized_sql=normalize_sql(ordinary), sample_raw_sql=ghost,
                sample_occurred_at=now, first_seen_at=now, last_seen_at=now,
            )
            db.add(fingerprint)
            db.flush()
            fingerprint_id = fingerprint.id
            db.add_all([
                SlowQueryEvent(fingerprint_id=fingerprint_id, source_key="legacy-ordinary", occurred_at=now, query_time=6),
                SlowQueryEvent(fingerprint_id=fingerprint_id, source_key="legacy-gh-ost", occurred_at=now, query_time=7),
            ])
            db.commit()
        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            report = SlowQueryReportService()
            for sample in (ghost, "LOCK/*gh-ost*/TABLES `market`.`device` WRITE", ordinary, ""):
                with self.subTest(sample=sample):
                    with self.Session() as db:
                        item = db.query(SlowQueryFingerprint).filter(SlowQueryFingerprint.id == fingerprint_id).one()
                        item.sample_raw_sql = sample
                        item.sample_occurred_at = now if sample else None
                        db.commit()
                    overview = report.overview(7)
                    self.assertEqual(overview["event_count"], 2)
                    self.assertEqual(overview["total_query_time"], 13)
                    self.assertEqual(report.detail(fingerprint_id, 7)["event_count"], 2)
                    self.assertEqual(report.list_fingerprints(7, 1, 20)["items"][0]["id"], fingerprint_id)

    def test_empty_lts_database_stays_stored_but_is_hidden_from_governance(self):
        now = datetime(2026, 9, 14, 11, 20)
        with self.Session() as db:
            for key, database, status, group, owner in (
                ("a", "", "pending", "", ""),
                ("b", "", "resolved", "隐藏组", "隐藏人"),
                ("c", "market", "pending", "处置组", "alice"),
            ):
                item = SlowQueryFingerprint(
                    fingerprint=key * 64, instance_id=f"rds-{key}", database_name=database,
                    normalized_sql="SELECT * FROM `market`.`device`", governance_status=status,
                    project_group=group, owner=owner, first_seen_at=now, last_seen_at=now,
                )
                db.add(item)
                db.flush()
                db.add(SlowQueryEvent(
                    fingerprint_id=item.id, source_key=key * 64,
                    occurred_at=now, query_time=6,
                ))
                if key == "b":
                    db.add(SlowQueryGovernanceHistory(
                        fingerprint_id=item.id, status="resolved", owner=owner,
                        project_group=group, changed_at=now - timedelta(days=1),
                        observation_window_end=now, effect_status="improved",
                    ))
            db.commit()
            blank_ids = [row.id for row in db.query(SlowQueryFingerprint).filter(
                SlowQueryFingerprint.database_name == ""
            ).all()]

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            report = SlowQueryReportService()
            self.assertEqual(report.overview(7)["event_count"], 1)
            self.assertEqual(sum(day["event_count"] for day in report.trend(7)), 1)
            self.assertEqual(report.list_fingerprints(7, 1, 10)["total"], 1)
            summary = report.governance_summary()
            self.assertEqual(summary["summary"]["unassigned_group_count"], 0)
            self.assertEqual(summary["effects_total"], 0)
            self.assertEqual(report.weekly_project_group_distribution()["summary"]["pending"], 1)
            filters = report.filters()
            self.assertNotIn("隐藏组", filters["project_groups"])
            self.assertNotIn("隐藏人", filters["owners"])
            self.assertNotIn("rds-a", filters["instances"])
            with self.assertRaises(ValueError):
                report.detail(blank_ids[0], 7)
            with self.assertRaises(ValueError):
                report.update_governance(blank_ids[0], "processing", "", "", 99)
            self.assertEqual(report.refresh_unassigned_project_groups(99, "admin"), 0)
            with self.Session() as db:
                selection = SlowQueryExportService._selection(db, {
                    "days": 7, "rank_by": "total_time", "sort_order": "desc",
                }, db.query(func.max(SlowQueryEvent.id)).scalar())
            self.assertEqual(len(selection), 1)
        with self.Session() as db:
            self.assertEqual(db.query(SlowQueryEvent).count(), 3)
            self.assertEqual(db.query(SlowQueryFingerprint).count(), 3)

    def test_ordinary_lock_sync_keeps_legacy_fingerprint_and_is_idempotent(self):
        now = datetime(2026, 8, 26, 11, 0)
        ordinary = "LOCK TABLES `market`.`device` WRITE"
        ghost = "LOCK /* gh-ost */ TABLES `market`.`device` WRITE"

        def lock_log(sql, start_time, line):
            log = SlowQueryLogParsingSpec()._log(database="market")
            log["line_num"] = line
            payload = json.loads(log["content"])
            payload["content"]["command_text"] = sql
            payload["content"]["start_time"] = start_time
            log["content"] = json.dumps(payload)
            return log

        old = parse_lts_log(lock_log(ordinary, "2026-08-26T02:05:00", "1"))
        with self.Session() as db:
            fingerprint = SlowQueryFingerprint(
                fingerprint=old["fingerprint"], instance_id=old["instance_id"], database_name=old["database_name"],
                normalized_sql=old["normalized_sql"], sample_raw_sql=ghost,
                sample_occurred_at=datetime(2026, 8, 26, 10, 10),
                first_seen_at=old["occurred_at"], last_seen_at=datetime(2026, 8, 26, 10, 10),
            )
            db.add(fingerprint)
            db.flush()
            fingerprint_id = fingerprint.id
            db.add_all([
                SlowQueryEvent(fingerprint_id=fingerprint_id, source_key=old["source_key"], occurred_at=old["occurred_at"], query_time=6),
                SlowQueryEvent(fingerprint_id=fingerprint_id, source_key="historical-gh-ost", occurred_at=datetime(2026, 8, 26, 10, 10), query_time=6),
            ])
            db.commit()
        new_log = lock_log(ordinary, "2026-08-26T02:15:00", "2")
        skipped_log = lock_log(ghost, "2026-08-26T02:20:00", "3")
        service = SlowQuerySyncService(gateway=SimpleNamespace(iter_log_pages=lambda *_: [[new_log, skipped_log, new_log]]))
        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            report = SlowQueryReportService()
            self.assertEqual(report.overview(7)["event_count"], 2)
            for expected_inserted, expected_duplicate in ((1, 1), (0, 2)):
                run_id = self._create_run(now)
                service._execute(run_id, raise_errors=True)
                with self.Session() as db:
                    run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).one()
                    self.assertEqual(run.status, "success")
                    self.assertEqual((run.inserted_count, run.duplicate_count, run.skipped_count), (expected_inserted, expected_duplicate, 1))
                    item = db.query(SlowQueryFingerprint).one()
                    self.assertEqual(item.id, fingerprint_id)
                    self.assertEqual(item.sample_raw_sql, ordinary)
                    self.assertEqual(db.query(SlowQueryEvent).count(), 3)
                self.assertEqual(report.overview(7)["event_count"], 3)

    def test_large_page_is_committed_in_bounded_batches(self):
        now = datetime(2026, 9, 14, 11, 20)
        run_id = self._create_run(now)
        service = SlowQuerySyncService(
            gateway=SimpleNamespace(iter_log_pages=lambda *_: [self._logs(5, unique_sql=True)])
        )

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ), patch("app.services.slow_query_service.settings.slow_query_db_batch_size", 2), patch.object(
            service, "_persist_batch", wraps=service._persist_batch
        ) as persist_batch:
            service._execute(run_id)

        self.assertEqual([len(call.args[1]) for call in persist_batch.call_args_list], [2, 2, 1])
        with self.Session() as db:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).one()
            self.assertEqual(run.status, "success")
            self.assertEqual(run.fetched_count, 5)
            self.assertEqual(run.inserted_count, 5)
            self.assertEqual(db.query(SlowQueryFingerprint).count(), 5)
            self.assertEqual(db.query(SlowQueryEvent).count(), 5)

    def test_duplicate_event_in_same_batch_is_inserted_once(self):
        now = datetime(2026, 9, 14, 11, 20)
        run_id = self._create_run(now)
        log = self._logs(1)[0]
        service = SlowQuerySyncService(gateway=SimpleNamespace(iter_log_pages=lambda *_: [[log, dict(log)]]))

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            service._execute(run_id)

        with self.Session() as db:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).one()
            self.assertEqual(run.status, "success")
            self.assertEqual(run.inserted_count, 1)
            self.assertEqual(run.duplicate_count, 1)
            self.assertEqual(db.query(SlowQueryEvent).count(), 1)

    def test_newer_sample_replaces_older_sample_but_duplicate_does_not(self):
        now = datetime(2026, 9, 14, 11, 20)
        service = SlowQuerySyncService(gateway=SimpleNamespace())
        first = parse_lts_log(self._logs(1)[0], "group/pro-id", "long-query-pro")
        first["sample_raw_sql"] = "SELECT * FROM device WHERE id = 123"
        first["occurred_at"] = datetime(2026, 9, 14, 10, 0)
        first["sample_occurred_at"] = first["occurred_at"]
        second = dict(first)
        second["source_key"] = "newer-sample-source-key"
        second["sample_raw_sql"] = "SELECT * FROM device WHERE id = 456"
        second["sample_occurred_at"] = datetime(2026, 9, 14, 10, 5)
        second["occurred_at"] = second["sample_occurred_at"]
        duplicate = dict(second)
        duplicate["sample_raw_sql"] = "SELECT * FROM device WHERE id = 999"

        with patch("app.services.slow_query_service.SessionLocal", self.Session):
            first_run_id = self._create_run(now)
            self.assertEqual(service._persist_batch(first_run_id, [first]), (1, 0))
            second_run_id = self._create_run(now)
            self.assertEqual(service._persist_batch(second_run_id, [second, duplicate]), (1, 1))

        with self.Session() as db:
            fingerprint = db.query(SlowQueryFingerprint).one()
            self.assertEqual(fingerprint.sample_raw_sql, "SELECT * FROM device WHERE id = 456")
            self.assertEqual(fingerprint.sample_occurred_at, datetime(2026, 9, 14, 10, 5))
            self.assertEqual(fingerprint.sample_stream_name, "long-query-pro")

    def test_duplicate_event_backfills_missing_location_sample(self):
        now = datetime(2026, 9, 14, 11, 20)
        service = SlowQuerySyncService(gateway=SimpleNamespace())
        event = parse_lts_log(self._logs(1)[0], "group/pro-id", "long-query-pro")

        with patch("app.services.slow_query_service.SessionLocal", self.Session):
            first_run_id = self._create_run(now)
            self.assertEqual(service._persist_batch(first_run_id, [event]), (1, 0))
            with self.Session() as db:
                fingerprint = db.query(SlowQueryFingerprint).one()
                fingerprint.sample_raw_sql = ""
                fingerprint.sample_occurred_at = None
                fingerprint.sample_stream_name = ""
                fingerprint.sample_truncated = 0
                db.commit()

            retry_run_id = self._create_run(now)
            self.assertEqual(service._persist_batch(retry_run_id, [event]), (0, 1))

        with self.Session() as db:
            fingerprint = db.query(SlowQueryFingerprint).one()
            self.assertEqual(fingerprint.sample_raw_sql, event["sample_raw_sql"])
            self.assertEqual(fingerprint.sample_occurred_at, event["sample_occurred_at"])
            self.assertEqual(fingerprint.sample_stream_name, "long-query-pro")

    def test_database_mapping_assigns_new_pending_fingerprint_project_group(self):
        now = datetime(2026, 9, 14, 11, 20)
        event = parse_lts_log(self._logs(1)[0], "group/pro-id", "long-query-pro")
        event["database_name"] = "Market"
        service = SlowQuerySyncService(gateway=SimpleNamespace())

        with self.Session() as db:
            db.add(Application(name="recovery-market", project_group="处置组", database_names="market"))
            db.commit()

        with patch("app.services.slow_query_service.SessionLocal", self.Session):
            run_id = self._create_run(now)
            self.assertEqual(service._persist_batch(run_id, [event]), (1, 0))

        with self.Session() as db:
            fingerprint = db.query(SlowQueryFingerprint).one()
            self.assertEqual(fingerprint.project_group, "处置组")
            self.assertEqual(fingerprint.owner, "")

    def test_database_mapping_backfills_untouched_pending_fingerprint(self):
        now = datetime(2026, 9, 14, 11, 20)
        event = parse_lts_log(self._logs(1)[0], "group/pro-id", "long-query-pro")
        event["database_name"] = "market"
        service = SlowQuerySyncService(gateway=SimpleNamespace())

        with patch("app.services.slow_query_service.SessionLocal", self.Session):
            first_run_id = self._create_run(now)
            self.assertEqual(service._persist_batch(first_run_id, [event]), (1, 0))
            with self.Session() as db:
                db.add(Application(name="recovery-market", project_group="处置组", database_names="market"))
                db.commit()

            retry_run_id = self._create_run(now)
            self.assertEqual(service._persist_batch(retry_run_id, [event]), (0, 1))

        with self.Session() as db:
            fingerprint = db.query(SlowQueryFingerprint).one()
            self.assertEqual(fingerprint.project_group, "处置组")
            self.assertEqual(fingerprint.governance_status, "pending")

    def test_database_mapping_does_not_overwrite_manually_governed_fingerprint(self):
        now = datetime(2026, 9, 14, 11, 20)
        event = parse_lts_log(self._logs(1)[0], "group/pro-id", "long-query-pro")
        event["database_name"] = "market"
        service = SlowQuerySyncService(gateway=SimpleNamespace())

        with patch("app.services.slow_query_service.SessionLocal", self.Session):
            first_run_id = self._create_run(now)
            self.assertEqual(service._persist_batch(first_run_id, [event]), (1, 0))
            with self.Session() as db:
                fingerprint = db.query(SlowQueryFingerprint).one()
                fingerprint.governance_status = "processing"
                fingerprint.project_group = "人工项目组"
                fingerprint.owner = "alice"
                fingerprint.governance_updated_at = now
                db.commit()
                db.add(Application(name="recovery-market", project_group="处置组", database_names="market"))
                db.commit()

            retry_run_id = self._create_run(now)
            self.assertEqual(service._persist_batch(retry_run_id, [event]), (0, 1))

        with self.Session() as db:
            fingerprint = db.query(SlowQueryFingerprint).one()
            self.assertEqual(fingerprint.project_group, "人工项目组")
            self.assertEqual(fingerprint.owner, "alice")
            self.assertEqual(fingerprint.governance_status, "processing")

    def test_project_group_refresh_updates_only_untouched_pending_fingerprints(self):
        now = datetime(2026, 9, 14, 11, 20)
        with self.Session() as db:
            db.add_all([
                Application(name="recovery-market", project_group="处置组", database_names="market"),
                SlowQueryFingerprint(
                    fingerprint="d" * 64, database_name="market", normalized_sql="SELECT * FROM a",
                    first_seen_at=now, last_seen_at=now,
                ),
                SlowQueryFingerprint(
                    fingerprint="e" * 64, database_name="market", normalized_sql="SELECT * FROM b",
                    project_group="人工项目组", first_seen_at=now, last_seen_at=now,
                ),
                SlowQueryFingerprint(
                    fingerprint="f" * 64, database_name="market", normalized_sql="SELECT * FROM c",
                    governance_status="processing", owner="alice", first_seen_at=now, last_seen_at=now,
                    governance_updated_at=now,
                ),
            ])
            db.commit()

        with patch("app.services.slow_query_service.SessionLocal", self.Session):
            updated = SlowQueryReportService().refresh_unassigned_project_groups(99, "admin", batch_size=1)

        self.assertEqual(updated, 1)
        with self.Session() as db:
            fingerprints = {item.fingerprint: item for item in db.query(SlowQueryFingerprint).all()}
            self.assertEqual(fingerprints["d" * 64].project_group, "处置组")
            self.assertEqual(fingerprints["d" * 64].update_user, 99)
            self.assertEqual(fingerprints["e" * 64].project_group, "人工项目组")
            self.assertEqual(fingerprints["f" * 64].project_group, "")

    def test_same_log_from_two_streams_is_not_cross_stream_deduplicated(self):
        now = datetime(2026, 9, 14, 11, 20)
        run_id = self._create_run(now)
        log = self._logs(1)[0]
        pro_event = parse_lts_log(log, "group/pro-id")
        mall_event = parse_lts_log(log, "group/mall-id")
        service = SlowQuerySyncService(gateway=SimpleNamespace())

        with patch("app.services.slow_query_service.SessionLocal", self.Session):
            inserted, duplicates = service._persist_batch(run_id, [pro_event, mall_event])

        self.assertEqual((inserted, duplicates), (2, 0))
        with self.Session() as db:
            self.assertEqual(db.query(SlowQueryEvent).count(), 2)

    def test_stream_scoped_pages_keep_identical_logs_from_each_stream(self):
        now = datetime(2026, 9, 14, 11, 20)
        run_id = self._create_run(now)
        log = self._logs(1)[0]
        gateway = SimpleNamespace(iter_log_pages=lambda *_: [
            LtsLogPage([log], "long-query-pro", "group/pro-id"),
            LtsLogPage([dict(log)], "long-query-mall-pro", "group/mall-id"),
        ])
        service = SlowQuerySyncService(gateway=gateway)

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            service._execute(run_id)

        with self.Session() as db:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).one()
            self.assertEqual(run.status, "success")
            self.assertEqual(run.inserted_count, 2)
            self.assertEqual(run.duplicate_count, 0)
            self.assertEqual(db.query(SlowQueryEvent).count(), 2)

    def test_retry_after_batch_failure_keeps_progress_and_deduplicates(self):
        now = datetime(2026, 9, 14, 11, 20)
        logs = self._logs(5)
        failed_run_id = self._create_run(now)
        service = SlowQuerySyncService(gateway=SimpleNamespace(iter_log_pages=lambda *_: [logs]))
        persist_batch = service._persist_batch
        calls = 0

        def fail_second_batch(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("simulated batch failure")
            return persist_batch(*args, **kwargs)

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ), patch("app.services.slow_query_service.settings.slow_query_db_batch_size", 2), patch.object(
            service, "_persist_batch", side_effect=fail_second_batch
        ):
            with self.assertLogs("app.services.slow_query_service", level="ERROR"):
                service._execute(failed_run_id)

        with self.Session() as db:
            failed_run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == failed_run_id).one()
            self.assertEqual(failed_run.status, "failed")
            self.assertEqual(failed_run.inserted_count, 2)
            self.assertEqual(db.query(SlowQueryEvent).count(), 2)

        retry_run_id = self._create_run(now)
        retry_service = SlowQuerySyncService(gateway=SimpleNamespace(iter_log_pages=lambda *_: [logs]))
        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ), patch("app.services.slow_query_service.settings.slow_query_db_batch_size", 2):
            retry_service._execute(retry_run_id)

        with self.Session() as db:
            retry_run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == retry_run_id).one()
            self.assertEqual(retry_run.status, "success")
            self.assertEqual(retry_run.inserted_count, 3)
            self.assertEqual(retry_run.duplicate_count, 2)
            self.assertEqual(db.query(SlowQueryEvent).count(), 5)

    def test_governance_summary_groups_owners_and_compares_resolved_sql(self):
        now = datetime(2026, 9, 14, 12, 0)
        resolved_at = datetime(2026, 9, 10, 12, 0)
        with self.Session() as db:
            resolved = SlowQueryFingerprint(
                fingerprint="a" * 64, database_name="orders", normalized_sql="SELECT * FROM orders WHERE id = ?",
                governance_status="resolved", owner="alice", project_group="交易组", first_seen_at=datetime(2026, 9, 9),
                last_seen_at=datetime(2026, 9, 11), governance_updated_at=resolved_at,
            )
            pending = SlowQueryFingerprint(
                fingerprint="b" * 64, database_name="orders", normalized_sql="SELECT * FROM items WHERE id = ?",
                governance_status="pending", owner="", first_seen_at=datetime(2026, 9, 13),
                last_seen_at=datetime(2026, 9, 13),
            )
            db.add_all([resolved, pending])
            db.flush()
            db.add_all([
                SlowQueryEvent(fingerprint_id=resolved.id, source_key="before", occurred_at=datetime(2026, 9, 9, 12), query_time=10),
                SlowQueryEvent(fingerprint_id=resolved.id, source_key="after", occurred_at=datetime(2026, 9, 11, 12), query_time=10),
                SlowQueryEvent(fingerprint_id=pending.id, source_key="pending", occurred_at=datetime(2026, 9, 13, 12), query_time=5),
            ])
            db.add(SlowQueryGovernanceHistory(
                fingerprint_id=resolved.id, status="resolved", owner="alice", project_group="交易组", changed_at=resolved_at,
                baseline_window_start=resolved_at - timedelta(days=7), baseline_window_end=resolved_at,
                baseline_event_count=1, baseline_total_query_time=10,
                observation_window_end=resolved_at + timedelta(days=7), effect_status="observing",
            ))
            db.commit()

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            result = SlowQueryReportService().governance_summary("quarter")
            group_result = SlowQueryReportService().governance_summary(
                "quarter", project_group="交易组"
            )

        self.assertEqual(result["summary"]["pending"], 1)
        self.assertEqual(result["summary"]["resolved"], 1)
        self.assertEqual(result["summary"]["unassigned_count"], 1)
        self.assertEqual(result["summary"]["observing_count"], 1)
        self.assertEqual(result["summary"]["recurring_count"], 0)
        self.assertEqual(result["summary"]["completed_count"], 0)
        self.assertEqual(
            {item["project_group"]: item["total"] for item in result["groups"]},
            {"未分配项目组": 1, "交易组": 1},
        )
        self.assertEqual(result["owners"][0]["owner"], "未分配")
        self.assertEqual(result["effects"][0]["before_event_count"], 1)
        self.assertEqual(result["effects"][0]["after_event_count"], 1)
        self.assertEqual(result["effects"][0]["effect_status"], "observing")
        self.assertEqual(group_result["summary"]["pending"], 0)
        self.assertEqual(group_result["summary"]["resolved"], 1)
        self.assertEqual(group_result["summary"]["completed_count"], 0)
        self.assertEqual(group_result["effects"][0]["project_group"], "交易组")

    def test_governance_effect_filter_applies_before_pagination_and_preserves_summary(self):
        now = datetime(2026, 9, 14, 12)
        with self.Session() as db:
            for index, effect_status in enumerate(("observing", "improved", "recurring", "improved"), 1):
                changed_at = now - timedelta(days=index)
                fingerprint = SlowQueryFingerprint(
                    fingerprint=f"{index:064x}", database_name="orders",
                    normalized_sql=f"SELECT * FROM table_{index}", governance_status="resolved",
                    project_group="交易组", owner="alice", first_seen_at=changed_at, last_seen_at=now,
                )
                db.add(fingerprint)
                db.flush()
                db.add(SlowQueryEvent(
                    fingerprint_id=fingerprint.id, source_key=f"filter-{index}",
                    occurred_at=now - timedelta(hours=1), query_time=3,
                ))
                db.add(SlowQueryGovernanceHistory(
                    fingerprint_id=fingerprint.id, status="resolved", changed_at=changed_at,
                    project_group="交易组", owner="alice", baseline_event_count=1,
                    baseline_total_query_time=10, observation_window_end=changed_at + timedelta(days=7),
                    effect_status=effect_status,
                ))
            db.commit()

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            service = SlowQueryReportService()
            all_rows = service.governance_summary()
            for status, expected_total in (("observing", 1), ("improved", 2), ("recurring", 1)):
                with self.subTest(effect_status=status):
                    filtered = service.governance_summary(effect_status=status)
                    self.assertEqual(filtered["effects_total"], expected_total)
                    self.assertEqual({row["effect_status"] for row in filtered["effects"]}, {status})
                    self.assertEqual(filtered["summary"], all_rows["summary"])
                    self.assertEqual(filtered["groups"], all_rows["groups"])
                    self.assertEqual(filtered["owners"], all_rows["owners"])
            page = service.governance_summary(
                database_name="orders", project_group="交易组", owner="alice", keyword="table_",
                effect_status="improved", effects_page=2, effects_page_size=1,
            )
            empty = service.governance_summary(effect_status="improved", owner="bob")
            cleared = service.governance_summary(effect_status="")

        self.assertEqual(page["effects_total"], 2)
        self.assertEqual([row["normalized_sql"] for row in page["effects"]], ["SELECT * FROM table_4"])
        self.assertEqual(empty["effects_total"], 0)
        self.assertEqual(empty["effects"], [])
        self.assertEqual(cleared["effects_total"], 4)

    def test_completed_governance_effect_survives_raw_event_cleanup(self):
        resolved_at = datetime(2026, 8, 1, 12)
        now = datetime(2026, 9, 14, 12)
        with self.Session() as db:
            fingerprint = SlowQueryFingerprint(
                fingerprint="c" * 64, database_name="orders", normalized_sql="SELECT COUNT(?) FROM orders",
                governance_status="resolved", owner="alice", governance_updated_at=resolved_at,
                sample_raw_sql="SELECT COUNT(1) FROM orders WHERE id = 123",
                sample_occurred_at=resolved_at + timedelta(days=1), sample_stream_name="long-query-pro",
                sample_truncated=1,
                first_seen_at=resolved_at - timedelta(days=1), last_seen_at=resolved_at + timedelta(days=1),
            )
            db.add(fingerprint)
            db.flush()
            db.add(SlowQueryEvent(
                fingerprint_id=fingerprint.id, source_key="old", occurred_at=resolved_at + timedelta(days=1), query_time=8
            ))
            db.add(SlowQueryGovernanceHistory(
                fingerprint_id=fingerprint.id, status="resolved", owner="alice", changed_at=resolved_at,
                baseline_window_start=resolved_at - timedelta(days=7), baseline_window_end=resolved_at,
                baseline_event_count=3, baseline_total_query_time=30,
                observation_window_end=resolved_at + timedelta(days=7), after_event_count=1,
                after_total_query_time=8, effect_status="improved", evaluated_at=resolved_at + timedelta(days=8),
            ))
            db.commit()

        with self.Session() as db, patch("app.services.slow_query_service.settings.slow_query_retention_days", 30):
            deleted = SlowQuerySyncService()._cleanup(db, now)
            db.commit()
            self.assertEqual(deleted, 1)
            self.assertEqual(db.query(SlowQueryEvent).count(), 0)
            fingerprint = db.query(SlowQueryFingerprint).one()
            self.assertEqual(fingerprint.sample_raw_sql, "")
            self.assertIsNone(fingerprint.sample_occurred_at)
            self.assertEqual(fingerprint.sample_stream_name, "")
            self.assertEqual(fingerprint.sample_truncated, 0)
            self.assertEqual(db.query(SlowQueryGovernanceHistory).count(), 1)

    def test_effect_is_finalized_only_after_sync_covers_observation_window(self):
        changed_at = datetime(2026, 9, 1, 12)
        observation_end = changed_at + timedelta(days=7)
        with self.Session() as db:
            fingerprint = SlowQueryFingerprint(
                fingerprint="d" * 64, database_name="orders", normalized_sql="SELECT * FROM orders",
                governance_status="resolved", owner="alice", governance_updated_at=changed_at,
                first_seen_at=changed_at - timedelta(days=1), last_seen_at=changed_at + timedelta(days=1),
            )
            db.add(fingerprint)
            db.flush()
            db.add(SlowQueryEvent(
                fingerprint_id=fingerprint.id, source_key="observed", occurred_at=changed_at + timedelta(days=1), query_time=2
            ))
            history = SlowQueryGovernanceHistory(
                fingerprint_id=fingerprint.id, status="resolved", owner="alice", changed_at=changed_at,
                baseline_window_start=changed_at - timedelta(days=7), baseline_window_end=changed_at,
                baseline_event_count=7, baseline_total_query_time=70,
                observation_window_end=observation_end, effect_status="observing",
            )
            db.add(history)
            db.commit()
            history_id = history.id

        with self.Session() as db:
            self.assertEqual(SlowQuerySyncService()._finalize_governance_effects(
                db, observation_end - timedelta(seconds=1), observation_end
            ), 0)
            self.assertEqual(SlowQuerySyncService()._finalize_governance_effects(
                db, observation_end, observation_end,
                (observation_end - timedelta(minutes=30), observation_end),
            ), 0)
            self.assertEqual(SlowQuerySyncService()._finalize_governance_effects(
                db, observation_end, observation_end, (changed_at, observation_end)
            ), 1)
            db.commit()
            history = db.query(SlowQueryGovernanceHistory).filter(
                SlowQueryGovernanceHistory.id == history_id
            ).one()
            self.assertEqual(history.after_event_count, 1)
            self.assertEqual(history.after_total_query_time, 2)
            self.assertEqual(history.effect_status, "improved")

    def test_resolving_sql_appends_governance_history_with_frozen_baseline(self):
        now = datetime(2026, 9, 14, 12)
        with self.Session() as db:
            fingerprint = SlowQueryFingerprint(
                fingerprint="e" * 64, database_name="orders", normalized_sql="SELECT * FROM payments",
                first_seen_at=now - timedelta(days=2), last_seen_at=now - timedelta(hours=1),
            )
            db.add(fingerprint)
            db.flush()
            db.add(SlowQueryEvent(
                fingerprint_id=fingerprint.id, source_key="baseline", occurred_at=now - timedelta(hours=1), query_time=12
            ))
            db.commit()
            fingerprint_id = fingerprint.id

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            SlowQueryReportService().update_governance(
                fingerprint_id, "resolved", "alice", "index added", 7, "admin", project_group="支付组"
            )

        with self.Session() as db:
            fingerprint = db.query(SlowQueryFingerprint).filter(SlowQueryFingerprint.id == fingerprint_id).one()
            history = db.query(SlowQueryGovernanceHistory).filter(
                SlowQueryGovernanceHistory.fingerprint_id == fingerprint_id
            ).one()
            self.assertEqual(fingerprint.governance_updated_at, now)
            self.assertEqual(fingerprint.project_group, "支付组")
            self.assertEqual(history.changed_by_name, "admin")
            self.assertEqual(history.project_group, "支付组")
            self.assertEqual(history.baseline_event_count, 1)
            self.assertEqual(history.baseline_total_query_time, 12)
            self.assertEqual(history.effect_status, "observing")

    def test_editing_resolved_metadata_does_not_create_another_effect_cycle(self):
        now = datetime(2026, 9, 14, 12)
        with self.Session() as db:
            fingerprint = SlowQueryFingerprint(
                fingerprint="f" * 64, database_name="orders", normalized_sql="SELECT * FROM payments",
                first_seen_at=now - timedelta(days=2), last_seen_at=now - timedelta(hours=1),
            )
            db.add(fingerprint)
            db.commit()
            fingerprint_id = fingerprint.id

        service = SlowQueryReportService()
        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            service.update_governance(
                fingerprint_id, "resolved", "alice", "index added", 7, "alice", project_group="支付组"
            )
            service.update_governance(
                fingerprint_id, "resolved", "alice", "ticket linked", 7, "alice", project_group="支付组"
            )
            result = service.governance_summary("quarter", owner="alice", project_group="支付组")

        with self.Session() as db:
            histories = db.query(SlowQueryGovernanceHistory).filter(
                SlowQueryGovernanceHistory.fingerprint_id == fingerprint_id
            ).order_by(SlowQueryGovernanceHistory.id).all()
            self.assertEqual(len(histories), 2)
            self.assertEqual(histories[0].effect_status, "observing")
            self.assertEqual(histories[1].effect_status, "")
        self.assertEqual(result["summary"]["completed_count"], 0)
        self.assertEqual(len(result["effects"]), 1)

    def test_reopening_sql_invalidates_unfinished_observation_cycle(self):
        resolved_at = datetime(2026, 9, 10, 12)
        reopened_at = datetime(2026, 9, 11, 12)
        with self.Session() as db:
            fingerprint = SlowQueryFingerprint(
                fingerprint="7" * 64, database_name="orders", normalized_sql="SELECT * FROM orders",
                governance_status="resolved", owner="alice", project_group="交易组",
                first_seen_at=resolved_at - timedelta(days=1), last_seen_at=resolved_at,
                governance_updated_at=resolved_at,
            )
            db.add(fingerprint)
            db.flush()
            db.add(SlowQueryGovernanceHistory(
                fingerprint_id=fingerprint.id, status="resolved", owner="alice", project_group="交易组",
                changed_at=resolved_at, baseline_window_start=resolved_at - timedelta(days=7),
                baseline_window_end=resolved_at, observation_window_end=resolved_at + timedelta(days=7),
                effect_status="observing",
            ))
            db.commit()
            fingerprint_id = fingerprint.id

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=reopened_at
        ):
            service = SlowQueryReportService()
            service.update_governance(
                fingerprint_id, "processing", "alice", "发现仍有慢查询", 7, "alice", project_group="交易组"
            )
            summary = service.governance_summary("quarter", project_group="交易组")

        with self.Session() as db:
            histories = db.query(SlowQueryGovernanceHistory).filter(
                SlowQueryGovernanceHistory.fingerprint_id == fingerprint_id
            ).order_by(SlowQueryGovernanceHistory.id).all()
            self.assertEqual(histories[0].effect_status, "reopened")
            self.assertEqual(histories[0].evaluated_at, reopened_at)
            self.assertEqual(histories[1].status, "processing")
        self.assertEqual(summary["summary"]["completed_count"], 0)
        self.assertEqual(summary["summary"]["observing_count"], 0)
        self.assertEqual(summary["effects_total"], 0)

    def test_detail_returns_only_five_latest_events(self):
        now = datetime(2026, 9, 14, 12)
        with self.Session() as db:
            fingerprint = SlowQueryFingerprint(
                fingerprint="9" * 64, database_name="orders", normalized_sql="SELECT * FROM orders",
                sample_raw_sql="SELECT * FROM orders WHERE id = 123", sample_occurred_at=now,
                sample_stream_name="long-query-pro",
                first_seen_at=now - timedelta(hours=6), last_seen_at=now,
            )
            db.add(fingerprint)
            db.flush()
            db.add_all([
                SlowQueryEvent(
                    fingerprint_id=fingerprint.id, source_key=f"recent-{index}",
                    occurred_at=now - timedelta(minutes=index), query_time=index + 1,
                ) for index in range(6)
            ])
            db.commit()
            fingerprint_id = fingerprint.id

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            detail = SlowQueryReportService().detail(fingerprint_id, 7)

        self.assertEqual(len(detail["events"]), 5)
        self.assertEqual(detail["events"][0]["query_time"], 1)
        self.assertEqual(detail["sample_raw_sql"], "SELECT * FROM orders WHERE id = 123")
        self.assertEqual(detail["sample_stream_name"], "long-query-pro")

    def test_list_can_filter_and_rank_by_active_days(self):
        now = datetime(2026, 9, 14, 12)
        with self.Session() as db:
            recurring = SlowQueryFingerprint(
                fingerprint="1" * 64, instance_id="recycle-rds", database_name="orders",
                normalized_sql="SELECT * FROM orders", project_group="回收组", governance_status="pending",
                sample_raw_sql="SELECT * FROM orders WHERE id = 123", sample_stream_name="long-query-pro",
                sample_occurred_at=now,
                first_seen_at=now - timedelta(days=4), last_seen_at=now,
            )
            occasional = SlowQueryFingerprint(
                fingerprint="2" * 64, instance_id="dispose-rds", database_name="orders",
                normalized_sql="SELECT * FROM payments", project_group="处置组", governance_status="resolved",
                first_seen_at=now, last_seen_at=now,
            )
            db.add_all([recurring, occasional])
            db.flush()
            db.add_all([
                SlowQueryEvent(
                    fingerprint_id=recurring.id, source_key=f"recurring-{day}",
                    occurred_at=now - timedelta(days=day), query_time=3,
                ) for day in (0, 1, 2)
            ] + [SlowQueryEvent(
                fingerprint_id=occasional.id, source_key="occasional-0", occurred_at=now, query_time=30,
            )])
            db.commit()

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            result = SlowQueryReportService().list_fingerprints(
                days=7, page=1, page_size=10, active_days_min=2, rank_by="active_days"
            )
            ascending = SlowQueryReportService().list_fingerprints(
                days=7, page=1, page_size=10, rank_by="total_time", sort_order="asc"
            )
            group_result = SlowQueryReportService().list_fingerprints(
                days=7, page=1, page_size=10, project_group="回收组"
            )
            group_overview = SlowQueryReportService().overview(7, project_group="回收组")
            group_trend = SlowQueryReportService().trend(7, project_group="回收组")
            filtered_overview = SlowQueryReportService().overview(
                7, instance_id="recycle-rds", database_name="orders", project_group="回收组",
                status="pending", keyword="orders", active_days_min=2
            )
            filtered_trend = SlowQueryReportService().trend(
                7, instance_id="recycle-rds", database_name="orders", project_group="回收组",
                status="pending", keyword="orders", active_days_min=2
            )

        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["normalized_sql"], "SELECT * FROM orders")
        self.assertEqual(result["items"][0]["active_days"], 3)
        self.assertEqual([item["normalized_sql"] for item in ascending["items"]], [
            "SELECT * FROM orders", "SELECT * FROM payments"
        ])
        self.assertEqual(group_result["total"], 1)
        self.assertEqual(group_result["items"][0]["project_group"], "回收组")
        self.assertEqual(group_overview["event_count"], 3)
        self.assertEqual(group_overview["fingerprint_count"], 1)
        self.assertEqual(group_overview["total_query_time"], 9.0)
        self.assertEqual(sum(item["event_count"] for item in group_trend), 3)
        self.assertEqual(filtered_overview["event_count"], 3)
        self.assertEqual(filtered_overview["fingerprint_count"], 1)
        self.assertEqual(sum(item["event_count"] for item in filtered_trend), 3)

    def test_export_selection_uses_event_watermark_and_stable_tie_breaker(self):
        now = datetime(2026, 9, 15, 10)
        with self.Session() as db:
            first = SlowQueryFingerprint(
                fingerprint="a" * 64, instance_id="rds-1", database_name="orders",
                normalized_sql="SELECT * FROM orders", first_seen_at=now, last_seen_at=now,
            )
            second = SlowQueryFingerprint(
                fingerprint="b" * 64, instance_id="rds-1", database_name="orders",
                normalized_sql="SELECT * FROM payments", first_seen_at=now, last_seen_at=now,
            )
            db.add_all([first, second])
            db.flush()
            db.add_all([
                SlowQueryEvent(fingerprint_id=first.id, source_key="export-before-a", occurred_at=now, query_time=5),
                SlowQueryEvent(fingerprint_id=second.id, source_key="export-before-b", occurred_at=now, query_time=5),
            ])
            db.commit()
            first_id, second_id = first.id, second.id
            watermark = db.query(func.max(SlowQueryEvent.id)).scalar()
            db.add(SlowQueryEvent(
                fingerprint_id=second.id, source_key="export-after-watermark", occurred_at=now, query_time=60
            ))
            db.commit()
            filters = {
                "days": 7, "instance_id": "", "database_name": "", "project_group": "",
                "status": "", "keyword": "", "active_days_min": 0,
                "rank_by": "total_time", "sort_order": "desc",
            }
            with patch("app.services.slow_query_service.beijing_now", return_value=now):
                selection = SlowQueryExportService._selection(db, filters, watermark)

        self.assertEqual([row["id"] for row in selection], sorted([first_id, second_id]))
        self.assertEqual([row["total_query_time"] for row in selection], [5.0, 5.0])

    def test_export_csv_values_are_formula_safe(self):
        self.assertEqual(SlowQueryExportService._safe_csv_value("=SUM(A1:A2)"), "'=SUM(A1:A2)")
        self.assertEqual(SlowQueryExportService._safe_csv_value(" normal"), " normal")

    def test_export_task_writes_csv_in_background_service(self):
        now = datetime(2026, 9, 15, 10)
        with self.Session() as db:
            fingerprint = SlowQueryFingerprint(
                fingerprint="c" * 64, instance_id="rds-1", database_name="orders",
                normalized_sql="SELECT * FROM orders WHERE id = ?",
                sample_raw_sql="SELECT * FROM orders WHERE id = 123",
                sample_occurred_at=now, sample_stream_name="long-query-pro",
                first_seen_at=now, last_seen_at=now,
            )
            db.add(fingerprint)
            db.flush()
            db.add(SlowQueryEvent(
                fingerprint_id=fingerprint.id, source_key="export-file-event", occurred_at=now, query_time=5
            ))
            db.flush()
            watermark = db.query(func.max(SlowQueryEvent.id)).scalar()
            run = SlowQueryExportRun(
                status="queued",
                filters_json=json.dumps({
                    "days": 7, "instance_id": "", "database_name": "", "project_group": "",
                    "status": "", "keyword": "", "active_days_min": 0,
                    "rank_by": "total_time", "sort_order": "desc",
                }),
                event_watermark_id=watermark,
                created_by_name="alice",
            )
            db.add(run)
            db.commit()
            run_id = run.id

        with TemporaryDirectory() as directory, patch(
            "app.services.slow_query_service.SessionLocal", self.Session
        ), patch("app.services.slow_query_service.settings.slow_query_export_dir", directory), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            SlowQueryExportService()._execute(run_id)
            with self.Session() as db:
                completed = db.query(SlowQueryExportRun).filter(SlowQueryExportRun.id == run_id).one()
                file_content = Path(completed.file_path).read_text(encoding="utf-8-sig")

        with self.Session() as db:
            run = db.query(SlowQueryExportRun).filter(SlowQueryExportRun.id == run_id).one()
            self.assertEqual(run.status, "success")
            self.assertEqual(run.total_count, 1)
            self.assertEqual(run.exported_count, 1)
            self.assertIn("SELECT * FROM orders WHERE id = 123", file_content)
            self.assertNotIn("指纹", file_content.splitlines()[0])

    def test_export_recovery_expires_missing_temporary_file(self):
        now = datetime(2026, 9, 15, 10)
        with self.Session() as db:
            run = SlowQueryExportRun(
                status="success",
                file_path="/tmp/ops-slow-query-exports/missing.csv",
                expires_at=now + timedelta(hours=24),
            )
            db.add(run)
            db.commit()
            run_id = run.id

        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.settings.slow_query_export_dir", "/tmp/ops-slow-query-exports"
        ), patch("app.services.slow_query_service.beijing_now", return_value=now):
            self.assertEqual(SlowQueryExportService.recover_interrupted_runs(), 0)

        with self.Session() as db:
            run = db.query(SlowQueryExportRun).filter(SlowQueryExportRun.id == run_id).one()
            self.assertEqual(run.status, "expired")
            self.assertEqual(run.error_message, "临时导出文件已清理，请重新创建导出任务")

    def test_only_failed_sync_run_can_be_retried_with_its_original_window(self):
        now = datetime(2026, 9, 14, 11, 20)
        run_id = self._create_run(now)
        with self.Session() as db:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).one()
            run.status = "failed"
            db.commit()

        service = SlowQuerySyncService(gateway=SimpleNamespace(validate_settings=lambda: None))
        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch.object(
            service, "_start_window", return_value=2
        ) as start_window, patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ):
            self.assertEqual(service.retry_failed_run(run_id, 7, "admin"), 2)

        start_window.assert_called_once_with(
            "retry", datetime(2026, 8, 26, 10), datetime(2026, 8, 26, 10, 30), 7, "admin"
        )
        with self.Session() as db:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).one()
            run.status = "success"
            db.commit()
        with patch("app.services.slow_query_service.SessionLocal", self.Session):
            with self.assertRaisesRegex(ValueError, "仅失败"):
                service.retry_failed_run(run_id, 7, "admin")

    def test_retry_rejects_a_window_outside_event_retention(self):
        run_id = self._create_run(
            datetime(2026, 8, 1, 10),
            window_start=datetime(2026, 8, 1, 10),
            window_end=datetime(2026, 8, 1, 10, 30),
        )
        with self.Session() as db:
            run = db.query(SlowQuerySyncRun).filter(SlowQuerySyncRun.id == run_id).one()
            run.status = "failed"
            db.commit()

        service = SlowQuerySyncService(gateway=SimpleNamespace(validate_settings=lambda: None))
        with patch("app.services.slow_query_service.SessionLocal", self.Session), patch(
            "app.services.slow_query_service.beijing_now", return_value=datetime(2026, 9, 15, 10)
        ):
            with self.assertRaisesRegex(ValueError, "超过最近 30 天"):
                service.retry_failed_run(run_id, 7, "admin")


class SlowQueryLockSpec(unittest.TestCase):
    def test_custom_sync_window_is_bounded_and_uses_beijing_time(self):
        now = datetime(2026, 9, 15, 10)
        service = SlowQuerySyncService(gateway=SimpleNamespace(validate_settings=lambda: None))
        with patch("app.services.slow_query_service.beijing_now", return_value=now), patch.object(
            service, "_start_window", return_value=1
        ) as start_window:
            self.assertEqual(service.start_custom_manual(
                now - timedelta(hours=6), now, 7, "admin"
            ), 1)
            with self.assertRaisesRegex(ValueError, "24 小时"):
                service.start_custom_manual(now - timedelta(hours=25), now, 7, "admin")
            with self.assertRaisesRegex(ValueError, "最近 7 天"):
                service.start_custom_manual(
                    now - timedelta(days=7, minutes=1), now - timedelta(days=7, minutes=1) + timedelta(hours=1), 7, "admin"
                )
            with self.assertRaisesRegex(ValueError, "不能晚于当前时间"):
                service.start_custom_manual(now - timedelta(hours=1), now + timedelta(seconds=1), 7, "admin")

        start_window.assert_called_once_with("manual", now - timedelta(hours=6), now, 7, "admin")

    def test_previous_day_manual_sync_uses_full_beijing_day(self):
        now = datetime(2026, 9, 15, 10)
        service = SlowQuerySyncService(gateway=SimpleNamespace(validate_settings=lambda: None))
        with patch("app.services.slow_query_service.beijing_now", return_value=now), patch.object(
            service, "_start_window", return_value=1
        ) as start_window:
            service.start_previous_day_manual(7, "admin")

        start_window.assert_called_once_with(
            "manual", datetime(2026, 9, 14), datetime(2026, 9, 15), 7, "admin"
        )

    def test_manual_sync_is_rejected_before_creating_run_when_lock_is_held(self):
        lock = MagicMock()
        lock.acquire.return_value = False
        gateway = SimpleNamespace(validate_settings=lambda: None)
        service = SlowQuerySyncService(gateway=gateway)

        with patch("app.services.slow_query_service._sync_lock", lock), patch.object(
            service, "_create_run"
        ) as create_run:
            with self.assertRaisesRegex(RuntimeError, "正在执行"):
                service.start_manual(1, "admin")

        create_run.assert_not_called()

    def test_manual_sync_window_comes_from_server_setting(self):
        lock = MagicMock()
        lock.acquire.return_value = True
        gateway = SimpleNamespace(validate_settings=lambda: None)
        service = SlowQuerySyncService(gateway=gateway)
        now = datetime(2026, 9, 15, 10)

        with patch("app.services.slow_query_service._sync_lock", lock), patch(
            "app.services.slow_query_service.beijing_now", return_value=now
        ), patch("app.services.slow_query_service.settings.slow_query_manual_sync_minutes", 180), patch.object(
            service, "_create_run", return_value=1
        ) as create_run, patch("app.services.slow_query_service.threading.Thread") as thread:
            service.start_manual(1, "admin")

        create_run.assert_called_once_with("manual", now - timedelta(minutes=180), now, 1, "admin")
        thread.return_value.start.assert_called_once()

    def test_scheduled_caller_does_not_release_lock_after_execute_takes_ownership(self):
        lock = MagicMock()
        lock.acquire.return_value = True
        gateway = SimpleNamespace(validate_settings=lambda: None)
        service = SlowQuerySyncService(gateway=gateway)

        with patch("app.services.slow_query_service._sync_lock", lock), patch.object(
            service, "_create_run", return_value=1
        ), patch.object(service, "_execute", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                service.sync_previous_day()

        lock.release.assert_not_called()


if __name__ == "__main__":
    unittest.main()
