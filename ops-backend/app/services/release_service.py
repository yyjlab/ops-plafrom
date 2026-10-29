"""Pre-production Jenkins batch release execution."""

import base64
import json
import logging
import re
import ssl
import threading
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin
from urllib.request import HTTPSHandler, Request, build_opener

from app.core.config import settings
from app.core.timezone import BEIJING_TZ, beijing_now
from app.db.session import SessionLocal
from app.models.application import ReleaseBatch, ReleaseItem, ReleaseLog
from app.services.k8s_service import HAS_K8S, K8sService, deployment_label_selector

logger = logging.getLogger(__name__)
_JOB_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")
_JENKINS_QUEUE_RESOLUTION_TIMEOUT_SECONDS = 10 * 60


def parse_jobs(content: str) -> list[str]:
    """Accept the same newline format as the existing shell scripts."""
    jobs, seen = [], set()
    for raw_line in content.splitlines():
        job_name = raw_line.strip()
        if not job_name or job_name.startswith("#"):
            continue
        if not _JOB_NAME_PATTERN.fullmatch(job_name):
            raise ValueError(f"Job 名称格式无效：{job_name}")
        if job_name not in seen:
            seen.add(job_name)
            jobs.append(job_name)
    if not jobs:
        raise ValueError("请至少输入一个 Jenkins Job 名称")
    if len(jobs) > 200:
        raise ValueError("单次最多发布 200 个服务")
    return jobs


def default_interval(release_type: str) -> int:
    return settings.jenkins_pre_frontend_interval_seconds if release_type == "frontend" else settings.jenkins_pre_backend_interval_seconds


def validate_pre_jenkins_settings() -> None:
    if not settings.jenkins_pre_url or not settings.jenkins_pre_username or not (settings.jenkins_pre_api_token or settings.jenkins_pre_password):
        raise ValueError("未配置预发 Jenkins 地址、账号或 API Token")
    if not settings.jenkins_pre_url.startswith(("http://", "https://")):
        raise ValueError("JENKINS_PRE_URL 必须以 http:// 或 https:// 开头")


def start_pre_release(batch_id: int) -> None:
    threading.Thread(target=_run_pre_release, args=(batch_id,), daemon=True, name=f"pre-release-{batch_id}").start()


def start_prod_release(batch_id: int) -> None:
    threading.Thread(target=_run_prod_release, args=(batch_id,), daemon=True, name=f"prod-release-{batch_id}").start()


def validate_prod_release_settings(release_type: str, jobs: list[str]) -> None:
    if release_type == "frontend" or "mall-back" in jobs:
        if not settings.jenkins_prod_url or not settings.jenkins_prod_username or not (settings.jenkins_prod_api_token or settings.jenkins_prod_password):
            raise ValueError("未配置生产 Jenkins 地址、账号或 API Token")
        if not settings.jenkins_prod_url.startswith(("http://", "https://")):
            raise ValueError("JENKINS_PROD_URL 必须以 http:// 或 https:// 开头")
    if release_type == "backend":
        if not HAS_K8S:
            raise ValueError("未安装 Kubernetes 依赖，请执行 pip install -r requirements.txt")
        if not settings.huawei_swr_ak or not settings.huawei_swr_sk or not settings.huawei_swr_namespace:
            raise ValueError("未配置生产 SWR AK、SK 或组织名称")


def _write_log(db, batch: ReleaseBatch, message: str, level: str = "INFO", item: ReleaseItem | None = None) -> None:
    db.add(ReleaseLog(release_batch_id=batch.id, release_item_id=item.id if item else None, level=level, message=message[:4000], create_user=batch.triggered_by, update_user=batch.triggered_by))
    logger.info("Pre release batch=%s%s %s", batch.id, f" job={item.job_name}" if item else "", message)


def _job_path(job_name: str) -> str:
    return "/job/".join(quote(part, safe="") for part in job_name.split("/"))


def _jenkins_opener(verify_tls: bool):
    return build_opener() if verify_tls else build_opener(HTTPSHandler(context=ssl._create_unverified_context()))


def _jenkins_auth_header(username: str, password: str) -> str:
    authorization = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return f"Basic {authorization}"


