"""Email agent (offline outbox mode)."""
import tempfile
from pathlib import Path
from email_agent import EmailAgent


def test_outbox_send_copies_attachments():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "proposal.txt"
        f.write_text("hello")
        res = EmailAgent("outbox").send("demo@example.com", "subject", "body", [str(f)])
        assert res["status"] == "sent"
        assert res["transport"] == "outbox"
        assert "proposal.txt" in res["attachments"]
        assert Path(res["location"]).exists()


def test_missing_attachments_are_skipped():
    res = EmailAgent("outbox").send("x@y.com", "s", "b", ["/does/not/exist.docx"])
    assert res["status"] == "sent"
    assert res["attachments"] == []
