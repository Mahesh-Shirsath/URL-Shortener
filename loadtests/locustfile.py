"""
Locust load test for the URL Shortener lab.

Usage:
  locust -f loadtests/locustfile.py --host http://localhost:8000
  # or headless:
  locust -f loadtests/locustfile.py --host http://localhost:8000 \\
    --headless -u 20 -r 5 -t 45s
"""

from __future__ import annotations

import random
import uuid

from locust import HttpUser, between, task


class ShortenerUser(HttpUser):
    """Shortener user
        
    Args:
        HttpUser: Http user

    """
    wait_time = between(0.05, 0.2)

    def on_start(self) -> None:
        """On start event handler"""
        email = f"load-{uuid.uuid4().hex[:12]}@example.com"
        password = "password12345"

        self.client.post(
            "/auth/register",
            json={"email": email, "password": password},
            name="/auth/register",
        )
        token_resp = self.client.post(
            "/token",
            data={"username": email, "password": password},
            name="/token",
        )
        token_resp.raise_for_status()
        self.headers = {"Authorization": f"Bearer {token_resp.json()['access_token']}"}
        self.codes: list[str] = []

        created = self.client.post(
            "/urls",
            headers=self.headers,
            json={"url": "https://example.com/locust-seed"},
            name="/urls [seed]",
        )
        if created.status_code == 201:
            self.codes.append(created.json()["short_code"])

    @task(1)
    def create_url(self) -> None:
        """Create a short link"""
        resp = self.client.post(
            "/urls",
            headers=self.headers,
            json={"url": f"https://example.com/{uuid.uuid4().hex}"},
            name="/urls",
        )
        if resp.status_code == 201:
            self.codes.append(resp.json()["short_code"])

    @task(10)
    def resolve(self) -> None:
        """Resolve a short link"""
        if not self.codes:
            return
        code = random.choice(self.codes)
        self.client.get(
            f"/r/{code}",
            name="/r/[code]",
            allow_redirects=False,
        )
