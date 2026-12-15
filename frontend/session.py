"""Per-browser-session identity used for conversation continuity, not authentication."""

from uuid import uuid4


def new_farmer_id() -> str:
    """Return an opaque, unpredictable identifier for one Gradio browser session."""
    return f"frm_{uuid4().hex}"
