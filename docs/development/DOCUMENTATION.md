# Build and publish the documentation

The site uses Sphinx, the Read the Docs theme, and MyST to render the existing
Markdown guides. Features and runbooks share the same source files in Git and on
the site. Add new pages to the appropriate section in `docs/index.rst` so they
appear in the sidebar and search.

## Build a local copy

From the repository root, use Python 3.12.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r docs/requirements.txt
make docs
python -m http.server 8000 --bind 127.0.0.1 --directory build/docs
```

Open [the local documentation preview](http://127.0.0.1:8000). The build fails
on Sphinx warnings, including unresolved internal references. Keep relative
links to pages inside `docs/`. For code, screenshots, and other resources
outside the documentation tree, link to the repository or embed an individual
approved image. Use synthetic data for screenshots and examples.

## Connect Read the Docs

Import the `EMCL-Research-ITSecLab/heiST` repository in your Read the Docs
organization and use `dev` as the default branch if the site should track
development. The root `.readthedocs.yaml` selects the builder and dependencies.
Enable tagged versions separately when they should have their own published
documentation. Use the build details in Read the Docs to verify the URL and
published revision. [Read the Docs Sphinx setup](https://docs.readthedocs.com/platform/stable/intro/sphinx.html)

GitHub Actions also builds the same sources and attaches the site as an artifact.
The preview artifact is useful when reviewing a change before a hosted version
updates.
