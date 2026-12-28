"""Build the heiST documentation without importing the application."""
import os
from pathlib import Path
import tomllib

ROOT = Path(__file__).resolve().parents[1]
project = "heiST"
author = "heiST maintainers"
release = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]

extensions = ["myst_parser", "sphinxcontrib.mermaid"]
root_doc = "index"
# The Markdown README serves as the repository entry point on GitHub.
exclude_patterns = ["README.md"]
myst_heading_anchors = 4
myst_fence_as_directive = ["mermaid"]

html_theme = "sphinx_book_theme"
html_title = "heiST documentation"
html_baseurl = os.environ.get("READTHEDOCS_CANONICAL_URL", "")
logo_assets = "../frontend/public/assets/logo"
html_favicon = f"{logo_assets}/icon_dark.svg"
html_theme_options = {
    "logo": {
        "image_light": f"{logo_assets}/icon_light.svg",
        "image_dark": f"{logo_assets}/icon_dark.svg",
    },
    "repository_url": "https://github.com/EMCL-Research-ITSecLab/heiST",
    "repository_branch": os.environ.get("READTHEDOCS_GIT_IDENTIFIER", "dev"),
    "path_to_docs": "docs",
    "use_repository_button": True,
    "use_download_button": False,
    "show_navbar_depth": 1,
}
