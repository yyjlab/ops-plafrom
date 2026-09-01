"""Huawei Cloud ECS inventory collector."""

import json
import logging
import threading
import uuid
from typing import Any

from app.core.config import settings
from app.core.timezone import beijing_now
from app.db.session import SessionLocal
from app.models.resource import CloudServer

logger = logging.getLogger(__name__)
_sync_lock = threading.Lock()


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return {}


def _ip_values(server: dict[str, Any]) -> tuple[str, str]:
    private_ips: list[str] = []
    public_ips: list[str] = []

    addresses = server.get("addresses") or {}
    for network_addresses in addresses.values() if isinstance(addresses, dict) else []:
        for address in network_addresses or []:
            address = _as_dict(address)
            ip = address.get("addr") or address.get("ip_address")
            if not ip:
                continue
            ip_type = address.get("OS-EXT-IPS:type") or address.get("type")
            if ip_type == "floating":
                public_ips.append(str(ip))
            else:
                private_ips.append(str(ip))

    for interface in server.get("network_interfaces") or []:
        interface = _as_dict(interface)
        for address in interface.get("ip_addresses") or []:
            address = _as_dict(address)
            ip = address.get("ip_address") or address.get("addr")
            if ip:
                private_ips.append(str(ip))
        public_ip = interface.get("public_ip_address")
        if public_ip:
            public_ips.append(str(public_ip))

    return ", ".join(dict.fromkeys(private_ips)), ", ".join(dict.fromkeys(public_ips))


