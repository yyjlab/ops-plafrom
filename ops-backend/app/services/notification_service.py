import base64
from email.message import EmailMessage
import hashlib
import hmac
import json
import logging
import smtplib
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from app.db.session import SessionLocal
from app.services.system_config_service import get_notification_config

logger = logging.getLogger(__name__)


def send_task_failure_notification(data: dict) -> None:
    """Send configured notifications without allowing notification errors to affect tasks."""
    db = SessionLocal()
    try:
        config = get_notification_config(db)
    except Exception:
        logger.exception("Failed to load notification configuration for task id=%s", data["task_id"])
        return
    finally:
        db.close()

    content = _message(data)
    email = config["email"]
    if email["enabled"] and data["recipients"]:
        try:
            _send_email(email, data["recipients"], content)
        except Exception:
            logger.exception("Failed to send task failure email: task_id=%s", data["task_id"])

    dingtalk = config["dingtalk"]
    if dingtalk["enabled"] and dingtalk["webhook"]:
        try:
            _send_dingtalk(dingtalk, content)
        except Exception:
            logger.exception("Failed to send task failure DingTalk notification: task_id=%s", data["task_id"])


def _message(data: dict) -> str:
    return (
        "运维平台定时任务执行失败\n"
        f"任务：{data['task_name']} (#{data['task_id']})\n"
        f"状态：{data['status']}\n"
        f"触发方式：{'手动执行' if data['trigger_type'] == 'manual' else '定时执行'}\n"
        f"结束时间：{data['end_time']}\n"
        "详情：请登录运维平台，在“任务日志”中查看完整错误信息。"
    )


def _send_email(config: dict, recipients: list[str], content: str) -> None:
    if not config["host"] or not config["from_email"]:
        raise ValueError("邮箱通知已启用，但 SMTP 服务器或发件人未配置")
    message = EmailMessage()
    message["Subject"] = "[运维平台] 定时任务执行失败"
    message["From"] = config["from_email"]
    message["To"] = ", ".join(recipients)
    message.set_content(content)
    client_class = smtplib.SMTP_SSL if config["security_mode"] == "ssl" else smtplib.SMTP
    with client_class(config["host"], config["port"], timeout=15) as client:
        if config["security_mode"] == "starttls":
            client.starttls()
        if config["username"]:
            client.login(config["username"], config["password"])
        client.send_message(message, to_addrs=recipients)


def _send_dingtalk(config: dict, content: str) -> None:
    webhook = _signed_webhook(config["webhook"], config["secret"])
    body = json.dumps({"msgtype": "text", "text": {"content": content}}, ensure_ascii=False).encode("utf-8")
    request = Request(webhook, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=15) as response:
        if response.status >= 300:
            raise RuntimeError(f"钉钉接口返回 HTTP {response.status}")
        result = json.loads(response.read().decode("utf-8"))
        if result.get("errcode") not in (0, None):
            raise RuntimeError(f"钉钉接口返回错误：{result.get('errmsg') or result.get('errcode')}")


def _signed_webhook(webhook: str, secret: str) -> str:
    if not secret:
        return webhook
    timestamp = str(int(time.time() * 1000))
    signature = base64.b64encode(hmac.new(secret.encode("utf-8"), f"{timestamp}\n{secret}".encode("utf-8"), hashlib.sha256).digest()).decode("utf-8")
    parts = urlsplit(webhook)
    query = parse_qsl(parts.query, keep_blank_values=True) + [("timestamp", timestamp), ("sign", signature)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
