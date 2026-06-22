#!/usr/bin/env python3
"""
Email agent -- sends the final proposal documents to a specified address.

Transport:
  mcp     -> a configurable MCP email server (env EMAIL_MCP_CMD, e.g. an SMTP/Gmail MCP),
             called via langchain-mcp-adapters. Tool/arg names vary by server, so the call
             is best-effort and falls back to the outbox on any error.
  outbox  -> offline demo mode (default when no MCP configured): writes the message + copies
             attachments to data/outbox/ so the flow is fully demonstrable without credentials.

  python3 agents/email_agent.py --to demo@example.com --notice EFSC-RFP-008
"""
from __future__ import annotations
import os, sys, json, shutil, argparse, asyncio
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTBOX = ROOT / "data" / "outbox"
sys.path.insert(0, str(ROOT / "server"))
try:
    from events import emit
except Exception:
    def emit(*a, **k):
        return None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EmailAgent:
    def __init__(self, transport: str = "auto"):
        # auto: use MCP if EMAIL_MCP_CMD is set, else offline outbox
        if transport == "auto":
            transport = "mcp" if os.environ.get("EMAIL_MCP_CMD") else "outbox"
        self.transport = transport

    def send(self, to: str, subject: str, body: str, attachments: list[str]) -> dict:
        attach = [a for a in attachments if a and Path(a).exists()]
        emit("Email Agent", "tool", f"send via {self.transport} → {to} ({len(attach)} attachment(s))")
        if self.transport == "mcp":
            try:
                return self._send_mcp(to, subject, body, attach)
            except Exception as e:
                emit("Email Agent", "error", f"MCP send failed ({e}); falling back to outbox")
                self.transport = "outbox"
        return self._send_outbox(to, subject, body, attach)

    def _send_outbox(self, to, subject, body, attach) -> dict:
        OUTBOX.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        folder = OUTBOX / f"{stamp}_{to.replace('@', '_at_')}"
        folder.mkdir(parents=True, exist_ok=True)
        saved = []
        for a in attach:
            dst = folder / Path(a).name
            shutil.copy(a, dst)
            saved.append(dst.name)
        msg = {"to": to, "subject": subject, "body": body, "attachments": saved, "sent_at": _now(),
               "transport": "outbox"}
        (folder / "message.json").write_text(json.dumps(msg, indent=2))
        emit("Email Agent", "info", f"queued to outbox: {folder.name}")
        return {"status": "sent", "transport": "outbox", "to": to, "attachments": saved,
                "location": str(folder)}

    def _send_mcp(self, to, subject, body, attach) -> dict:
        """Best-effort send through an MCP email server. Server tool/arg names vary."""
        from langchain_mcp_adapters.client import MultiServerMCPClient
        cmd = os.environ["EMAIL_MCP_CMD"].split()
        client = MultiServerMCPClient({
            "email": {"command": cmd[0], "args": cmd[1:], "transport": "stdio"}
        })

        async def _run():
            tools = await client.get_tools()
            send_tool = next((t for t in tools if "send" in t.name.lower()), None)
            if send_tool is None:
                raise RuntimeError("no send-capable tool on the email MCP server")
            args = {"to": to, "subject": subject, "body": body, "attachments": attach}
            return await send_tool.ainvoke(args)

        result = asyncio.run(_run())
        emit("Email Agent", "info", "sent via MCP email server")
        return {"status": "sent", "transport": "mcp", "to": to,
                "attachments": [Path(a).name for a in attach], "result": str(result)[:300]}


def artifacts_for(notice_id: str) -> list[str]:
    out = []
    docx = ROOT / "data" / "exports" / f"{notice_id}_proposal.docx"
    xlsx = ROOT / "data" / "price" / f"{notice_id}_price_volume.xlsx"
    for p in (docx, xlsx):
        if p.exists():
            out.append(str(p))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", required=True)
    ap.add_argument("--notice", required=True)
    ap.add_argument("--transport", default="auto", choices=["auto", "mcp", "outbox"])
    args = ap.parse_args()
    atts = artifacts_for(args.notice)
    res = EmailAgent(args.transport).send(
        to=args.to,
        subject=f"CaptureFlow proposal package — {args.notice}",
        body=f"Attached are the proposal documents for {args.notice}.",
        attachments=atts)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
