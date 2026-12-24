# About these docs

These pages are Markdown files in the repository's `docs/` folder. They read on GitHub as they are, and [MkDocs](https://www.mkdocs.org/) with the [Material theme](https://squidfunk.github.io/mkdocs-material/) builds them into this site.

The site's address is [buildforpeople.dev/docs/local-coworker](https://buildforpeople.dev/docs/local-coworker/). GitHub Pages keeps a mirror at [alveeerahman.github.io/local-coworker](https://alveeerahman.github.io/local-coworker/).

## How they are kept accurate

- **Generated where possible.** The [command reference](../reference/commands.md) is read from Local Coworker's own argument parser, the [model catalogue](../reference/model-catalog.md) from `config/models.json`, the [packs](../reference/packs.md) from `config/versions.json` and `config/skills.json`, and [What the machine needs](../dependencies.md) from `config/dependencies.json`. A unit test fails when any of them falls behind its source.
- **One source for shared text.** The release notes, security policy, contributing guide and acknowledgements are pulled in from the files at the repository's root, not copied.
- **Built strictly.** The site is built with `--strict` on every change. A link to a page or heading that does not exist stops the build.
- **Checked against the code.** The pages describe release 1.5.0. Statements about behaviour were checked against the code when they were written; numbers come from measurements on the test host, which the pages name.

## Building the site

From a copy of the repository:

```bash
python3 -m venv .venv-docs
.venv-docs/bin/pip install --require-hashes -r requirements/docs/requirements.txt
python3 -I docs-site/package.py vendor   # the pinned copy of Mermaid, which draws the diagrams
.venv-docs/bin/mkdocs serve          # preview at http://127.0.0.1:8000, rebuilt on every save
.venv-docs/bin/mkdocs build          # the finished site, in site/
```

The build needs Python (CI uses 3.12, the version the lock file is made for) and nothing else on the machine. The dependencies are hash-locked in `requirements/docs/requirements.txt`.

| File | What |
|---|---|
| `mkdocs.yml` | Site settings, theme, and the navigation |
| `docs/` | The pages, `docs/stylesheets/coworker.css` (the Ember colours) and `docs/assets/` (logo) |
| `docs-site/hooks.py` | Turns links to files outside `docs/` (such as `../SECURITY.md`) into links to GitHub, and stops the build on a link to nothing |
| `docs-site/overrides/main.html` | The "Something on this page wrong?" line under each page |
| `scripts/docs-reference.py` | Regenerates the reference pages: `python3 -I scripts/docs-reference.py` |
| `docs-site/package.py` | Fetches the Mermaid copy pinned in `requirements/docs/vendor.json`, and packs the built site as `local-coworker-docs.tar.gz` |

## Hosting the site

The build output in `site/` is a plain static site: HTML, CSS, a little JavaScript and a search index. It can be served from anywhere. Set `SITE_URL` to the address it will live at, so that canonical links, the sitemap and the search index point there:

```bash
SITE_URL=https://docs.example.org/local-coworker/ .venv-docs/bin/mkdocs build
```

=== "GitHub Pages"

    The `docs` workflow builds the site on every change and can publish it to GitHub Pages:

    1. In the repository's **Settings → Pages**, set **Source** to **GitHub Actions**.
    2. In **Settings → Secrets and variables → Actions → Variables**, add `DOCS_PAGES` with the value `true`.
    3. Optionally add `DOCS_SITE_URL`, the address the site will be served from. Without it the site is built for `https://buildforpeople.dev/docs/local-coworker/`, so the Pages copy's canonical links point there.

    The next push to `main` publishes it.

=== "Cloudflare Pages, Netlify and similar"

    Connect the repository and use:

    | Setting | Value |
    |---|---|
    | Build command | `pip install --require-hashes -r requirements/docs/requirements.txt && python3 -I docs-site/package.py vendor && mkdocs build` |
    | Output folder | `site` |
    | Environment | `SITE_URL` set to the site's address; Python 3.12 |

=== "Inside another site"

    Build the site with `SITE_URL` set to the path it will be served under, such as `https://buildforpeople.dev/docs/local-coworker/`, and copy `site/` there. All links in the built site are relative, so it works under any path.

    The `docs` workflow also uploads every build as an artifact named `docs-site`, which a deployment elsewhere can download. Each build packs the whole site as `local-coworker-docs.tar.gz`, with `docs-version.json` beside it naming the commit it was built from, and the GitHub Pages copy carries both at its root.

Scripts, styles and the Mermaid library that draws the diagrams load from the site's own address. Fonts are the reader's own system fonts. The repository link in the header can ask GitHub's API for the star and fork counts, and shows the link without them when it gets no answer.

## Writing a page

- Put it in the right section: **Get started** for the first install, **Guides** for doing one thing, **Concepts** for how and why, **Reference** for facts to look up.
- Add it to `nav` in `mkdocs.yml`. The build warns about a page that is not in the navigation.
- Link to other pages by their file (`../guides/models.md`), not by their URL, so the link works on GitHub and on the site.
- Say what was measured and what was not. A number needs a measurement behind it, and the machine it was measured on.
- Use the house style of the rest of the pages: plain words, short sentences, no promises the code does not keep.
