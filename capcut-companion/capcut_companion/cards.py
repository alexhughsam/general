"""Riftbound card catalog: fetch, cache, resolve names to images.

Card data comes from Riot's official card gallery (the JSON behind
riftbound.leagueoflegends.com/en-us/card-gallery/ — no auth required). The tool
caches the normalized catalog and downloaded images under the cache dir so repeat
runs are offline-friendly. A user-supplied JSON (--cards-json) takes priority.

Name resolution here is a deterministic catalog lookup: the language work (deciding
which card a spoken phrase refers to) is done by the model in llm.py; this module
only maps the model's chosen card name onto a catalog entry and its image.
"""

from __future__ import annotations

import difflib
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

import requests

GALLERY_PAGE = "https://riftbound.leagueoflegends.com/en-us/card-gallery/"
GALLERY_DATA = "https://riftbound.leagueoflegends.com/_next/data/{build_id}/en-us/card-gallery.json"
_BUILD_ID_RE = re.compile(r"/_next/static/([^/\"]+)/_buildManifest\.js")

CACHE_MAX_AGE_S = 7 * 24 * 3600


@dataclass
class Card:
    name: str
    image_url: str
    card_id: str = ""
    set_label: str = ""
    collector_number: str = ""


class CardCatalog:
    def __init__(self, cards: list[Card], cache_dir: Path):
        self.cards = cards
        self.cache_dir = Path(cache_dir)
        self._by_name = {c.name.casefold(): c for c in cards}

    @property
    def names(self) -> list[str]:
        # Deduplicated (multiple printings share a name), stable order.
        seen, out = set(), []
        for c in self.cards:
            key = c.name.casefold()
            if key not in seen:
                seen.add(key)
                out.append(c.name)
        return out

    def resolve(self, name: str) -> Card | None:
        """Exact (case-insensitive) match first, then a conservative fuzzy match.

        The model chooses names from the list we gave it, so exact matches are the
        norm; fuzzy matching only absorbs punctuation/spacing drift, never guesses
        between different cards (that ambiguity is the model's to flag).
        """
        card = self._by_name.get(name.casefold())
        if card:
            return card
        matches = difflib.get_close_matches(name.casefold(), list(self._by_name), n=2, cutoff=0.9)
        if len(matches) == 1:
            return self._by_name[matches[0]]
        return None

    def image_path(self, card: Card, session: requests.Session | None = None) -> Path:
        """Download (or reuse cached) card image; returns the local file path."""
        images_dir = self.cache_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", card.name.casefold()).strip("-")
        suffix = Path(card.image_url.split("?")[0]).suffix or ".png"
        path = images_dir / f"{slug}{suffix}"
        if path.exists() and path.stat().st_size > 0:
            return path
        sess = session or requests
        resp = sess.get(card.image_url, timeout=30)
        resp.raise_for_status()
        path.write_bytes(resp.content)
        return path


