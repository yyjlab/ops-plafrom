from datetime import timedelta

from app.core.timezone import beijing_now, format_datetime
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.resource import CloudServer, CloudServerMetric, IdleServerDiscovery


class ResourceService:
    """Resource data uses the platform's single database and normalized tables."""

    def list_servers(self, page: int, page_size: int, keyword: str = "") -> dict:
        db = SessionLocal()
        try:
            query = db.query(CloudServer).filter(CloudServer.is_active == 1)
            if keyword:
                query = query.filter(
                    CloudServer.name.contains(keyword)
                    | CloudServer.instance_id.contains(keyword)
                    | CloudServer.private_ip.contains(keyword)
                    | CloudServer.public_ip.contains(keyword)
                )
            total = query.count()
            records = query.order_by(CloudServer.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
            return {
                "total": total,
                "items": [
                    {
                        "id": item.id,
                        "provider": item.provider,
                        "instance_id": item.instance_id,
                        "name": item.name,
                        "region": item.region,
                        "project_id": item.project_id,
                        "status": item.status,
                        "flavor": item.flavor,
                        "private_ip": item.private_ip,
                        "public_ip": item.public_ip,
                        "vcpu": item.vcpu,
                        "memory_gb": item.memory_gb,
                        "os_type": item.os_type,
                        "last_sync_time": format_datetime(item.last_sync_time),
                        "create_time": format_datetime(item.create_time),
                        "update_time": format_datetime(item.update_time),
                    }
                    for item in records
                ],
            }
        finally:
            db.close()

    def list_idle_servers(self, page: int, page_size: int, criterion: str) -> dict:
        db = SessionLocal()
        try:
            usage_column = (
                IdleServerDiscovery.memory_usage_avg
                if criterion == "memory"
                else IdleServerDiscovery.cpu_usage_avg
            )
            query = (
                db.query(IdleServerDiscovery, CloudServer, CloudServerMetric)
                .join(CloudServer, CloudServer.id == IdleServerDiscovery.server_id)
                .outerjoin(CloudServerMetric, CloudServerMetric.server_id == CloudServer.id)
                # Only current, unconfirmed candidates are actionable. A cloud
                # inventory change does not remove a pending idle finding.
                .filter(
                    CloudServer.is_active == 1,
                    CloudServer.status == "ACTIVE",
                    IdleServerDiscovery.status == "pending",
                    IdleServerDiscovery.trigger_criteria.contains(criterion),
                    usage_column <= settings.huawei_idle_threshold_percent,
                )
            )
            total = query.count()
            records = query.order_by(usage_column.asc(), IdleServerDiscovery.detected_time.desc()).offset((page - 1) * page_size).limit(page_size).all()
            return {
                "total": total,
                "items": [
                    {
                        "id": discovery.id,
                        "server_id": server.id,
                        "instance_id": server.instance_id,
                        "name": server.name,
                        "private_ip": server.private_ip,
                        "cpu_usage_avg": discovery.cpu_usage_avg,
                        "memory_usage_avg": discovery.memory_usage_avg,
                        "status": discovery.status,
                        "metric_sample_time": format_datetime(metric.sample_time) if metric else "",
                        "metric_update_time": format_datetime(metric.update_time) if metric else "",
                        "confirm_expire_time": format_datetime(discovery.confirm_expire_time),
                        "trigger_criteria": discovery.trigger_criteria,
                    }
                    for discovery, server, metric in records
                ],
            }
        finally:
            db.close()

    def list_missing_idle_metrics(self) -> dict:
        """List registered ECS instances lacking either required Cloud Eye metric."""
        db = SessionLocal()
        try:
            query = (
                db.query(CloudServer, CloudServerMetric)
                .outerjoin(CloudServerMetric, CloudServerMetric.server_id == CloudServer.id)
                .filter(
                    CloudServer.provider == "huawei",
                    CloudServer.is_active == 1,
                    CloudServer.status == "ACTIVE",
                    (
                        CloudServerMetric.id.is_(None)
                        | (CloudServerMetric.cpu_sample_count == 0)
                        | (CloudServerMetric.memory_sample_count == 0)
                    ),
                )
                .order_by(CloudServer.name.asc())
            )
            records = query.all()
            return {
                "total": len(records),
                "items": [
                    {
                        "server_id": server.id,
                        "name": server.name,
                        "instance_id": server.instance_id,
                        "private_ip": server.private_ip,
                        "cpu_usage_avg": metric.cpu_usage_avg if metric else None,
                        "memory_usage_avg": metric.memory_usage_avg if metric else None,
                        "cpu_sample_count": metric.cpu_sample_count if metric else 0,
                        "memory_sample_count": metric.memory_sample_count if metric else 0,
                        "sample_time": format_datetime(metric.sample_time) if metric else "",
                    }
                    for server, metric in records
                ],
            }
        finally:
            db.close()

    def confirm_idle_server(self, discovery_id: int, user_id: int) -> None:
        db = SessionLocal()
        try:
            discovery = db.query(IdleServerDiscovery).filter(IdleServerDiscovery.id == discovery_id).first()
            if not discovery:
                raise ValueError("闲置主机记录不存在")
            if discovery.status != "pending":
                raise ValueError("仅待确认的闲置主机可以确认")
            now = beijing_now()
            discovery.status = "confirmed"
            discovery.handled_user = user_id
            discovery.handled_time = now
            discovery.confirm_expire_time = now + timedelta(days=30)
            discovery.update_user = user_id
            db.commit()
        finally:
            db.close()
