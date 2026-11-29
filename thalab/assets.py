from pathlib import Path

from streamlit import runtime


STATIC_DIR = Path(__file__).resolve().parents[1] / "static"


def image_url(path: Path, mime_type: str) -> str:
    """Register a bundled illustration for this render, like a native Streamlit image."""
    media = runtime.get_instance().media_file_mgr
    url = media.add(path.read_bytes(), mime_type, f"thalab-image:{path.name}")
    # HTML, Markdown and CSS resolve relative URLs inside the Cloud app's proxy path.
    return url.removeprefix("/")
