from __future__ import annotations

import html
import re
import smtplib
from email.message import EmailMessage

from .config import EmailConfig


def markdown_to_simple_html(md_text: str) -> str:
    """Convert basic Markdown (headings, blockquotes, bold, bullets, paragraphs) into clean mobile HTML."""
    lines = md_text.splitlines()
    blocks: list[str] = []

    for raw in lines:
        line = raw.strip()
        if not line:
            continue

        escaped = html.escape(line)
        escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)

        if line.startswith("### "):
            blocks.append(
                f'<h3 style="margin:22px 0 10px;font-size:18px;color:#111827;border-left:4px solid #e11d48;padding-left:10px;">'
                f"{escaped[4:]}</h3>"
            )
        elif line.startswith("## ") or line.startswith("# "):
            content = escaped.lstrip("#").strip()
            blocks.append(f'<h2 style="margin:20px 0 12px;font-size:21px;color:#111827;">{content}</h2>')
        elif line.startswith("> "):
            blocks.append(
                f'<blockquote style="margin:14px 0;padding:10px 14px;background:#f8fafc;'
                f'border-left:3px solid #64748b;color:#334155;font-size:15px;">{escaped[2:]}</blockquote>'
            )
        elif line.startswith("---"):
            blocks.append('<hr style="border:none;border-top:1px solid #e5e7eb;margin:18px 0;" />')
        elif line.startswith("- "):
            blocks.append(f'<p style="margin:6px 0 6px 12px;line-height:1.75;font-size:16px;color:#1f2937;">• {escaped[2:]}</p>')
        else:
            blocks.append(f'<p style="margin:10px 0;line-height:1.8;font-size:16px;color:#1f2937;">{escaped}</p>')

    return "\n".join(blocks)


def build_email_message(
    cfg: EmailConfig,
    *,
    subject: str,
    plain_text: str,
    html_body: str,
    attachment_filename: str | None = None,
    attachment_content: str | None = None,
) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg.username
    msg["To"] = cfg.to_addr
    msg.set_content(plain_text, subtype="plain", charset="utf-8")
    msg.add_alternative(html_body, subtype="html", charset="utf-8")

    if attachment_filename and attachment_content is not None:
        msg.add_attachment(
            attachment_content.encode("utf-8"),
            maintype="text",
            subtype="markdown",
            filename=attachment_filename,
        )
    return msg


def render_article_email(
    *,
    badge: str,
    title: str,
    alt_titles: list[str],
    body_markdown: str,
    source_urls: list[str],
    provider_label: str,
) -> tuple[str, str]:
    alt_block_plain = "\n".join(f"  {i}. {t}" for i, t in enumerate(alt_titles, 1))
    src_block_plain = "\n".join(f"  - {u}" for u in source_urls)

    plain = (
        f"【主标题】{title}\n\n"
        + (f"【备选标题】\n{alt_block_plain}\n\n" if alt_titles else "")
        + "================ 正文可直接复制 ================\n\n"
        + f"{body_markdown}\n\n"
        + "================================================\n"
        + (f"参考信源：\n{src_block_plain}\n" if source_urls else "")
        + f"生成通道：{provider_label}\n"
    )

    alt_html = ""
    if alt_titles:
        items = "".join(f"<li style='margin:4px 0;'>{html.escape(t)}</li>" for t in alt_titles)
        alt_html = (
            '<div style="background:#fff7ed;border:1px solid #fed7aa;border-radius:8px;padding:12px 16px;margin:14px 0;">'
            '<div style="font-weight:700;color:#9a3412;margin-bottom:6px;">备选高点击标题</div>'
            f'<ol style="margin:0;padding-left:18px;color:#7c2d12;font-size:14px;">{items}</ol>'
            "</div>"
        )

    src_html = ""
    if source_urls:
        links = "".join(
            f'<li style="margin:4px 0;"><a href="{html.escape(u)}" style="color:#2563eb;word-break:break-all;">{html.escape(u)}</a></li>'
            for u in source_urls
        )
        src_html = (
            '<div style="margin-top:24px;padding-top:14px;border-top:1px solid #e5e7eb;font-size:13px;color:#6b7280;">'
            "<div><strong>参考信源</strong></div>"
            f'<ul style="margin:6px 0;padding-left:18px;">{links}</ul>'
            f"<div>生成通道：{html.escape(provider_label)}</div>"
            "</div>"
        )

    body_html = markdown_to_simple_html(body_markdown)
    full_html = f"""<!doctype html>
<html lang="zh-CN">
<body style="margin:0;padding:16px;background:#f3f4f6;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Helvetica Neue',sans-serif;">
  <div style="max-width:680px;margin:0 auto;background:#ffffff;border-radius:12px;padding:22px 24px;box-shadow:0 1px 4px rgba(0,0,0,0.06);">
    <div style="display:inline-block;background:#fee2e2;color:#b91c1c;font-size:12px;font-weight:700;padding:3px 10px;border-radius:999px;margin-bottom:10px;">
      {html.escape(badge)}
    </div>
    <h1 style="margin:0 0 12px;font-size:22px;line-height:1.4;color:#111827;">{html.escape(title)}</h1>
    {alt_html}
    <div style="margin-top:14px;">
      {body_html}
    </div>
    {src_html}
  </div>
</body>
</html>"""
    return plain, full_html


def send_gmail(cfg: EmailConfig, msg: EmailMessage) -> None:
    if not cfg.username or not cfg.password or not cfg.to_addr:
        raise RuntimeError("Missing GMAIL_USER / GMAIL_APP_PASSWORD / GMAIL_TO configuration")

    with smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=30) as server:
        server.login(cfg.username, cfg.password)
        server.send_message(msg)
