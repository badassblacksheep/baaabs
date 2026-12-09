# BAAABS website

[![Publish BAAABS](https://github.com/badassblacksheep/baaabs/actions/workflows/deploy-pages.yml/badge.svg?branch=main)](https://github.com/badassblacksheep/baaabs/actions/workflows/deploy-pages.yml)

This repository runs [baaabs.org](https://baaabs.org/), a static site built with HTML, CSS and browser JavaScript. The site includes an interactive 3D workshop and a driving simulator. Node.js and Python generate pages and model assets.

## Preview locally

From the repository root, run:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory site
```

Open <http://127.0.0.1:8000/>. The checked-in pages and assets can be served directly. The Pages build supplies the detailed model downloads.

## Edit and check

Page sources live in [site/](site/). Start with the [asset directory](site/assets/README.md) for media and models. To change the main navigation, edit [navigation.json](site/assets/navigation.json), then regenerate the affected pages from the repository root:

```sh
node tools/sync-site-config.mjs --write
node tools/sync-site-config.mjs --check
```

Commit the source and generated HTML together. Generators live in [tools/](tools/) and tests in [tests/](tests/). See [AGENTS.md](AGENTS.md) for contributor conventions and model rebuild instructions.

## Deployment

Pushes to `main` run the [Publish BAAABS workflow](.github/workflows/deploy-pages.yml). It checks generated pages, builds or restores the 3D assets, runs model checks, and publishes the staged site to GitHub Pages. A manual run with `force_model_rebuild` rebuilds the model assets.

## Related documentation

- [Patch checkout](STRIPE_CHECKOUT.md) and [fulfillment integration](integrations/stripe-fulfillment/README.md)
- [BAAABS project documentation](docs/project/README.md)
- [Black Sheep Zone](https://github.com/badassblacksheep/blacksheepzone) — the Seattle support camp for BAAABS, with the camp formation guide and Seattle community plan.
