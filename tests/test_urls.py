def _register_and_token(client, email: str = "owner@example.com", password: str = "password123"):
    reg = client.post(
        "/auth/register",
        json={"email": email, "password": password},
    )
    assert reg.status_code == 201, reg.text
    token = client.post(
        "/token",
        data={"username": email, "password": password},
    )
    assert token.status_code == 200, token.text
    return token.json()["access_token"]


def test_create_list_and_resolve_increments_clicks(client):
    access = _register_and_token(client)
    headers = {"Authorization": f"Bearer {access}"}

    created = client.post(
        "/urls",
        headers=headers,
        json={"url": "https://example.com/phase-3"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["short_code"]
    assert body["target_url"] == "https://example.com/phase-3"
    assert body["click_count"] == 0

    listed = client.get("/urls", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["short_code"] == body["short_code"]

    code = body["short_code"]
    resolve = client.get(f"/r/{code}", follow_redirects=False)
    assert resolve.status_code == 302
    assert resolve.headers["location"] == "https://example.com/phase-3"

    listed_after = client.get("/urls", headers=headers)
    assert listed_after.json()[0]["click_count"] == 1


def test_create_requires_auth(client):
    resp = client.post("/urls", json={"url": "https://example.com"})
    assert resp.status_code == 401


def test_list_only_own_links(client):
    a = _register_and_token(client, email="a@example.com")
    b = _register_and_token(client, email="b@example.com")

    client.post(
        "/urls",
        headers={"Authorization": f"Bearer {a}"},
        json={"url": "https://example.com/a"},
    )
    client.post(
        "/urls",
        headers={"Authorization": f"Bearer {b}"},
        json={"url": "https://example.com/b"},
    )

    listed_a = client.get("/urls", headers={"Authorization": f"Bearer {a}"})
    assert len(listed_a.json()) == 1
    assert listed_a.json()[0]["target_url"] == "https://example.com/a"


def test_unknown_short_code_404(client):
    resp = client.get("/r/nope123", follow_redirects=False)
    assert resp.status_code == 404
