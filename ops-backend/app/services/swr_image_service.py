"""Read selectable versions from the configured production SWR repository."""

import logging
import re
from datetime import datetime, timezone

from app.core.config import settings
from app.core.timezone import BEIJING_TZ, format_datetime

logger = logging.getLogger(__name__)
TAG_PATTERN = r"[\w][\w.-]{0,127}"
DIGEST_PATTERN = r"sha256:[0-9a-f]{64}"


def image_repository(image: str) -> tuple[str, str]:
    registry = settings.huawei_swr_registry.rstrip("/")
    namespace = settings.huawei_swr_namespace
    prefix = f"{registry}/{namespace}/"
    if not registry or not namespace or not image.startswith(prefix):
        raise ValueError("该容器镜像不属于已配置的生产 SWR 仓库")
    name = image[len(prefix):].split("@", 1)[0].rsplit(":", 1)[0]
    if not re.fullmatch(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", name):
        raise ValueError("容器镜像仓库名称无效")
    return namespace, name


def image_tag(image: str) -> str:
    name = image.split("@", 1)[0].rsplit("/", 1)[-1]
    return name.rsplit(":", 1)[1] if ":" in name else ""


def _client():
    if not settings.huawei_swr_ak or not settings.huawei_swr_sk:
        raise ValueError("未配置生产 SWR 访问凭据")
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.http.http_config import HttpConfig
    from huaweicloudsdkswr.v2 import SwrClient
    from huaweicloudsdkswr.v2.region.swr_region import SwrRegion

    return (
        SwrClient.new_builder()
        .with_credentials(BasicCredentials(settings.huawei_swr_ak, settings.huawei_swr_sk))
        .with_region(SwrRegion.value_of(settings.huawei_swr_region))
        .with_http_config(HttpConfig(timeout=(3, 10), retry_times=0))
        .build()
    )


def _value(item, key: str):
    if isinstance(item, dict):
        return item.get("Tag" if key == "tag" and "Tag" in item else key)
    return getattr(item, key, None)


def _version(item) -> dict:
    tag, digest = _value(item, "tag") or "", _value(item, "digest") or ""
    updated = _value(item, "updated") or ""
    try:
        parsed = datetime.fromisoformat(updated.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        updated = format_datetime(parsed.astimezone(BEIJING_TZ))
    except (ValueError, TypeError, AttributeError):
        updated = ""
    return {"tag": tag, "digest": digest, "updated_at": updated}


def _read_error(exc: Exception) -> RuntimeError:
    logger.warning("SWR version query failed: error_type=%s status=%s", type(exc).__name__, getattr(exc, "status_code", None))
    return RuntimeError("读取 SWR 镜像版本失败，请检查仓库、访问权限和网络连接")


def list_image_versions(image: str, offset: int = 0, limit: int = 50, keyword: str = "") -> dict:
    namespace, repository = image_repository(image)
    from huaweicloudsdkswr.v2 import ListRepositoryTagsRequest

    try:
        response = _client().list_repository_tags(ListRepositoryTagsRequest(
            namespace=namespace, repository=repository, offset=offset, limit=limit,
            order_column="updated_at", order_type="desc", tag=keyword or None,
        ))
    except ValueError:
        raise
    except Exception as exc:
        raise _read_error(exc) from exc
    items = [_version(item) for item in (response.body or [])]
    items.sort(key=lambda item: item["updated_at"], reverse=True)
    current = image_tag(image)
    for item in items:
        item["is_current"] = item["tag"] == current
        item["selectable"] = bool(re.fullmatch(TAG_PATTERN, item["tag"], re.ASCII) and re.fullmatch(DIGEST_PATTERN, item["digest"]))
    return {"repository": f"{settings.huawei_swr_registry.rstrip('/')}/{namespace}/{repository}",
            "items": items, "has_more": len(items) == limit, "next_offset": offset + len(items)}


def resolve_image_version(image: str, tag: str, expected_digest: str) -> str:
    namespace, repository = image_repository(image)
    if not re.fullmatch(TAG_PATTERN, tag, re.ASCII) or not re.fullmatch(DIGEST_PATTERN, expected_digest):
        raise ValueError("镜像版本或摘要无效，请重新选择")
    if image_tag(image) == tag:
        raise ValueError("目标版本与当前版本一致，无需切换")
    from huaweicloudsdkswr.v2 import ShowRepoTagRequest

    try:
        item = _client().show_repo_tag(ShowRepoTagRequest(namespace=namespace, repository=repository, tag=tag))
    except ValueError:
        raise
    except Exception as exc:
        raise _read_error(exc) from exc
    if _value(item, "digest") != expected_digest:
        raise ValueError("所选 Tag 的镜像内容已变化，请刷新版本列表并重新确认")
    return f"{settings.huawei_swr_registry.rstrip('/')}/{namespace}/{repository}:{tag}@{expected_digest}"
