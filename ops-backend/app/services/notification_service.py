import base64
from email.message import EmailMessage
from html import escape
import hashlib
import hmac
import json
import logging
import smtplib
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from app.db.session import SessionLocal
from app.services.system_config_service import get_notification_config, get_slow_query_weekly_report_recipients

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
            _send_email(email, data["recipients"], "[运维平台] 定时任务执行失败", content)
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


def send_slow_query_weekly_report(report: dict) -> bool:
    """Send the project-group backlog summary without exposing SQL text."""
    db = SessionLocal()
    try:
        config = get_notification_config(db)
        recipients = get_slow_query_weekly_report_recipients(db)
    except Exception:
        logger.exception("Failed to load slow-query weekly report notification configuration")
        return False
    finally:
        db.close()

    email = config["email"]
    if not recipients:
        logger.info("Slow-query weekly report skipped: no recipients configured")
        return False
    if not email["enabled"] or not email["host"] or not email["from_email"]:
        logger.warning("Slow-query weekly report skipped: SMTP is not ready")
        return False
    if email["username"] and not email["password"]:
        logger.warning("Slow-query weekly report skipped: SMTP password is missing")
        return False

    subject, content, html_content = _slow_query_weekly_report_message(report)
    try:
        _send_email(email, recipients, subject, content, html_content)
        logger.info("Slow-query weekly report sent: recipients=%s groups=%s", len(recipients), len(report["groups"]))
        return True
    except Exception:
        logger.exception("Failed to send slow-query weekly report: groups=%s", len(report["groups"]))
        return False


def _slow_query_weekly_report_message(report: dict) -> tuple[str, str, str]:
    title = "慢 SQL 治理周报"
    governance_url = "https://ops.shunhs.cn/database/slow-queries"
    lines = [
        "慢 SQL 治理周报",
        f"统计窗口：{report['window_start']} 至 {report['window_end']}（近 {report['active_days']} 天活跃慢 SQL）",
        f"待认领：{report['summary']['pending']} 类；治理中：{report['summary']['processing']} 类；未分配项目组：{report['summary']['unassigned_group_count']} 类",
        "",
        "项目组处理分布：",
    ]
    html_rows = []
    for item in report["groups"]:
        lines.append(
            f"- {item['project_group']}：待认领 {item['pending']}，治理中 {item['processing']}，"
            f"已解决 {item['resolved']}，已忽略 {item['ignored']}，累计耗时 {item['total_query_time_label']}"
        )
        html_rows.append(
            "<tr>"
            f"<td>{escape(item['project_group'])}</td><td>{item['total']}</td>"
            f"<td>{item['pending']}</td><td>{item['processing']}</td>"
            f"<td>{item['resolved']}</td><td>{item['ignored']}</td>"
            f"<td>{escape(item['total_query_time_label'])}</td>"
            "</tr>"
        )
    lines.extend([
        "",
        "本周报汇总生产环境近 30 天仍活跃的慢 SQL 治理情况。请各项目组及时认领待处理 SQL，安排排查与整改；"
        "已完成优化的 SQL 请在治理详情中更新处理状态和说明，便于持续跟踪治理效果。",
        f"运维平台链接：{governance_url}",
        "感谢大家支持与配合。",
    ])
    html_content = (
        "<html><body style=\"color:#253858;font-family:Arial,sans-serif;line-height:1.6\">"
        "<h2 style=\"margin:0 0 8px\">慢 SQL 治理周报</h2>"
        f"<p>统计窗口：{escape(report['window_start'])} 至 {escape(report['window_end'])}（近 {report['active_days']} 天活跃慢 SQL）</p>"
        f"<p><strong>待认领 {report['summary']['pending']}</strong> 类；治理中 {report['summary']['processing']} 类；"
        f"未分配项目组 {report['summary']['unassigned_group_count']} 类。</p>"
        "<table cellpadding=\"8\" cellspacing=\"0\" style=\"border-collapse:collapse;border:1px solid #dfe6f1\">"
        "<thead><tr style=\"background:#f5f8fc\"><th>项目组</th><th>涉及 SQL</th><th>待认领</th>"
        "<th>治理中</th><th>已解决</th><th>已忽略</th><th>慢 SQL 累计耗时</th></tr></thead>"
        f"<tbody>{''.join(html_rows)}</tbody></table>"
        "<p>本周报汇总生产环境近 30 天仍活跃的慢 SQL 治理情况。请各项目组及时认领待处理 SQL，安排排查与整改；"
        "已完成优化的 SQL 请在治理详情中更新处理状态和说明，便于持续跟踪治理效果。<br>"
        f"运维平台链接：<a href=\"{governance_url}\">{governance_url}</a><br>"
        "感谢大家支持与配合。</p>"
        "</body></html>"
    )
    return title, "\n".join(lines), html_content


def _send_email(config: dict, recipients: list[str], subject: str, content: str, html_content: str = "") -> None:
    if not config["host"] or not config["from_email"]:
        raise ValueError("邮箱通知已启用，但 SMTP 服务器或发件人未配置")
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config["from_email"]
    message["To"] = ", ".join(recipients)
    message.set_content(content)
    if html_content:
        message.add_alternative(html_content, subtype="html")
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
