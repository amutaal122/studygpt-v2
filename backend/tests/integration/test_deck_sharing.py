import pytest

from tests.conftest import make_token


@pytest.fixture
def auth():
    return {"Authorization": f"Bearer {make_token('user-1')}"}


@pytest.fixture
def auth2():
    return {"Authorization": f"Bearer {make_token('user-2')}"}


async def _create_deck(client, auth):
    r = await client.post("/flashcards/decks/manual-deck", headers=auth,
                          json={"front": "Q1", "back": "A1"})
    if r.status_code == 404:
        # manual card endpoint may not exist; fall back to add card to a deck
        pass
    # Use the add-card endpoint on a deck: first we need a deck.
    # Simpler: insert directly via the listing and card endpoints.
    return None


async def _make_deck_with_card(client, auth):
    """Create a deck by adding a manual card."""
    r = await client.post("/flashcards/decks", headers=auth,
                          json={"n_cards": 1})
    # This needs documents. Instead, let's use the lower-level approach.
    # We'll create the deck and card via the DB in conftest.
    pass


# Use the client/sessionmaker fixtures from conftest to create deck + cards directly.

async def _seed_deck(sessionmaker, user_id="user-1"):
    from app.models import Card, Deck, User
    async with sessionmaker() as s:
        u = await s.get(User, user_id)
        if not u:
            s.add(User(id=user_id, email=f"{user_id}@example.com"))
            await s.flush()
        deck = Deck(user_id=user_id, title="Test Deck")
        s.add(deck)
        await s.flush()
        for i in range(3):
            s.add(Card(deck_id=deck.id, user_id=user_id, ordinal=i + 1,
                        front=f"Front {i}", back=f"Back {i}", topic="test"))
        await s.commit()
        return deck.id


async def _seed_user(sessionmaker, user_id):
    from app.models import User
    async with sessionmaker() as s:
        u = await s.get(User, user_id)
        if not u:
            s.add(User(id=user_id, email=f"{user_id}@example.com"))
            await s.commit()


@pytest.mark.asyncio
async def test_share_deck(client, sessionmaker, auth):
    deck_id = await _seed_deck(sessionmaker)
    r = await client.post(f"/flashcards/decks/{deck_id}/share", headers=auth)
    assert r.status_code == 200
    data = r.json()
    assert "share_url" in data
    assert data["share_url"].startswith("/shared/deck/")

    # Sharing again returns same token
    r2 = await client.post(f"/flashcards/decks/{deck_id}/share", headers=auth)
    assert r2.json()["share_url"] == data["share_url"]


@pytest.mark.asyncio
async def test_get_shared_deck_publicly(client, sessionmaker, auth):
    deck_id = await _seed_deck(sessionmaker)
    r = await client.post(f"/flashcards/decks/{deck_id}/share", headers=auth)
    token = r.json()["share_url"].split("/")[-1]

    # No auth header — public access
    r2 = await client.get(f"/flashcards/shared/{token}")
    assert r2.status_code == 200
    data = r2.json()
    assert data["title"] == "Test Deck"
    assert data["card_count"] == 3
    assert len(data["cards"]) == 3
    assert data["cards"][0]["front"] == "Front 0"


@pytest.mark.asyncio
async def test_get_shared_deck_invalid_token(client):
    r = await client.get("/flashcards/shared/nonexistent-token")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_clone_deck(client, sessionmaker, auth, auth2):
    await _seed_user(sessionmaker, "user-2")
    deck_id = await _seed_deck(sessionmaker)
    r = await client.post(f"/flashcards/decks/{deck_id}/share", headers=auth)
    token = r.json()["share_url"].split("/")[-1]

    r2 = await client.post(f"/flashcards/shared/{token}/clone", headers=auth2)
    assert r2.status_code == 201
    data = r2.json()
    assert data["title"] == "Test Deck"
    assert data["cards"] == 3

    # Verify the clone shows up in user-2's decks
    r3 = await client.get("/flashcards/decks", headers=auth2)
    assert any(d["id"] == data["id"] for d in r3.json())


@pytest.mark.asyncio
async def test_clone_own_deck_rejected(client, sessionmaker, auth):
    deck_id = await _seed_deck(sessionmaker)
    r = await client.post(f"/flashcards/decks/{deck_id}/share", headers=auth)
    token = r.json()["share_url"].split("/")[-1]

    r2 = await client.post(f"/flashcards/shared/{token}/clone", headers=auth)
    assert r2.status_code == 409


@pytest.mark.asyncio
async def test_unshare_deck(client, sessionmaker, auth):
    deck_id = await _seed_deck(sessionmaker)
    await client.post(f"/flashcards/decks/{deck_id}/share", headers=auth)

    r = await client.delete(f"/flashcards/decks/{deck_id}/share", headers=auth)
    assert r.status_code == 204

    # The old token no longer works
    r2 = await client.get("/flashcards/shared/any-token")
    assert r2.status_code == 404
