from datetime import date, datetime, time, timedelta

from app.core.timezone import beijing_now, format_datetime
from app.db.session import SessionLocal
from app.models.application import ReleaseBatch, ReleaseItem
from app.services.k8s_service import K8sService


class ReleaseStatusService:
    """Aggregate daily backend releases and query their current Kubernetes health."""

    def get_backend_pod_details(self, environment: str, service_name: str, expected_image: str = "") -> dict:
        service = K8sService(environment)
        try:
            health = service.get_deployment_health(deployment_name=service_name, expected_image=expected_image)
        except Exception as exc:
            health = {
                "namespace": "default",
                "container_name": "",
                "current_image": "",
                "desired_replicas": 0,
                "updated_replicas": 0,
                "ready_replicas": 0,
                "available_replicas": 0,
                "replicas": 0,
                "unavailable_replicas": 0,
                "ready_pods": 0,
                "pod_count": 0,
                "restart_count": 0,
                "health_status": "query_failed",
                "health_label": "查询失败",
                "health_type": "danger",
                "health_detail": str(exc),
                "pods": [],
            }
        finally:
            service.close()
        return {"service_name": service_name, "environment": environment, "check_time": format_datetime(beijing_now()), **health}

    def list_backend_status(
        self,
        page: int,
        page_size: int,
        start_date: date | None,
        end_date: date | None,
        environment: str,
        keyword: str,
    ) -> dict:
        db = SessionLocal()
        clients: dict[str, K8sService] = {}
        try:
            published_time = ReleaseBatch.create_time
            query = (
                db.query(ReleaseItem, ReleaseBatch)
                .join(ReleaseBatch, ReleaseBatch.id == ReleaseItem.release_batch_id)
                .filter(ReleaseBatch.release_type == "backend")
            )
            if start_date:
                query = query.filter(published_time >= datetime.combine(start_date, time.min))
            if end_date:
                query = query.filter(published_time < datetime.combine(end_date + timedelta(days=1), time.min))
            if environment:
                query = query.filter(ReleaseBatch.environment == environment)
            if keyword:
                query = query.filter(ReleaseItem.job_name.contains(keyword))
            records = query.order_by(published_time.desc(), ReleaseItem.id.desc()).all()

            grouped: dict[tuple[str, str], dict] = {}
            for item, batch in records:
                key = (batch.environment, item.job_name)
                if key not in grouped:
                    grouped[key] = {"item": item, "batch": batch, "release_count": 0}
                grouped[key]["release_count"] += 1
            services = list(grouped.values())
            total = len(services)
            page_services = services[(page - 1) * page_size:page * page_size]

            items = []
            for record in page_services:
                item, batch = record["item"], record["batch"]
                if batch.environment not in clients:
                    clients[batch.environment] = K8sService(batch.environment)
                try:
                    health = clients[batch.environment].get_deployment_health(
                        deployment_name=item.job_name,
                        expected_image=item.target_image or "",
                    )
                except Exception as exc:
                    health = {
                        "namespace": "default",
                        "container_name": "",
                        "current_image": "",
                        "desired_replicas": 0,
                        "updated_replicas": 0,
                        "ready_replicas": 0,
                        "available_replicas": 0,
                        "replicas": 0,
                        "unavailable_replicas": 0,
                        "ready_pods": 0,
                        "pod_count": 0,
                        "restart_count": 0,
                        "health_status": "query_failed",
                        "health_label": "查询失败",
                        "health_type": "danger",
                        "health_detail": str(exc),
                        "pods": [],
                    }
                items.append({
                    "service_name": item.job_name,
                    "environment": batch.environment,
                    "batch_id": batch.id,
                    "batch_no": batch.batch_no or str(batch.id),
                    "release_count": record["release_count"],
                    "published_time": format_datetime(batch.create_time),
                    "target_image": item.target_image or "",
                    "check_time": format_datetime(beijing_now()),
                    **health,
                })

            summary = {"healthy": 0, "deploying": 0, "abnormal": 0, "other": 0}
            for item in items:
                state = item["health_status"]
                if state in summary:
                    summary[state] += 1
                else:
                    summary["other"] += 1
            return {"total": total, "summary": summary, "items": items}
        finally:
            for service in clients.values():
                service.close()
            db.close()