def _jenkins_crumb(base_url: str, auth_header: str, opener, timeout: int) -> dict[str, str]:
    request = Request(f"{base_url.rstrip('/')}/crumbIssuer/api/json", method="GET", headers={"Authorization": auth_header})
    try:
        with opener.open(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
            field, crumb = data.get("crumbRequestField"), data.get("crumb")
            return {field: crumb} if field and crumb else {}
    except HTTPError as exc:
        if exc.code == 404:
            return {}
        logger.warning("Failed to fetch Jenkins crumb: http_status=%s message=%s", exc.code, exc.reason)
        return {}
    except (URLError, json.JSONDecodeError) as exc:
        logger.warning("Failed to fetch Jenkins crumb: %s", exc)
        return {}


def _jenkins_job_endpoint(base_url: str, job_name: str) -> str:
    return f"{base_url.rstrip('/')}/job/{_job_path(job_name)}/buildWithParameters"


def _jenkins_job_builds_endpoint(base_url: str, job_name: str) -> str:
    tree = "builds[number,url,queueId,building,result,timestamp,duration]{0,30}"
    return f"{base_url.rstrip('/')}/job/{_job_path(job_name)}/api/json?tree={quote(tree, safe='[]=,')}"


def _jenkins_job_info_endpoint(base_url: str, job_name: str) -> str:
    tree = "name,url,buildable,property[parameterDefinitions[name,type,choices]]"
    return f"{base_url.rstrip('/')}/job/{_job_path(job_name)}/api/json?tree={quote(tree, safe='[]=,')}"


def _extract_queue_id(jenkins_url: str) -> int | None:
    match = re.search(r"/queue/item/(\d+)/?", jenkins_url)
    return int(match.group(1)) if match else None


def _extract_build_number(build_url: str) -> int | None:
    match = re.search(r"/(\d+)/?$", build_url.rstrip("/"))
    return int(match.group(1)) if match else None


def _trigger_jenkins_job(
    base_url: str,
    username: str,
    password: str,
    timeout: int,
    verify_tls: bool,
    job_name: str,
    parameters: list[dict[str, str]],
) -> tuple[int, str, str]:
    payload = urlencode({parameter["name"]: parameter["value"] for parameter in parameters}).encode("utf-8")
    opener = _jenkins_opener(verify_tls)
    auth_header = _jenkins_auth_header(username, password)
    headers = {"Authorization": auth_header, "Content-Type": "application/x-www-form-urlencoded"}
    headers.update(_jenkins_crumb(base_url, auth_header, opener, timeout))
    request = Request(_jenkins_job_endpoint(base_url, job_name), data=payload, method="POST", headers=headers)
    try:
        with opener.open(request, timeout=timeout) as response:
            queue_url = response.headers.get("Location", "")
            return response.status, urljoin(base_url.rstrip("/") + "/", queue_url) if queue_url else "", "Jenkins 已接收构建请求"
    except HTTPError as exc:
        message = exc.read().decode("utf-8", errors="replace").strip() or str(exc.reason)
        return exc.code, exc.headers.get("Location", ""), message
    except URLError as exc:
        return 0, "", f"Jenkins 请求异常：{exc.reason}"


def _jenkins_json(url: str, base_url: str, username: str, password: str, timeout: int, verify_tls: bool) -> tuple[int, dict, str]:
    opener = _jenkins_opener(verify_tls)
    auth_header = _jenkins_auth_header(username, password)
    headers = {"Authorization": auth_header}
    headers.update(_jenkins_crumb(base_url, auth_header, opener, timeout))
    request = Request(url, method="GET", headers=headers)
    try:
        with opener.open(request, timeout=timeout) as response:
            payload = response.read().decode("utf-8")
            return response.status, json.loads(payload), ""
    except HTTPError as exc:
        message = exc.read().decode("utf-8", errors="replace").strip() or str(exc.reason)
        return exc.code, {}, message
    except URLError as exc:
        return 0, {}, f"Jenkins 请求异常：{exc.reason}"
    except json.JSONDecodeError as exc:
        return 0, {}, f"Jenkins 响应不是合法 JSON：{exc}"


def _jenkins_text(url: str, base_url: str, username: str, password: str, timeout: int, verify_tls: bool) -> tuple[int, str]:
    opener = _jenkins_opener(verify_tls)
    auth_header = _jenkins_auth_header(username, password)
    headers = {"Authorization": auth_header}
    headers.update(_jenkins_crumb(base_url, auth_header, opener, timeout))
    request = Request(url, method="GET", headers=headers)
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        message = exc.read().decode("utf-8", errors="replace").strip() or str(exc.reason)
        return exc.code, message
    except URLError as exc:
        return 0, f"Jenkins 请求异常：{exc.reason}"


def _recalculate_batch_status(db, batch: ReleaseBatch) -> None:
    all_items = db.query(ReleaseItem).filter(ReleaseItem.release_batch_id == batch.id).all()
    batch.success_count = sum(1 for item in all_items if item.status == "success")
    batch.failure_count = sum(1 for item in all_items if item.status == "failed")
    has_active_items = any(item.status in {"queued", "triggering", "triggered", "running", "rolling"} for item in all_items)
    completed_at = max((item.finished_at for item in all_items if item.finished_at), default=beijing_now())
    if batch.status == "stopping":
        if has_active_items:
            return
        batch.status = "stopped"
        batch.finished_at = completed_at
    elif has_active_items:
        batch.status = "running"
    elif batch.failure_count == 0:
        batch.status = "success"
        batch.finished_at = completed_at
    elif batch.success_count:
        batch.status = "partial"
        batch.finished_at = completed_at
    else:
        batch.status = "failed"
        batch.finished_at = completed_at


def request_prod_release_stop(db, batch: ReleaseBatch, user_id: int) -> int:
    """Stop not-yet-started production release items without rolling back active ones."""
    if batch.status not in {"queued", "running", "stopping"}:
        raise ValueError("当前批次不在可停止状态")
    queued_items = db.query(ReleaseItem).filter(ReleaseItem.release_batch_id == batch.id, ReleaseItem.status == "queued").all()
    if not queued_items:
        raise ValueError("没有可停止的后续服务；已开始的发布不会被自动中断")
    stopped_at = beijing_now()
    for item in queued_items:
        item.status = "stopped"
        item.response_message = "已停止后续下发"
        item.finished_at = stopped_at
        item.update_user = user_id
    batch.status = "stopping"
    batch.update_user = user_id
    _write_log(db, batch, f"已请求停止后续下发，共停止 {len(queued_items)} 个尚未开始的服务")
    return len(queued_items)


def _prod_stop_requested(db, batch: ReleaseBatch) -> bool:
    # Callers commit their item changes before polling. End the read transaction so
    # MySQL does not keep serving an older repeatable-read snapshot.
    db.commit()
    db.refresh(batch)
    return batch.status == "stopping"


def _wait_prod_interval_or_stop(db, batch: ReleaseBatch, interval_seconds: int) -> bool:
    """Wait in short slices so a stop request takes effect promptly."""
    deadline = time.monotonic() + interval_seconds
    while time.monotonic() < deadline:
        if _prod_stop_requested(db, batch):
            return True
        time.sleep(min(1, max(0, deadline - time.monotonic())))
    return _prod_stop_requested(db, batch)


def _jenkins_settings_for_batch(batch: ReleaseBatch) -> tuple[str, str, str, int, bool]:
    if batch.environment == "prod":
        return (
            settings.jenkins_prod_url,
            settings.jenkins_prod_username,
            settings.jenkins_prod_api_token or settings.jenkins_prod_password,
            settings.jenkins_prod_timeout_seconds,
            settings.jenkins_prod_verify_tls,
        )
    return (
        settings.jenkins_pre_url,
        settings.jenkins_pre_username,
        settings.jenkins_pre_api_token or settings.jenkins_pre_password,
        settings.jenkins_pre_timeout_seconds,
        settings.jenkins_pre_verify_tls,
    )


def _build_status_message(build: dict) -> tuple[str, str]:
    number = build.get("number")
    url = build.get("url") or ""
    prefix = f"Jenkins 构建 #{number}" if number else "Jenkins 构建"
    if build.get("building"):
        return "running", f"{prefix} 执行中{f'：{url}' if url else ''}"
    result = build.get("result") or ""
    if result == "SUCCESS":
        return "success", f"{prefix} 成功{f'：{url}' if url else ''}"
    if result:
        return "failed", f"{prefix} 结束，结果 {result}{f'：{url}' if url else ''}"
    return "triggered", f"{prefix} 已创建，等待 Jenkins 返回结果{f'：{url}' if url else ''}"


def _apply_jenkins_build(item: ReleaseItem, build: dict) -> tuple[str, str]:
    build_url = build.get("url") or item.jenkins_build_url or item.jenkins_queue_url
    build_number = build.get("number") or _extract_build_number(build_url)
    item.jenkins_build_url = build_url or ""
    item.jenkins_build_number = build_number
    item.jenkins_result = build.get("result") or ""
    item.jenkins_building = 1 if build.get("building") else 0
    return _build_status_message(build)


def _jenkins_build_finished_at(build: dict) -> datetime:
    """Use Jenkins' own start timestamp and elapsed duration as the completion time."""
    try:
        started_at_ms = int(build.get("timestamp"))
        duration_ms = max(0, int(build.get("duration")))
        if started_at_ms <= 0:
            raise ValueError("invalid Jenkins build timestamp")
        return datetime.fromtimestamp(
            (started_at_ms + duration_ms) / 1000,
            tz=timezone.utc,
        ).astimezone(BEIJING_TZ).replace(tzinfo=None)
    except (TypeError, ValueError, OSError, OverflowError):
        logger.warning("Jenkins build is missing a usable timestamp or duration; using observation time")
        return beijing_now()


def _find_build_by_queue_id(base_url: str, username: str, password: str, timeout: int, verify_tls: bool, job_name: str, queue_id: int | None) -> tuple[int, dict, str]:
    if queue_id is None:
        return 0, {}, ""
    status_code, job_data, message = _jenkins_json(_jenkins_job_builds_endpoint(base_url, job_name), base_url, username, password, timeout, verify_tls)
    if status_code != 200:
        return status_code, {}, message
    for build in job_data.get("builds") or []:
        if _build_matches_queue_id(build, queue_id):
            return 200, build, ""
    return 0, {}, ""


def _build_matches_queue_id(build: dict, queue_id: int | None) -> bool:
    if queue_id is None or build.get("queueId") is None:
        return False
    try:
        return int(build["queueId"]) == int(queue_id)
    except (TypeError, ValueError):
        return False


def _queue_resolution_expired(item: ReleaseItem) -> bool:
    if not item.triggered_at:
        return False
    return (beijing_now() - item.triggered_at).total_seconds() >= _JENKINS_QUEUE_RESOLUTION_TIMEOUT_SECONDS


def _reset_to_queue_tracking(item: ReleaseItem, base_url: str) -> None:
    item.jenkins_queue_url = f"{base_url.rstrip('/')}/queue/item/{item.jenkins_queue_id}/"
    item.jenkins_build_url = ""
    item.jenkins_build_number = None
    item.jenkins_result = ""
    item.jenkins_building = 0
    item.status = "triggered"
    item.finished_at = None
    item.response_message = f"Jenkins 队列 #{item.jenkins_queue_id} 已触发，等待精确匹配构建编号"


def refresh_jenkins_statuses(db, batch: ReleaseBatch, refresh_finished: bool = False) -> None:
    base_url, username, password, timeout, verify_tls = _jenkins_settings_for_batch(batch)
    if not base_url or not username or not password:
        return
    items = db.query(ReleaseItem).filter(ReleaseItem.release_batch_id == batch.id, ReleaseItem.deploy_mode == "jenkins", ReleaseItem.jenkins_queue_url != "").order_by(ReleaseItem.sequence.asc()).all()
    changed = False
    for item in items:
        needs_legacy_binding_check = item.jenkins_queue_id is not None and "/queue/" not in item.jenkins_queue_url
        if item.status in {"success", "failed"} and item.response_message.startswith("Jenkins 构建") and (
            not refresh_finished or batch.status in {"queued", "running", "stopping"}
        ) and not needs_legacy_binding_check:
            continue
        jenkins_url = item.jenkins_queue_url.rstrip("/")
        build_url = item.jenkins_build_url.rstrip("/") or jenkins_url
        if "/queue/" in jenkins_url:
            queue_id = item.jenkins_queue_id or _extract_queue_id(jenkins_url)
            if queue_id and item.jenkins_queue_id != queue_id:
                item.jenkins_queue_id = queue_id
                changed = True
            queue_api_url = f"{jenkins_url}/api/json"
            status_code, queue_data, message = _jenkins_json(queue_api_url, base_url, username, password, timeout, verify_tls)
            if status_code != 200:
                fallback_status, fallback_build, fallback_message = _find_build_by_queue_id(base_url, username, password, timeout, verify_tls, item.job_name, queue_id)
                if fallback_status == 200 and fallback_build:
                    new_status, new_message = _apply_jenkins_build(item, fallback_build)
                    finished_at = _jenkins_build_finished_at(fallback_build) if new_status in {"success", "failed"} else None
                    if item.status != new_status or item.response_message != new_message or (finished_at and item.finished_at != finished_at):
                        item.status = new_status
                        item.response_message = new_message[:4000]
                        if finished_at:
                            item.finished_at = finished_at
                        _write_log(db, batch, new_message, "ERROR" if new_status == "failed" else "INFO", item)
                        changed = True
                    continue
                if queue_id is not None and status_code == 404 and _queue_resolution_expired(item):
                    new_message = f"Jenkins 队列 #{queue_id} 已失效，且未找到 queueId 匹配的构建"
                    if item.status != "failed" or item.response_message != new_message:
                        item.status = "failed"
                        item.jenkins_building = 0
                        item.response_message = new_message
                        item.finished_at = beijing_now()
                        _write_log(db, batch, new_message, "ERROR", item)
                        changed = True
                    continue
                final_message = fallback_message or message
                if final_message and final_message[:4000] != item.response_message:
                    item.response_message = final_message[:4000]
                    _write_log(db, batch, f"查询 Jenkins 队列状态失败，HTTP {status_code or '请求异常'}：{final_message}", "ERROR", item)
                    changed = True
                continue
            executable = queue_data.get("executable") or {}
            build_url = executable.get("url")
            if not build_url:
                fallback_status, fallback_build, _ = _find_build_by_queue_id(base_url, username, password, timeout, verify_tls, item.job_name, queue_id)
                if fallback_status == 200 and fallback_build:
                    new_status, new_message = _apply_jenkins_build(item, fallback_build)
                    finished_at = _jenkins_build_finished_at(fallback_build) if new_status in {"success", "failed"} else None
                    if item.status != new_status or item.response_message != new_message or (finished_at and item.finished_at != finished_at):
                        item.status = new_status
                        item.response_message = new_message[:4000]
                        if finished_at:
                            item.finished_at = finished_at
                        _write_log(db, batch, new_message, "ERROR" if new_status == "failed" else "INFO", item)
                        changed = True
                    continue
                new_message = "Jenkins 已进入队列，等待分配构建编号"
                if item.response_message != new_message:
                    item.response_message = new_message
                    changed = True
                continue
            item.jenkins_build_url = build_url
            item.jenkins_build_number = _extract_build_number(build_url)
        build_api_url = f"{build_url.rstrip('/')}/api/json"
        build_status_code, build_data, build_message = _jenkins_json(build_api_url, base_url, username, password, timeout, verify_tls)
        if build_status_code != 200:
            if build_message and build_message[:4000] != item.response_message:
                item.response_message = build_message[:4000]
                _write_log(db, batch, f"查询 Jenkins 构建状态失败，HTTP {build_status_code or '请求异常'}：{build_message}", "ERROR", item)
                changed = True
            continue
        if item.jenkins_queue_id is not None and not _build_matches_queue_id(build_data, item.jenkins_queue_id):
            fallback_status, fallback_build, _ = _find_build_by_queue_id(base_url, username, password, timeout, verify_tls, item.job_name, item.jenkins_queue_id)
            if fallback_status == 200 and fallback_build:
                item.jenkins_queue_url = f"{base_url.rstrip('/')}/queue/item/{item.jenkins_queue_id}/"
                build_data = fallback_build
            elif batch.status in {"queued", "running", "stopping"}:
                stale_number = build_data.get("number") or _extract_build_number(build_url)
                _reset_to_queue_tracking(item, base_url)
                _write_log(db, batch, f"忽略 queueId 不匹配的 Jenkins 构建 #{stale_number}，继续等待队列 #{item.jenkins_queue_id} 对应构建", "ERROR", item)
                changed = True
                continue
            else:
                continue
        new_status, new_message = _apply_jenkins_build(item, build_data)
        finished_at = _jenkins_build_finished_at(build_data) if new_status in {"success", "failed"} else None
        if item.status != new_status or item.response_message != new_message or (finished_at and item.finished_at != finished_at):
            item.status = new_status
            item.response_message = new_message[:4000]
            if finished_at:
                item.finished_at = finished_at
            _write_log(db, batch, new_message, "ERROR" if new_status == "failed" else "INFO", item)
            changed = True
    if changed:
        _recalculate_batch_status(db, batch)
        db.commit()


def get_jenkins_console_tail(batch: ReleaseBatch, item: ReleaseItem, max_lines: int = 500) -> dict:
    if item.deploy_mode != "jenkins":
        raise ValueError("该发布项不是 Jenkins 发布")
    build_url = (item.jenkins_build_url or item.jenkins_queue_url or "").rstrip("/")
    if not build_url or "/queue/" in build_url:
        raise ValueError("尚未获取到 Jenkins 构建地址，请先刷新状态")
    base_url, username, password, timeout, verify_tls = _jenkins_settings_for_batch(batch)
    if not base_url or not username or not password:
        raise ValueError("未配置 Jenkins 地址、账号或 API Token")
    status_code, console = _jenkins_text(f"{build_url}/consoleText", base_url, username, password, timeout, verify_tls)
    if status_code != 200:
        raise ValueError(f"获取 Jenkins 日志失败，HTTP {status_code or '请求异常'}：{console}")
    lines = console.splitlines()
    tail_lines = lines[-max_lines:]
    return {
        "job_name": item.job_name,
        "build_number": item.jenkins_build_number,
        "build_url": build_url,
        "jenkins_result": item.jenkins_result,
        "total_lines": len(lines),
        "returned_lines": len(tail_lines),
        "console": "\n".join(tail_lines),
    }


def _trigger_job(job_name: str, branch: str, release_type: str) -> tuple[int, str, str]:
    parameters = [{"name": "branch", "value": branch}]
    if release_type == "backend" and job_name == "mall-back":
        parameters.append({"name": "env", "value": "PRE"})
    return _trigger_jenkins_job(
        settings.jenkins_pre_url,
        settings.jenkins_pre_username,
        settings.jenkins_pre_api_token or settings.jenkins_pre_password,
        settings.jenkins_pre_timeout_seconds,
        settings.jenkins_pre_verify_tls,
        job_name,
        parameters,
    )


def _trigger_prod_job(job_name: str, branch: str, release_type: str, frontend_publish_mode: str = "") -> tuple[int, str, str]:
    parameters = [{"name": "branch", "value": branch}]
    if release_type == "frontend" and frontend_publish_mode in {"preprod", "build"}:
        parameters.append({"name": "deploy_mode", "value": frontend_publish_mode})
    if release_type == "backend" and job_name == "mall-back":
        parameters.append({"name": "env", "value": "PROD"})
    return _trigger_jenkins_job(
        settings.jenkins_prod_url,
        settings.jenkins_prod_username,
        settings.jenkins_prod_api_token or settings.jenkins_prod_password,
        settings.jenkins_prod_timeout_seconds,
        settings.jenkins_prod_verify_tls,
        job_name,
        parameters,
    )


def _jenkins_parameter_definitions(job_data: dict) -> dict[str, dict]:
    definitions = {}
    for prop in job_data.get("property") or []:
        for definition in prop.get("parameterDefinitions") or []:
            name = definition.get("name")
            if name:
                definitions[name] = definition
    return definitions


def _jenkins_choice_values(definition: dict) -> set[str]:
    choices = definition.get("choices")
    if isinstance(choices, str):
        return {choice.strip() for choice in choices.splitlines() if choice.strip()}
    if isinstance(choices, list):
        return {choice.strip() for choice in choices if isinstance(choice, str) and choice.strip()}
    return set()


def validate_frontend_build_jobs(release_type: str, jobs: list[str], build_jobs: list[str]) -> set[str]:
    if build_jobs and release_type != "frontend":
        raise ValueError("只有生产前端发布可指定按分支编译的服务")
    if len(build_jobs) != len(set(build_jobs)) or any(job not in jobs for job in build_jobs):
        raise ValueError("按分支编译的服务必须是本批次中不重复的服务名称")
    return set(build_jobs)


def validate_confirmed_frontend_modes(jobs: list[str], confirmed_modes: dict[str, str], precheck: dict) -> dict[str, str]:
    current_modes = {item["name"]: item.get("publish_mode", "") for item in precheck["items"]}
    if set(confirmed_modes) - set(current_modes):
        raise ValueError("已确认的服务与当前批次不一致，请重新进行发布前检查并确认")
    for job_name in jobs:
        if job_name not in confirmed_modes:
            raise ValueError(f"{job_name} 缺少已确认的发布方式，请重新进行发布前检查并确认")
        if confirmed_modes[job_name] != current_modes.get(job_name):
            raise ValueError(f"{job_name} 发布方式已变化（已确认 {confirmed_modes[job_name]}，当前 {current_modes.get(job_name) or '无法判断'}），请重新进行发布前检查并确认")
    return {job_name: confirmed_modes[job_name] for job_name in jobs}


def _check_jenkins_job(base_url: str, username: str, password: str, timeout: int, verify_tls: bool, job_name: str, required_parameters: set[str], frontend_mode: str | None = None) -> dict:
    result = {"name": job_name, "target": "jenkins", "ok": True, "checks": []}
    status_code, job_data, message = _jenkins_json(_jenkins_job_info_endpoint(base_url, job_name), base_url, username, password, timeout, verify_tls)
    if status_code == 404:
        result["ok"] = False
        result["checks"].append({"name": "Jenkins Job", "ok": False, "message": "Job 不存在或当前账号无权限访问"})
        return result
    if status_code != 200:
        result["ok"] = False
        result["checks"].append({"name": "Jenkins Job", "ok": False, "message": f"访问失败，HTTP {status_code or '请求异常'}：{message}"})
        return result
    if job_data.get("buildable") is False:
        result["ok"] = False
        result["checks"].append({"name": "Jenkins Job", "ok": False, "message": "Job 当前不可构建"})
    else:
        result["checks"].append({"name": "Jenkins Job", "ok": True, "message": "Job 可访问且可构建"})
    definitions = _jenkins_parameter_definitions(job_data)
    for parameter in sorted(required_parameters):
        ok = parameter in definitions
        result["ok"] = result["ok"] and ok
        result["checks"].append({"name": f"参数 {parameter}", "ok": ok, "message": "已配置" if ok else "缺少该构建参数"})
    if frontend_mode is not None:
        mode_definition = definitions.get("deploy_mode")
        choices = _jenkins_choice_values(mode_definition) if mode_definition else set()
        available_modes = [mode for mode in ("preprod", "build") if mode in choices] if mode_definition else ["legacy"]
        selected_mode = "build" if frontend_mode == "build" else ("preprod" if mode_definition else "legacy")
        result["publish_mode"] = selected_mode
        result["available_publish_modes"] = available_modes
        if mode_definition and "preprod" not in choices:
            reason = "deploy_mode 未提供可识别的 preprod 选项，请检查 Jenkins 参数配置"
        elif selected_mode not in available_modes:
            reason = "该 Job 未配置可选的 build 发布方式" if selected_mode == "build" else "该 Job 不支持所选发布方式"
        elif frontend_mode not in {"auto", selected_mode}:
            reason = f"Job 发布方式已变化：原计划 {frontend_mode}，当前 {selected_mode}"
        else:
            reason = "已配置，按原 Job 逻辑" if selected_mode == "legacy" else f"已配置，发布方式 {selected_mode}"
        ok = not (mode_definition and "preprod" not in choices) and selected_mode in available_modes and frontend_mode in {"auto", selected_mode}
        result["ok"] = result["ok"] and ok
        result["checks"].append({"name": "发布方式", "ok": ok, "message": reason})
    return result


def precheck_release(environment: str, release_type: str, jobs: list[str], build_jobs: set[str] | None = None) -> dict:
    if environment == "prod":
        base_url, username, password, timeout, verify_tls = (
            settings.jenkins_prod_url,
            settings.jenkins_prod_username,
            settings.jenkins_prod_api_token or settings.jenkins_prod_password,
            settings.jenkins_prod_timeout_seconds,
            settings.jenkins_prod_verify_tls,
        )
    else:
        base_url, username, password, timeout, verify_tls = (
            settings.jenkins_pre_url,
            settings.jenkins_pre_username,
            settings.jenkins_pre_api_token or settings.jenkins_pre_password,
            settings.jenkins_pre_timeout_seconds,
            settings.jenkins_pre_verify_tls,
        )
    items = []
    for job_name in jobs:
        if environment == "prod" and release_type == "backend" and job_name != "mall-back":
            item = {"name": job_name, "target": "k8s/swr", "ok": True, "checks": []}
            try:
                k8s_service, _, _, _, _ = _read_prod_deployment(job_name)
                k8s_service.close()
                item["checks"].append({"name": "K8s Deployment", "ok": True, "message": "Deployment 存在"})
            except Exception as exc:
                item["ok"] = False
                item["checks"].append({"name": "K8s Deployment", "ok": False, "message": str(exc)})
            try:
                image = _latest_swr_image(job_name)
                item["checks"].append({"name": "SWR 镜像", "ok": True, "message": image})
            except Exception as exc:
                item["ok"] = False
                item["checks"].append({"name": "SWR 镜像", "ok": False, "message": str(exc)})
            items.append(item)
            continue
        required_parameters = {"branch"}
        if release_type == "backend" and job_name == "mall-back":
            required_parameters.add("env")
        frontend_mode = ("build" if job_name in (build_jobs or set()) else "auto") if environment == "prod" and release_type == "frontend" else None
        items.append(_check_jenkins_job(base_url, username, password, timeout, verify_tls, job_name, required_parameters, frontend_mode))
    return {"ok": all(item["ok"] for item in items), "items": items}


def _trigger_checked_prod_frontend_job(job_name: str, branch: str, publish_mode: str) -> tuple[int, str, str]:
    # Historical queued rows have no recorded mode; preserve their original trigger behavior.
    if publish_mode:
        check = _check_jenkins_job(
            settings.jenkins_prod_url, settings.jenkins_prod_username,
            settings.jenkins_prod_api_token or settings.jenkins_prod_password,
            settings.jenkins_prod_timeout_seconds, settings.jenkins_prod_verify_tls,
            job_name, {"branch"}, publish_mode,
        )
        if not check["ok"]:
            reason = "；".join(row["message"] for row in check["checks"] if not row["ok"])
            raise ValueError(f"触发前 Jenkins 配置检查未通过：{reason}")
    return _trigger_prod_job(job_name, branch, "frontend", publish_mode)


def _latest_swr_image(repository: str) -> str:
    try:
        from huaweicloudsdkcore.auth.credentials import BasicCredentials
        from huaweicloudsdkswr.v2 import ListRepositoryTagsRequest, SwrClient
        from huaweicloudsdkswr.v2.region.swr_region import SwrRegion
    except ImportError as exc:
        raise RuntimeError("未安装华为云 SWR SDK，请执行 pip install -r requirements.txt") from exc

    credentials = BasicCredentials(settings.huawei_swr_ak, settings.huawei_swr_sk)
    swr_client = SwrClient.new_builder().with_credentials(credentials).with_region(SwrRegion.value_of(settings.huawei_swr_region)).build()
    request = ListRepositoryTagsRequest(namespace=settings.huawei_swr_namespace, repository=repository, order_column="updated_at", order_type="desc")
    response = swr_client.list_repository_tags(request)
    tags = response.body or []
    if not tags:
        raise RuntimeError(f"SWR 仓库 {repository} 没有可用镜像 Tag")
    latest = tags[0]
    tag = getattr(latest, "tag", None) or getattr(latest, "Tag", None)
    if not tag and isinstance(latest, dict):
        tag = latest.get("tag") or latest.get("Tag")
    if not tag:
        raise RuntimeError(f"无法解析 SWR 仓库 {repository} 的最新 Tag")
    return f"{settings.huawei_swr_registry.rstrip('/')}/{settings.huawei_swr_namespace}/{repository}:{tag}"


def _read_prod_deployment(name: str):
    service = K8sService("prod")
    try:
        apps = service.apps_api()
        deployment = apps.read_namespaced_deployment(name=name, namespace=settings.k8s_prod_namespace, _request_timeout=30)
        containers = deployment.spec.template.spec.containers or []
        if not containers:
            raise RuntimeError(f"Deployment {name} 没有可发布的容器")
        container = containers[0]
        return service, apps, deployment, container.name, container.image
    except Exception:
        service.close()
        raise


def _update_prod_image(apps, deployment_name: str, container_name: str, target_image: str):
    body = {"spec": {"template": {"spec": {"containers": [{"name": container_name, "image": target_image}]}}}}
    return apps.patch_namespaced_deployment(name=deployment_name, namespace=settings.k8s_prod_namespace, body=body, _request_timeout=30)


def _prod_rollout_state(deployment) -> dict[str, int | bool]:
    desired = deployment.spec.replicas if deployment.spec.replicas is not None else 1
    status = deployment.status
    observed_generation = status.observed_generation or 0
    generation = deployment.metadata.generation or 0
    updated = status.updated_replicas or 0
    ready = status.ready_replicas or 0
    available = status.available_replicas or 0
    replicas = status.replicas or 0
    unavailable = status.unavailable_replicas or 0
    complete = (
        observed_generation >= generation
        and updated == desired
        and ready == desired
        and available == desired
        and replicas == desired
        and unavailable == 0
    )
    return {
        "desired": desired,
        "updated": updated,
        "ready": ready,
        "available": available,
        "replicas": replicas,
        "unavailable": unavailable,
        "complete": complete,
    }


def _format_prod_rollout_state(state: dict[str, int | bool]) -> str:
    return (
        f"更新副本 {state['updated']}/{state['desired']}，"
        f"就绪副本 {state['ready']}/{state['desired']}，"
        f"可用副本 {state['available']}/{state['desired']}，"
        f"当前副本 {state['replicas']}，不可用 {state['unavailable']}"
    )


def _deployment_container_image(deployment, container_name: str) -> str:
    containers = deployment.spec.template.spec.containers or []
    container = next((item for item in containers if item.name == container_name), None)
    if not container:
        raise RuntimeError(f"Deployment 缺少容器 {container_name}")
    return container.image or ""


def _prod_rollout_pods_ready(core, deployment, container_name: str, target_image: str) -> tuple[bool, str, int, int]:
    selector = deployment_label_selector(deployment.spec.selector)
    pods = core.list_namespaced_pod(namespace=settings.k8s_prod_namespace, label_selector=selector, _request_timeout=30).items
    active_pods = [pod for pod in pods if not pod.metadata.deletion_timestamp]
    desired = deployment.spec.replicas if deployment.spec.replicas is not None else 1
    ready_pods = 0
    mismatched_images = 0
    for pod in active_pods:
        statuses = pod.status.container_statuses or []
        container_status = next((status for status in statuses if status.name == container_name), None)
        ready_pods += int(bool(container_status and container_status.ready))
        pod_containers = pod.spec.containers or []
        pod_container = next((item for item in pod_containers if item.name == container_name), None)
        mismatched_images += int(not pod_container or pod_container.image != target_image)
    if len(active_pods) != desired or ready_pods != desired or mismatched_images:
        detail = f"Pod 就绪 {ready_pods}/{len(active_pods)}，目标 {desired}"
        if mismatched_images:
            detail = f"{detail}；镜像不一致 {mismatched_images} 个"
        return False, detail, len(active_pods), ready_pods
    return True, f"Pod 就绪 {ready_pods}/{len(active_pods)}", len(active_pods), ready_pods


def _wait_prod_rollout(apps, core, deployment_name: str, container_name: str, target_image: str, expected_generation: int) -> dict[str, int | bool | str]:
    deadline = time.monotonic() + settings.k8s_prod_rollout_timeout_seconds
    last_state = None
    pod_detail = ""
    last_query_error = ""
    while time.monotonic() < deadline:
        try:
            deployment = apps.read_namespaced_deployment(name=deployment_name, namespace=settings.k8s_prod_namespace, _request_timeout=30)
        except Exception as exc:
            last_query_error = f"Kubernetes 查询失败：{exc}"
            time.sleep(5)
            continue
        generation = deployment.metadata.generation or 0
        if expected_generation and generation > expected_generation:
            raise RuntimeError(f"Deployment 已被后续更新覆盖：本次 generation {expected_generation}，当前 generation {generation}")
        if expected_generation and generation == expected_generation and _deployment_container_image(deployment, container_name) != target_image:
            raise RuntimeError("Deployment 当前镜像与本次目标镜像不一致")
        last_state = _prod_rollout_state(deployment)
        if last_state["complete"]:
            try:
                pods_ready, pod_detail, pod_count, ready_pods = _prod_rollout_pods_ready(core, deployment, container_name, target_image)
            except Exception as exc:
                last_query_error = f"Pod 查询失败：{exc}"
                pods_ready = False
            if pods_ready:
                return {**last_state, "pod_count": pod_count, "ready_pods": ready_pods, "pod_detail": pod_detail}
        time.sleep(5)
    detail = _format_prod_rollout_state(last_state) if last_state else "未获取到 Deployment 状态"
    if pod_detail:
        detail = f"{detail}；{pod_detail}"
    if last_query_error:
        detail = f"{detail}；{last_query_error}"
    raise RuntimeError(f"Deployment {deployment_name} 在 {settings.k8s_prod_rollout_timeout_seconds} 秒内未完成滚动发布（{detail}）")


def _run_pre_release(batch_id: int) -> None:
    db, batch = SessionLocal(), None
    try:
        batch = db.query(ReleaseBatch).filter(ReleaseBatch.id == batch_id).first()
        if not batch:
            return
        batch.status, batch.started_at = "running", beijing_now()
        _write_log(db, batch, f"开始预发{batch.release_type}发布，共 {batch.total_count} 个 Job，间隔 {batch.interval_seconds} 秒")
        db.commit()
        items = db.query(ReleaseItem).filter(ReleaseItem.release_batch_id == batch.id).order_by(ReleaseItem.sequence.asc()).all()
        for index, item in enumerate(items):
            item.status = "triggering"
            _write_log(db, batch, "开始触发 Jenkins 构建", item=item)
            db.commit()
            status_code, queue_url, message = _trigger_job(item.job_name, batch.branch, batch.release_type)
            item.http_status, item.jenkins_queue_url, item.response_message = status_code or None, queue_url, message[:4000]
            item.jenkins_queue_id = _extract_queue_id(queue_url)
            item.triggered_at = beijing_now()
            if status_code in {200, 201}:
                item.status = "triggered"
                _write_log(db, batch, f"触发成功，HTTP {status_code}", item=item)
            else:
                item.status = "failed"
                item.finished_at = beijing_now()
                batch.failure_count += 1
                _write_log(db, batch, f"触发失败，HTTP {status_code or '请求异常'}：{message}", "ERROR", item)
            db.commit()
            if index < len(items) - 1 and batch.interval_seconds:
                time.sleep(batch.interval_seconds)
        _recalculate_batch_status(db, batch)
        if batch.status == "running":
            _write_log(db, batch, f"触发阶段完成：已触发 {batch.total_count - batch.failure_count}，触发失败 {batch.failure_count}；等待 Jenkins 构建结果")
        else:
            _write_log(db, batch, f"触发阶段完成：已触发 {batch.total_count - batch.failure_count}，触发失败 {batch.failure_count}")
        db.commit()
    except Exception as exc:
        logger.exception("Pre release batch=%s failed", batch_id)
        if batch:
            batch.status, batch.finished_at = "failed", beijing_now()
            _write_log(db, batch, f"批次执行异常：{exc}", "ERROR")
            db.commit()
    finally:
        db.close()


def _run_prod_release(batch_id: int) -> None:
    db, batch = SessionLocal(), None
    try:
        batch = db.query(ReleaseBatch).filter(ReleaseBatch.id == batch_id).first()
        if not batch:
            return
        if batch.status == "stopping":
            _recalculate_batch_status(db, batch)
            db.commit()
            return
        if batch.status != "queued":
            return
        batch.status, batch.started_at = "running", beijing_now()
        _write_log(db, batch, f"开始生产{batch.release_type}发布，共 {batch.total_count} 个服务，间隔 {batch.interval_seconds} 秒")
        db.commit()
        items = db.query(ReleaseItem).filter(ReleaseItem.release_batch_id == batch.id).order_by(ReleaseItem.sequence.asc()).all()
        pending_rollouts = []
        for index, item in enumerate(items):
            if _prod_stop_requested(db, batch):
                _write_log(db, batch, "停止请求已生效，不再下发后续服务")
                db.commit()
                break
            item.status = "triggering"
            _write_log(db, batch, "开始处理发布项", item=item)
            db.commit()
            k8s_service = None
            try:
                if batch.release_type == "frontend":
                    item.deploy_mode = "jenkins"
                    mode_label = item.frontend_publish_mode or "历史方式未记录"
                    _write_log(db, batch, f"准备触发生产前端 Jenkins：方式 {mode_label}，分支 {batch.branch}", item=item)
                    status_code, queue_url, message = _trigger_checked_prod_frontend_job(item.job_name, batch.branch, item.frontend_publish_mode)
                    item.http_status, item.jenkins_queue_url, item.response_message = status_code or None, queue_url, message[:4000]
                    item.jenkins_queue_id = _extract_queue_id(queue_url)
                    item.status = "triggered" if status_code in {200, 201} else "failed"
                    item.triggered_at = beijing_now()
                    if item.status == "triggered":
                        _write_log(db, batch, f"生产 Jenkins 已接收构建请求，HTTP {status_code}", item=item)
                    else:
                        item.finished_at = beijing_now()
                        batch.failure_count += 1
                        _write_log(db, batch, f"生产 Jenkins 触发失败，HTTP {status_code or '请求异常'}：{message}", "ERROR", item)
                else:
                    k8s_service, apps, _, container_name, previous_image = _read_prod_deployment(item.job_name)
                    item.namespace = settings.k8s_prod_namespace
                    item.container_name = container_name
                    item.previous_image = previous_image or ""
                    if item.job_name == "mall-back":
                        item.deploy_mode = "jenkins"
                        _write_log(db, batch, f"已备份当前镜像：{previous_image}；mall-back 按规则转生产 Jenkins 发布", item=item)
                        status_code, queue_url, message = _trigger_prod_job(item.job_name, batch.branch, "backend")
                        item.http_status, item.jenkins_queue_url, item.response_message = status_code or None, queue_url, message[:4000]
                        item.jenkins_queue_id = _extract_queue_id(queue_url)
                        item.status = "triggered" if status_code in {200, 201} else "failed"
                        item.triggered_at = beijing_now()
                        if item.status == "triggered":
                            _write_log(db, batch, f"生产 Jenkins 已接收 mall-back 构建请求，HTTP {status_code}", item=item)
                        else:
                            item.finished_at = beijing_now()
                            batch.failure_count += 1
                            _write_log(db, batch, f"mall-back Jenkins 触发失败，HTTP {status_code or '请求异常'}：{message}", "ERROR", item)
                    else:
                        item.deploy_mode = "k8s"
                        target_image = _latest_swr_image(item.job_name)
                        item.target_image = target_image
                        _write_log(db, batch, f"已备份镜像 {previous_image}，目标镜像 {target_image}", item=item)
                        db.commit()
                        patched_deployment = _update_prod_image(apps, item.job_name, container_name, target_image)
                        item.status, item.rollout_status = "rolling", "rolling"
                        _write_log(db, batch, "Deployment 镜像已更新，继续按间隔下发后续服务；全部下发后统一检查滚动发布结果", item=item)
                        db.commit()
                        pending_rollouts.append((item, patched_deployment.metadata.generation or 0, target_image))
            except Exception as exc:
                logger.exception("Production release batch=%s job=%s failed", batch.id, item.job_name)
                item.status, item.rollout_status, item.response_message, item.finished_at = "failed", "failed", str(exc)[:4000], beijing_now()
                batch.failure_count += 1
                _write_log(db, batch, f"发布失败：{exc}", "ERROR", item)
            finally:
                if k8s_service:
                    k8s_service.close()
            db.commit()
            if index < len(items) - 1 and batch.interval_seconds:
                if _wait_prod_interval_or_stop(db, batch, batch.interval_seconds):
                    _write_log(db, batch, "停止请求已生效，不再下发后续服务")
                    db.commit()
                    break

        if pending_rollouts:
            _write_log(db, batch, f"镜像下发阶段完成，开始检查 {len(pending_rollouts)} 个 Kubernetes 服务的滚动发布结果")
            db.commit()
        for item, expected_generation, target_image in pending_rollouts:
            k8s_service = None
            try:
                k8s_service, apps, _, container_name, _ = _read_prod_deployment(item.job_name)
                rollout_state = _wait_prod_rollout(apps, k8s_service.core_api(), item.job_name, container_name, target_image, expected_generation)
                completion_message = f"Kubernetes 滚动发布完成（{_format_prod_rollout_state(rollout_state)}；{rollout_state['pod_detail']}）"
                item.rollout_status, item.status, item.response_message = "success", "success", completion_message
                item.triggered_at = item.finished_at = beijing_now()
                batch.success_count += 1
                _write_log(db, batch, completion_message, item=item)
            except Exception as exc:
                logger.exception("Production rollout check batch=%s job=%s failed", batch.id, item.job_name)
                item.status, item.rollout_status, item.response_message, item.finished_at = "failed", "failed", str(exc)[:4000], beijing_now()
                batch.failure_count += 1
                _write_log(db, batch, f"滚动发布失败：{exc}", "ERROR", item)
            finally:
                if k8s_service:
                    k8s_service.close()
            db.commit()
        _recalculate_batch_status(db, batch)
        if batch.status == "running":
            batch.status = "running"
            _write_log(db, batch, f"生产触发阶段完成：成功 {batch.success_count}，失败 {batch.failure_count}；等待 Jenkins 构建结果")
        else:
            _write_log(db, batch, f"生产发布批次完成：成功 {batch.success_count}，失败 {batch.failure_count}")
        db.commit()
    except Exception as exc:
        logger.exception("Production release batch=%s failed", batch_id)
        if batch:
            batch.status, batch.finished_at = "failed", beijing_now()
            _write_log(db, batch, f"批次执行异常：{exc}", "ERROR")
            db.commit()
    finally:
        db.close()
