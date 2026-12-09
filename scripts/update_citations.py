"""Refresh the site's Google Scholar cache via the SerpApi Author API."""
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

DATA = Path(__file__).resolve().parents[1] / "data"


def fetch_profile(author, key):
    articles = []
    metrics = {}
    start = 0
    while True:
        query = urlencode(dict(engine="google_scholar_author", author_id=author,
                               hl="en", num=100, start=start, api_key=key))
        try:
            with urlopen("https://serpapi.com/search.json?" + query, timeout=40) as response:
                page = json.load(response)
        except (OSError, ValueError):
            raise SystemExit("SerpApi request failed. Check the secret and API quota.") from None
        if not isinstance(page, dict) or page.get("search_metadata", {}).get("status") != "Success":
            raise SystemExit("SerpApi returned an unsuccessful response.")
        if start == 0:
            for row in page.get("cited_by", {}).get("table", []):
                for name, values in row.items():
                    metrics[name] = count(values.get("all"))
        batch = page.get("articles")
        if not isinstance(batch, list):
            raise SystemExit("The Scholar response is missing its articles list.")
        articles.extend(batch)
        next_page = page.get("serpapi_pagination", {}).get("next")
        if not next_page:
            return metrics, articles
        offsets = parse_qs(urlsplit(next_page).query).get("start", [])
        if len(offsets) != 1 or not offsets[0].isdigit() or int(offsets[0]) <= start:
            raise SystemExit("Unexpected Scholar pagination.")
        start = int(offsets[0])


def count(value):
    return value if type(value) is int and value >= 0 else None


def title_key(title):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", title).casefold())


def build_cache(config, metrics, articles):
    names = ("citations", "h_index", "i10_index")
    summary = {name: metrics.get(name) for name in names}
    if any(value is None for value in summary.values()):
        raise SystemExit("The Scholar response is missing an all-time profile metric.")
    papers = {}
    for key, paper in config["papers"].items():
        citation_id = paper.get("citation_id")
        if citation_id:
            matches = [item for item in articles if item.get("citation_id") == citation_id]
        else:
            title = title_key(paper["title"])
            matches = [item for item in articles if title_key(item.get("title") or "") == title]
        value = count((matches[0].get("cited_by") or {}).get("value")) if len(matches) == 1 else None
        papers[key] = value
        if value is None:
            print(f"No confirmed citation count for {key} ({len(matches)} matching records).")
    return dict(updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                metrics=summary, papers=papers)


def main():
    key = os.environ.get("SERPAPI_API_KEY", "").strip()
    if not key:
        raise SystemExit("Configure the SERPAPI_API_KEY secret before running the update.")
    config = json.loads((DATA / "scholar-papers.json").read_text(encoding="utf-8"))
    cache = build_cache(config, *fetch_profile(config["author_id"], key))
    target = DATA / "citations.json"
    pending = target.with_suffix(".tmp")
    pending.write_text(json.dumps(cache, indent=2) + "\n", encoding="utf-8")
    pending.replace(target)


if __name__ == "__main__":
    main()
