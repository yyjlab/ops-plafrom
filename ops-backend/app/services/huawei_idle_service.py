"""Current 30-day ECS utilization collection and idle-host evaluation."""

import logging
import threading
from datetime import datetime, timedelta
from typing import Any

from app.core.config import settings
from app.core.timezone import beijing_now
from app.db.session import SessionLocal
from app.models.resource import CloudServer, CloudServerMetric, IdleServerDiscovery
from app.services.huawei_ecs_service import HuaweiEcsService

logger = logging.getLogger(__name__)
_sync_lock = threading.Lock()
_METRICS_PER_REQUEST = 500
_AGENT_ECS_NAMESPACE = "AGT.ECS"
_CPU_METRIC_NAME = "cpu_usage"
_MEMORY_METRIC_NAME = "mem_usedPercent"


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 2) if values else 0.0


class HuaweiIdleService:
    """Collect daily CES averages and keep one current result per server."""

    def validate_settings(self) -> None:
        HuaweiEcsService().validate_settings()
        if not 0 <= settings.huawei_idle_threshold_percent <= 100:
            raise ValueError("HUAWEI_IDLE_THRESHOLD_PERCENT 必须在 0 到 100 之间")
        if settings.huawei_idle_sync_interval_days < 1:
            raise ValueError("HUAWEI_IDLE_SYNC_INTERVAL_DAYS 必须大于等于 1")

    @staticmethod
    def should_run() -> bool:
        db = SessionLocal()
        try:
            latest = db.query(CloudServerMetric.sample_time).order_by(CloudServerMetric.sample_time.desc()).first()
            if not latest or not latest[0]:
                return True
            unsynced_server_exists = (
                db.query(CloudServer.id)
                .outerjoin(CloudServerMetric, CloudServerMetric.server_id == CloudServer.id)
                .filter(CloudServer.is_active == 1, CloudServer.status == "ACTIVE", CloudServerMetric.id.is_(None))
                .first()
            )
            return bool(unsynced_server_exists) or latest[0] <= beijing_now() - timedelta(days=settings.huawei_idle_sync_interval_days)
        finally:
            db.close()

    @staticmethod
    def _metric_instance_id(metric: Any) -> str:
        for dimension in metric.dimensions or []:
            if dimension.name == "instance_id":
                return str(dimension.value)
        return ""

    def _query_project_metrics(self, project_id: str, servers: list[CloudServer], window_start: datetime, window_end: datetime) -> dict[str, dict[str, list[float]]]:
        try:
            from huaweicloudsdkces.v1 import (
                BatchListMetricDataRequest,
                BatchListMetricDataRequestBody,
                CesClient,
                Filter,
                MetricInfo,
                MetricsDimension,
            )
            from huaweicloudsdkces.v1.region.ces_region import CesRegion
            from huaweicloudsdkcore.auth.credentials import BasicCredentials
            from huaweicloudsdkcore.exceptions import exceptions
        except ImportError as exc:
            raise RuntimeError("缺少华为云 CES SDK，请执行 pip install -r requirements.txt") from exc

        credentials = BasicCredentials(settings.huawei_ecs_ak, settings.huawei_ecs_sk, project_id)
        client = CesClient.new_builder().with_credentials(credentials).with_region(CesRegion.value_of(settings.huawei_ecs_region)).build()
        results = {server.instance_id: {"cpu": [], "memory": []} for server in servers}
        metric_definitions: list[Any] = []
        for server in servers:
            dimension = [MetricsDimension(name="instance_id", value=server.instance_id)]
            # Use operating-system metrics reported by the Cloud Eye Agent.
            # CPU and memory then share the same collection scope and period.
            metric_definitions.extend([
                MetricInfo(namespace=_AGENT_ECS_NAMESPACE, metric_name=_CPU_METRIC_NAME, dimensions=dimension),
                MetricInfo(namespace=_AGENT_ECS_NAMESPACE, metric_name=_MEMORY_METRIC_NAME, dimensions=dimension),
            ])

        for start in range(0, len(metric_definitions), _METRICS_PER_REQUEST):
            batch = metric_definitions[start:start + _METRICS_PER_REQUEST]
            logger.info(
                "Huawei CES request: project_id=%s namespace=%s metric_count=%s metrics=%s,%s",
                project_id,
                _AGENT_ECS_NAMESPACE,
                len(batch),
                _CPU_METRIC_NAME,
                _MEMORY_METRIC_NAME,
            )
            request = BatchListMetricDataRequest(
                body=BatchListMetricDataRequestBody(
                    metrics=batch,
                    period="86400",
                    filter=Filter.AVERAGE,
                    _from=int(window_start.timestamp() * 1000),
                    to=int(window_end.timestamp() * 1000),
                )
            )
            try:
                response = client.batch_list_metric_data(request)
            except exceptions.ClientRequestException as exc:
                raise RuntimeError(f"华为云 CES 请求失败：{exc.status_code} {exc.error_code} {exc.error_msg}") from exc
            for metric in response.metrics or []:
                instance_id = self._metric_instance_id(metric)
                target = results.get(instance_id)
                if not target:
                    continue
                values = [float(point.average) for point in metric.datapoints or [] if point.average is not None]
                if metric.metric_name == _CPU_METRIC_NAME:
                    target["cpu"] = values
                elif metric.metric_name == _MEMORY_METRIC_NAME:
                    target["memory"] = values
            logger.info("Huawei CES response: project_id=%s result_count=%s", project_id, len(response.metrics or []))
        return results

    def _update_discovery(self, db, server: CloudServer, metric: CloudServerMetric, now: datetime) -> str:
        criteria: list[str] = []
        threshold = settings.huawei_idle_threshold_percent
        if metric.cpu_sample_count and metric.cpu_usage_avg <= threshold:
            criteria.append("cpu")
        if metric.memory_sample_count and metric.memory_usage_avg <= threshold:
            criteria.append("memory")
        discovery = db.query(IdleServerDiscovery).filter(IdleServerDiscovery.server_id == server.id).first()
        if not discovery and not criteria:
            return "not_candidate"
        if not discovery:
            discovery = IdleServerDiscovery(server_id=server.id, detected_time=now)
            db.add(discovery)

        discovery.cpu_usage_avg = metric.cpu_usage_avg
        discovery.memory_usage_avg = metric.memory_usage_avg
        if discovery.status == "confirmed" and discovery.confirm_expire_time and discovery.confirm_expire_time > now:
            return "confirmed"
        discovery.trigger_criteria = ",".join(criteria)
        if criteria:
            discovery.status = "pending"
            discovery.detected_time = now
        elif metric.data_status != "complete":
            discovery.status = "incomplete"
        else:
            discovery.status = "resolved"
        return discovery.status

    def sync(self) -> dict[str, int | str]:
        self.validate_settings()
        if not _sync_lock.acquire(blocking=False):
            raise RuntimeError("闲置主机监控同步正在执行，请稍后再试")

        # End yesterday to prevent a partially aggregated current-day point.
        now = beijing_now()
        window_end = now.replace(hour=0, minute=0, second=0, microsecond=0)
        window_start = window_end - timedelta(days=30)
        db = SessionLocal()
        try:
            servers = db.query(CloudServer).filter(
                CloudServer.provider == "huawei",
                CloudServer.is_active == 1,
                CloudServer.status == "ACTIVE",
            ).all()
            grouped: dict[str, list[CloudServer]] = {}
            for server in servers:
                if server.project_id:
                    grouped.setdefault(server.project_id, []).append(server)
            logger.info("Huawei idle sync started: server_count=%s project_count=%s window=%s~%s", len(servers), len(grouped), window_start.date(), window_end.date())

            collected: dict[str, dict[str, list[float]]] = {}
            for project_id, project_servers in grouped.items():
                collected.update(self._query_project_metrics(project_id, project_servers, window_start, window_end))

            complete = 0
            pending = 0
            incomplete = 0
            missing_cpu = 0
            missing_memory = 0
            for server in servers:
                values = collected.get(server.instance_id, {"cpu": [], "memory": []})
                cpu_values = values["cpu"]
                memory_values = values["memory"]
                metric = db.query(CloudServerMetric).filter(CloudServerMetric.server_id == server.id).first()
                if not metric:
                    metric = CloudServerMetric(server_id=server.id, sample_time=now)
                    db.add(metric)
                metric.sample_time = now
                metric.cpu_usage_avg = _mean(cpu_values)
                metric.memory_usage_avg = _mean(memory_values)
                metric.cpu_sample_count = len(cpu_values)
                metric.memory_sample_count = len(memory_values)
                metric.data_status = "complete" if cpu_values and memory_values else "incomplete"
                if not cpu_values:
                    missing_cpu += 1
                if not memory_values:
                    missing_memory += 1
                metric.update_user = None
                state = self._update_discovery(db, server, metric, now)
                if metric.data_status == "complete":
                    complete += 1
                else:
                    incomplete += 1
                if state == "pending":
                    pending += 1
                logger.info("Huawei idle metric: instance_id=%s cpu_avg=%s cpu_samples=%s memory_avg=%s memory_samples=%s state=%s", server.instance_id, metric.cpu_usage_avg, metric.cpu_sample_count, metric.memory_usage_avg, metric.memory_sample_count, state)
            db.commit()
            result = {
                "server_count": len(servers),
                "complete": complete,
                "incomplete": incomplete,
                "pending": pending,
                "missing_cpu": missing_cpu,
                "missing_memory": missing_memory,
            }
            logger.info("Huawei idle sync completed: %s", result)
            return result
        except Exception:
            db.rollback()
            logger.exception("Huawei idle sync failed")
            raise
        finally:
            db.close()
            _sync_lock.release()