def _extract_cards(node) -> list[dict]:
    """Walk the gallery JSON for card-shaped objects, resilient to page layout changes."""
    found = []
    if isinstance(node, dict):
        if "name" in node and isinstance(node.get("cardImage"), dict) and node["cardImage"].get("url"):
            found.append(node)
        else:
            for value in node.values():
                found.extend(_extract_cards(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_extract_cards(item))
    return found


def _normalize(raw_cards: list[dict]) -> list[Card]:
    cards = []
    for raw in raw_cards:
        set_info = (raw.get("set") or {}).get("value") or {}
        cards.append(
            Card(
                name=str(raw["name"]).strip(),
                image_url=raw["cardImage"]["url"],
                card_id=str(raw.get("id", "")),
                set_label=str(set_info.get("label", "")),
                collector_number=str(raw.get("collectorNumber", "")),
            )
        )
    return cards


def fetch_catalog_from_riot(session: requests.Session | None = None) -> list[Card]:
    sess = session or requests.Session()
    page = sess.get(GALLERY_PAGE, timeout=30)
    page.raise_for_status()
    match = _BUILD_ID_RE.search(page.text)
    if not match:
        raise RuntimeError(
            "Could not find the build id on the Riftbound card gallery page — "
            "the site layout may have changed. Use --cards-json as a workaround."
        )
    data = sess.get(GALLERY_DATA.format(build_id=match.group(1)), timeout=30)
    data.raise_for_status()
    raw_cards = _extract_cards(data.json())
    cards = _normalize(raw_cards)
    if not cards:
        raise RuntimeError("Riftbound gallery returned no cards — site layout may have changed.")
    return cards


def _cards_from_user_json(data) -> list[Card]:
    """Accept our normalized cache shape or common community shapes."""
    if isinstance(data, dict):
        data = data.get("cards", [])
    cards = []
    for raw in data:
        name = raw.get("name")
        image = raw.get("image_url") or (raw.get("cardImage") or {}).get("url")
        if not name or not image:
            continue
        cards.append(
            Card(
                name=str(name).strip(),
                image_url=image,
                card_id=str(raw.get("id", "")),
                set_label=str(raw.get("set_label") or raw.get("set", "") or ""),
                collector_number=str(raw.get("collector_number") or raw.get("collectorNumber", "")),
            )
        )
    return cards


def resolve_mentions(mentions, catalog: CardCatalog, session: requests.Session | None = None) -> None:
    """Attach catalog entries and local image paths to the model's card mentions.

    A mention resolves when its card name maps onto exactly one catalog entry AND
    the model was confident. Anything ambiguous is flagged needs_human_pick and is
    NOT placed on the timeline (the spec allows a reported miss, never a guessed
    overlay) — its candidate images are downloaded too so the report can show the
    actual choices.
    """

    def fetch(card: Card) -> str | None:
        try:
            return str(catalog.image_path(card, session=session))
        except Exception as exc:
            print(f"  warning: could not download image for {card.name!r}: {exc}")
            return None

    for mention in mentions:
        card = catalog.resolve(mention.card_name)
        if card is None or mention.confidence == "low" or mention.candidates:
            mention.needs_human_pick = True
        if card is not None:
            mention.resolved_name = card.name
            mention.image_path = fetch(card)
            if mention.image_path is None:
                mention.needs_human_pick = True
        if mention.needs_human_pick:
            for name in [mention.card_name, *mention.candidates]:
                candidate = catalog.resolve(name)
                if candidate and candidate.name not in mention.candidate_images:
                    path = fetch(candidate)
                    if path:
                        mention.candidate_images[candidate.name] = path


def load_catalog(
    cache_dir: Path,
    cards_json: Path | None = None,
    refresh: bool = False,
    session: requests.Session | None = None,
) -> CardCatalog:
    cache_dir = Path(cache_dir)
    cache_file = cache_dir / "cards.json"

    if cards_json is not None:
        data = json.loads(Path(cards_json).read_text(encoding="utf-8"))
        cards = _cards_from_user_json(data)
        if not cards:
            raise SystemExit(f"{cards_json}: no usable cards found (need 'name' and 'image_url').")
        return CardCatalog(cards, cache_dir)

    if not refresh and cache_file.exists() and time.time() - cache_file.stat().st_mtime < CACHE_MAX_AGE_S:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        return CardCatalog(_cards_from_user_json(data), cache_dir)

    try:
        cards = fetch_catalog_from_riot(session=session)
    except Exception as exc:
        if cache_file.exists():  # stale cache beats hard failure
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            return CardCatalog(_cards_from_user_json(data), cache_dir)
        raise SystemExit(
            f"Could not fetch the Riftbound card catalog: {exc}\n"
            "Check your connection, or supply a card list with --cards-json."
        ) from exc

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(
        json.dumps(
            {
                "fetched_from": GALLERY_PAGE,
                "cards": [
                    {
                        "name": c.name,
                        "image_url": c.image_url,
                        "id": c.card_id,
                        "set_label": c.set_label,
                        "collector_number": c.collector_number,
                    }
                    for c in cards
                ],
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    return CardCatalog(cards, cache_dir)
