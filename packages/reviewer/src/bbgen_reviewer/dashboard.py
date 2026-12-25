"""Server-rendered review queue and candidate comparison views."""

import json
from html import escape
from urllib.parse import urlencode

from bbgen_dataset import AssetState

from . import DECISIONS, RUBRIC

REVIEW_VIEWS = ("three-quarter", "front", "right", "back", "left", "top")


def _asset_url(asset):
    return f"/asset/{asset.asset_id}/{asset.version}"


def _artifact_url(asset, name):
    return f"/artifact/{asset.asset_id}/{asset.version}/{name}"


def _wrap(title, content):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} · Blockbench AI</title>
<link rel="stylesheet" href="/style.css"><script src="/review.js" defer></script>
</head><body><header><a href="/">Blockbench AI</a></header><main>
{content}</main></body></html>"""


def _thumb(asset):
    if "renders/three-quarter.png" not in asset.artifacts:
        return ""
    return (
        f'<img loading="lazy" src="{_artifact_url(asset, "renders/three-quarter.png")}" '
        f'alt="Three-quarter preview of {asset.asset_id}">'
    )


def queue_page(assets, state, category, categories, page):
    states = [(item.value, item.value.replace("_", " ").title()) for item in AssetState]
    statuses = "".join(
        f'<option value="{value}" {"selected" if value == state else ""}>{label}</option>'
        for value, label in states
    )
    options = ['<option value="">All categories</option>']
    for item in categories:
        selected = "selected" if item == category else ""
        options.append(
            f'<option value="{escape(item)}" {selected}>{escape(item.replace("_", " ").title())}</option>'
        )
    cards = (
        "".join(
            f'<a class="card" href="{_asset_url(asset)}">{_thumb(asset)}'
            f"<span>{escape(asset.category.replace('_', ' ').title())}</span>"
            f"<strong>{escape(asset.family.removeprefix('factory_').replace('_', ' ').title())}</strong>"
            f"<small>{escape(asset.asset_id)} · v{asset.version}</small></a>"
            for asset in assets
        )
        or "<p>No candidates in this queue.</p>"
    )
    base = {"state": state, "category": category}
    back = (
        f'<a href="/?{escape(urlencode(base | {"page": page - 1}))}">Previous</a>'
        if page > 1
        else ""
    )
    next_page = (
        f'<a href="/?{escape(urlencode(base | {"page": page + 1}))}">Next</a>'
        if len(assets) == 24
        else ""
    )
    return _wrap(
        "Review queue",
        f"""<h1>Review queue</h1>
<form class="filters" method="get" action="/">
<label>Status<select name="state">{statuses}</select></label>
<label>Category<select name="category">{"".join(options)}</select></label>
<button type="submit">Filter</button></form>
<div class="grid">{cards}</div><nav class="pagination">{back}{next_page}</nav>""",
    )


def _previews(asset):
    result = []
    for name in REVIEW_VIEWS:
        filename = f"renders/{name}.png"
        if filename in asset.artifacts:
            label = name.replace("-", " ").title()
            result.append((label, _artifact_url(asset, filename)))
    return result


def _model_panel(store, asset, *, all_views=True):
    prompt = (
        escape(store.read_artifact(asset, "prompt.txt").decode())
        if "prompt.txt" in asset.artifacts
        else "No prompt saved."
    )
    source = (
        escape(store.read_artifact(asset, "model.dsl").decode())
        if "model.dsl" in asset.artifacts
        else "No compiled DSL saved."
    )
    project = (
        f'<p><a href="{_artifact_url(asset, "model.bbmodel")}">Download Blockbench project</a></p>'
        if "model.bbmodel" in asset.artifacts
        else ""
    )
    previews = _previews(asset)
    figures = "".join(
        f'<figure><img src="{url}" alt="{label} view"><figcaption>{label}</figcaption></figure>'
        for label, url in (previews if all_views else previews[:3])
    )
    return f"""<section class="model">
<h2>{escape(asset.family.removeprefix("factory_").replace("_", " ").title())}</h2>
<p class="meta">{escape(asset.category.replace("_", " "))} · {escape(asset.asset_id)} · v{asset.version}</p>
<p>{prompt}</p><div class="views">{figures}</div>
{project}
<details><summary>DSL source</summary><pre>{source}</pre></details></section>"""


def candidate_page(store, asset, candidates, compare, csrf):
    options = ['<option value="">Choose another candidate</option>']
    for item in candidates:
        if item.asset_id != asset.asset_id:
            value = f"{item.asset_id}/{item.version}"
            selected = (
                "selected"
                if compare
                and (item.asset_id, item.version) == (compare.asset_id, compare.version)
                else ""
            )
            label = f"{item.family.removeprefix('factory_').replace('_', ' ').title()} · {item.asset_id[-7:]}"
            options.append(
                f'<option value="{value}" {selected}>{escape(label)}</option>'
            )
    compare_form = f'<form class="filters" method="get" action="{_asset_url(asset)}"><label>Compare with<select name="compare">{"".join(options)}</select></label><button type="submit">Compare</button></form>'
    panels = _model_panel(store, asset, all_views=compare is None)
    if compare is not None:
        panels += _model_panel(store, compare, all_views=False)
    if asset.state is AssetState.PENDING_REVIEW:
        ratings = "".join(
            f'<label>{escape(label)}<select name="{name}"><option value="">Unrated</option>'
            + "".join(f'<option value="{i}">{i}</option>' for i in range(5))
            + "</select></label>"
            for name, label in RUBRIC.items()
        )
        labels = {"accept": "Accept", "reject": "Reject", "repair": "Request repair"}
        decisions = '<option value="">Choose a decision</option>' + "".join(
            f'<option value="{choice}">{labels[choice]}</option>'
            for choice in DECISIONS
        )
        review = f"""<section class="rubric"><h2>Review</h2>
<p>Score each criterion from 0 (unusable) to 4 (fully met). Accepting requires every rating.
Rejection or repair requires a comment.</p><form method="post" action="/review">
<input name="token" type="hidden" value="{escape(csrf)}">
<input name="asset_id" type="hidden" value="{asset.asset_id}">
<input name="version" type="hidden" value="{asset.version}">
<input name="revision" type="hidden" value="{asset.revision}">
<div class="ratings">{ratings}</div>
<label>Reviewer name<input name="reviewer" maxlength="80" required></label>
<label>Comment<textarea name="comment" maxlength="4000" rows="4"></textarea></label>
<label>Decision<select required name="decision" id="decision">{decisions}</select></label>
<p class="meta">A selects Accept, R selects Reject, and E selects Request repair.</p>
<button type="submit">Save decision</button></form></section>"""
    else:
        content = (
            store.read_artifact(asset, "review.json").decode()
            if "review.json" in asset.artifacts
            else ""
        )
        summary = (
            json.dumps(json.loads(content), indent=2, ensure_ascii=False)
            if content
            else ""
        )
        review = f"<section class='rubric'><h2>{escape(asset.state.replace('_', ' ').title())}</h2><pre>{escape(summary)}</pre></section>"
    return _wrap(
        "Candidate",
        f"""<a href="/">Back to queue</a><h1>Candidate review</h1>
{compare_form}<div class="panels {"comparison" if compare else ""}">{panels}</div>{review}""",
    )