class HuaweiEcsService:
    """Synchronize ECS assets into the platform database."""

    def validate_settings(self) -> None:
        if not settings.huawei_ecs_ak or not settings.huawei_ecs_sk:
            raise ValueError("未配置 HUAWEI_ECS_AK 或 HUAWEI_ECS_SK")
        if not self._project_ids():
            raise ValueError("未配置 HUAWEI_ECS_PROJECT_IDS")
        if not 1 <= settings.huawei_ecs_page_size <= 1000:
            raise ValueError("HUAWEI_ECS_PAGE_SIZE 必须在 1 到 1000 之间")

    @staticmethod
    def _project_ids() -> list[str]:
        return [item.strip() for item in settings.huawei_ecs_project_ids.split(",") if item.strip()]

    def _list_servers(self, project_id: str) -> list[dict[str, Any]]:
        try:
            from huaweicloudsdkcore.auth.credentials import BasicCredentials
            from huaweicloudsdkcore.exceptions import exceptions
            from huaweicloudsdkecs.v2 import EcsClient, ListServersDetailsRequest
            from huaweicloudsdkecs.v2.region.ecs_region import EcsRegion
        except ImportError as exc:
            raise RuntimeError("缺少华为云 ECS SDK，请执行 pip install -r requirements.txt") from exc

        credentials = BasicCredentials(settings.huawei_ecs_ak, settings.huawei_ecs_sk, project_id)
        client = EcsClient.new_builder().with_credentials(credentials).with_region(EcsRegion.value_of(settings.huawei_ecs_region)).build()
        marker = ""
        servers: list[dict[str, Any]] = []
        try:
            while True:
                logger.info(
                    "Huawei ECS request: region=%s project_id=%s marker=%s limit=%s",
                    settings.huawei_ecs_region,
                    project_id,
                    marker or "<first-page>",
                    settings.huawei_ecs_page_size,
                )
                request = ListServersDetailsRequest(limit=settings.huawei_ecs_page_size)
                if marker:
                    request.marker = marker
                response = client.list_servers_details(request)
                page = [_as_dict(item) for item in (response.servers or [])]
                servers.extend(page)
                logger.info(
                    "Huawei ECS response: region=%s project_id=%s page_count=%s total_fetched=%s",
                    settings.huawei_ecs_region,
                    project_id,
                    len(page),
                    len(servers),
                )
                if len(page) < settings.huawei_ecs_page_size:
                    break
                marker = str(page[-1].get("id") or "")
                if not marker:
                    break
        except exceptions.ClientRequestException as exc:
            raise RuntimeError(f"华为云 ECS 请求失败：{exc.status_code} {exc.error_code} {exc.error_msg}") from exc
        return servers

    def sync(self) -> dict[str, int | str]:
        self.validate_settings()
        if not _sync_lock.acquire(blocking=False):
            raise RuntimeError("华为云 ECS 同步正在执行，请稍后再试")

        batch_id = str(uuid.uuid4())
        sync_time = beijing_now()
        db = SessionLocal()
        try:
            project_ids = self._project_ids()
            logger.info(
                "Huawei ECS sync started: batch_id=%s region=%s project_count=%s",
                batch_id,
                settings.huawei_ecs_region,
                len(project_ids),
            )
            created = 0
            updated = 0
            fetched_total = 0
            seen_instance_ids: set[str] = set()
            for project_id in project_ids:
                servers = self._list_servers(project_id)
                fetched_total += len(servers)
                for server in servers:
                    instance_id = str(server.get("id") or "")
                    if not instance_id:
                        logger.warning("Skip Huawei ECS response without instance id: %s", server)
                        continue
                    seen_instance_ids.add(instance_id)
                    metadata = _as_dict(server.get("metadata"))
                    flavor = _as_dict(server.get("flavor"))
                    private_ip, public_ip = _ip_values(server)
                    logger.info(
                        "Huawei ECS server fetched: project_id=%s instance_id=%s name=%s status=%s private_ip=%s public_ip=%s vcpu=%s memory_mb=%s",
                        project_id,
                        instance_id,
                        server.get("name") or "",
                        server.get("status") or "",
                        private_ip or "-",
                        public_ip or "-",
                        flavor.get("vcpus") or 0,
                        flavor.get("ram") or 0,
                    )
                    record = db.query(CloudServer).filter(CloudServer.provider == "huawei", CloudServer.instance_id == instance_id).first()
                    if not record:
                        record = CloudServer(provider="huawei", instance_id=instance_id)
                        db.add(record)
                        created += 1
                    else:
                        updated += 1

                    memory_mb = flavor.get("ram") or 0
                    record.name = str(server.get("name") or "")
                    record.region = settings.huawei_ecs_region
                    record.project_id = project_id
                    record.status = str(server.get("status") or "")
                    record.flavor = str(flavor.get("id") or flavor.get("name") or "")
                    record.private_ip = private_ip[:100]
                    record.public_ip = public_ip[:100]
                    record.vcpu = int(flavor.get("vcpus") or 0)
                    record.memory_gb = round(float(memory_mb) / 1024, 2)
                    record.os_type = str(metadata.get("os_type") or metadata.get("image_name") or "")[:120]
                    record.source_data = json.dumps(server, ensure_ascii=False, default=str)
                    record.last_sync_time = sync_time
                    record.last_seen_at = sync_time
                    record.sync_batch_id = batch_id
                    record.is_active = 1

            if not seen_instance_ids:
                raise RuntimeError("华为云 ECS 同步未获取到任何实例，已跳过失效标记以保留现有清单")

            # Mark missing resources only after every page has completed.
            deactivated = db.query(CloudServer).filter(
                CloudServer.provider == "huawei",
                CloudServer.region == settings.huawei_ecs_region,
                CloudServer.project_id.in_(project_ids),
                CloudServer.instance_id.notin_(seen_instance_ids),
                CloudServer.is_active == 1,
            ).update({CloudServer.is_active: 0}, synchronize_session=False)
            db.commit()
            result = {"batch_id": batch_id, "total": created + updated, "created": created, "updated": updated, "deactivated": deactivated}
            logger.info("Huawei ECS sync completed: %s", result)
            return result
        except Exception:
            db.rollback()
            logger.exception("Huawei ECS sync failed")
            raise
        finally:
            db.close()
            _sync_lock.release()
