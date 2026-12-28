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

html_theme = "sphinx_rtd_theme"
html_title = "heiST documentation"
html_baseurl = os.environ.get("READTHEDOCS_CANONICAL_URL", "")
html_logo = "../frontend/public/assets/logo/icon_dark.svg"
html_favicon = html_logo
html_theme_options = {"navigation_depth": 2}
html_context = {
    "display_github": True,
    "github_user": "EMCL-Research-ITSecLab",
    "github_repo": "heiST",
    "github_version": os.environ.get("READTHEDOCS_GIT_IDENTIFIER", "dev"),
    "conf_py_path": "/docs/",
}
