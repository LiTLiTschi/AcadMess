"""Export the public AcadMess landing page as a static site for Azure Static Web Apps."""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import types
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

# Register lightweight package entries so importing acadmess.api.ui.pages_landing
# does not execute acadmess.api.__init__ (which pulls in the full FastAPI/MCP/DB app).
for pkg_name, pkg_dir in (
    ("acadmess", SRC / "acadmess"),
    ("acadmess.api", SRC / "acadmess" / "api"),
    ("acadmess.api.ui", SRC / "acadmess" / "api" / "ui"),
):
    if pkg_name not in sys.modules:
        mod = types.ModuleType(pkg_name)
        mod.__path__ = [str(pkg_dir)]
        sys.modules[pkg_name] = mod

pages_landing = importlib.import_module("acadmess.api.ui.pages_landing")

STATIC_WEB_APP_CONFIG = {
    "navigationFallback": {
        "rewrite": "/index.html",
    },
    "globalHeaders": {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
    },
}


def fetch_latest_release_assets() -> dict[str, str]:
    """Fetch direct installer URLs from GitHub Releases at build time so buttons never redirect."""
    api_url = "https://api.github.com/repos/VishalDhariwal/AcadMess/releases/latest"
    req = urllib.request.Request(api_url, headers={"Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return {}

    assets = data.get("assets") or []
    result: dict[str, str] = {}
    if data.get("tag_name"):
        result["tag"] = str(data["tag_name"])
    if data.get("html_url"):
        result["html_url"] = str(data["html_url"])

    for asset in assets:
        name = str(asset.get("name") or "").lower()
        url = str(asset.get("browser_download_url") or "")
        if not url:
            continue
        if name.endswith(".dmg") and ("aarch64" in name or "arm64" in name):
            result["mac_arm"] = url
        elif name.endswith(".dmg") and ("x64" in name or "x86_64" in name):
            result["mac_intel"] = url
        elif name.endswith(".exe"):
            result["win_exe"] = url
        elif name.endswith(".zip"):
            result["cli_zip"] = url
    return result


def export_site(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    release_assets = fetch_latest_release_assets()
    html = pages_landing.render_public_landing_html(release_assets=release_assets)
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    (out_dir / "staticwebapp.config.json").write_text(
        json.dumps(STATIC_WEB_APP_CONFIG, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Export AcadMess landing page to static HTML.")
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "dist-site",
        help="Output directory for the static site (default: dist-site)",
    )
    args = parser.parse_args()
    export_site(args.out)
    print(f"Exported static landing site to {args.out}")


if __name__ == "__main__":
    main()
