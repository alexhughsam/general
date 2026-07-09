import json

import pytest

from capcut_companion.cards import (
    GALLERY_DATA,
    GALLERY_PAGE,
    Card,
    CardCatalog,
    _extract_cards,
    load_catalog,
    resolve_mentions,
)
from capcut_companion.plan import CardMention

GALLERY_HTML = '<script src="/_next/static/abc123/_buildManifest.js"></script>'
GALLERY_JSON = {
    "pageProps": {
        "page": {
            "blades": [
                {"title": "hero"},
                {
                    "cards": {
                        "items": [
                            {
                                "id": "ogn-001",
                                "name": "Jinx",
                                "cardImage": {"url": "https://img.example/jinx.png"},
                                "set": {"value": {"id": "ogn", "label": "Origins"}},
                                "collectorNumber": "001/298",
                            },
                            {
                                "id": "ogn-002",
                                "name": "Teemo",
                                "cardImage": {"url": "https://img.example/teemo.png"},
                                "collectorNumber": "002/298",
                            },
                        ]
                    }
                },
            ]
        }
    }
}


def _catalog(tmp_path, names=("Jinx", "Teemo", "Jinx, Loose Cannon")):
    cards = [Card(name=n, image_url=f"https://img.example/{i}.png") for i, n in enumerate(names)]
    return CardCatalog(cards, tmp_path)


class TestExtractCards:
    def test_finds_cards_regardless_of_blade_position(self):
        found = _extract_cards(GALLERY_JSON)
        assert {c["name"] for c in found} == {"Jinx", "Teemo"}

    def test_ignores_non_card_objects(self):
        assert _extract_cards({"name": "nav", "links": []}) == []


class TestLoadCatalog:
    def test_fetches_normalizes_and_caches(self, tmp_path, fake_session_factory):
        session = fake_session_factory(
            {
                GALLERY_PAGE: GALLERY_HTML,
                GALLERY_DATA.format(build_id="abc123"): GALLERY_JSON,
            }
        )
        catalog = load_catalog(tmp_path, session=session)
        assert catalog.names == ["Jinx", "Teemo"]
        assert catalog.resolve("Jinx").set_label == "Origins"
        # Second load must come from cache, not the network.
        catalog2 = load_catalog(tmp_path, session=fake_session_factory({}))
        assert catalog2.names == ["Jinx", "Teemo"]

    def test_user_json_priority_and_shapes(self, tmp_path):
        f = tmp_path / "cards.json"
        f.write_text(
            json.dumps([{"name": "Ekko", "image_url": "https://img.example/e.png"}]),
            encoding="utf-8",
        )
        catalog = load_catalog(tmp_path, cards_json=f)
        assert catalog.names == ["Ekko"]

    def test_user_json_rejects_empty(self, tmp_path):
        f = tmp_path / "cards.json"
        f.write_text("[]", encoding="utf-8")
        with pytest.raises(SystemExit, match="no usable cards"):
            load_catalog(tmp_path, cards_json=f)

    def test_fetch_failure_without_cache_is_actionable(self, tmp_path, fake_session_factory, fake_response_factory):
        session = fake_session_factory({GALLERY_PAGE: fake_response_factory("", status=500)})
        with pytest.raises(SystemExit, match="cards-json"):
            load_catalog(tmp_path, session=session)

    def test_fetch_failure_falls_back_to_stale_cache(self, tmp_path, fake_session_factory, fake_response_factory):
        import os
        import time

        good = fake_session_factory(
            {GALLERY_PAGE: GALLERY_HTML, GALLERY_DATA.format(build_id="abc123"): GALLERY_JSON}
        )
        load_catalog(tmp_path, session=good)
        old = time.time() - 30 * 24 * 3600
        os.utime(tmp_path / "cards.json", (old, old))
        bad = fake_session_factory({GALLERY_PAGE: fake_response_factory("", status=500)})
        catalog = load_catalog(tmp_path, session=bad)
        assert catalog.names == ["Jinx", "Teemo"]


class TestResolve:
    def test_exact_case_insensitive(self, tmp_path):
        assert _catalog(tmp_path).resolve("jinx").name == "Jinx"

    def test_fuzzy_absorbs_punctuation_drift(self, tmp_path):
        assert _catalog(tmp_path).resolve("Jinx Loose Cannon").name == "Jinx, Loose Cannon"

    def test_unknown_name_returns_none(self, tmp_path):
        assert _catalog(tmp_path).resolve("Gandalf") is None


class TestResolveMentions:
    def _image_session(self, fake_session_factory, fake_response_factory):
        return fake_session_factory(
            {"https://img.example/": fake_response_factory("", content=b"\x89PNG fake")}
        )

    def test_resolved_mention_gets_image(self, tmp_path, fake_session_factory, fake_response_factory):
        catalog = _catalog(tmp_path)
        session = self._image_session(fake_session_factory, fake_response_factory)
        m = CardMention(time=8.0, quote="Jinx", card_name="Jinx")
        resolve_mentions([m], catalog, session=session)
        assert m.resolved_name == "Jinx"
        assert not m.needs_human_pick
        assert m.image_path and (tmp_path / "images").exists()

    def test_image_cache_hit_skips_network(self, tmp_path, fake_session_factory, fake_response_factory):
        catalog = _catalog(tmp_path)
        session = self._image_session(fake_session_factory, fake_response_factory)
        m1 = CardMention(time=1.0, quote="q", card_name="Teemo")
        resolve_mentions([m1], catalog, session=session)
        n = len(session.requested)
        m2 = CardMention(time=2.0, quote="q", card_name="Teemo")
        resolve_mentions([m2], catalog, session=session)
        assert len(session.requested) == n

    def test_unresolvable_flags_human_pick(self, tmp_path):
        m = CardMention(time=1.0, quote="q", card_name="Gandalf")
        resolve_mentions([m], _catalog(tmp_path))
        assert m.needs_human_pick and m.image_path is None

    def test_low_confidence_flags_human_pick_but_still_gets_image(
        self, tmp_path, fake_session_factory, fake_response_factory
    ):
        catalog = _catalog(tmp_path)
        session = self._image_session(fake_session_factory, fake_response_factory)
        m = CardMention(time=1.0, quote="q", card_name="Jinx", confidence="low")
        resolve_mentions([m], catalog, session=session)
        assert m.needs_human_pick and m.image_path

    def test_ambiguous_mention_downloads_all_candidate_images(
        self, tmp_path, fake_session_factory, fake_response_factory
    ):
        catalog = _catalog(tmp_path)
        session = self._image_session(fake_session_factory, fake_response_factory)
        m = CardMention(time=1.0, quote="q", card_name="Jinx", candidates=["Teemo"])
        resolve_mentions([m], catalog, session=session)
        assert m.needs_human_pick
        assert set(m.candidate_images) == {"Jinx", "Teemo"}
        assert all(path for path in m.candidate_images.values())
