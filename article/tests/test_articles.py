"""对真实 Redis 发请求。每个用例分配独立键，不触碰演示数据。"""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from redis import Redis
from redis.exceptions import ConnectionError

from backend import main


class ArticleTests(unittest.TestCase):
    def setUp(self):
        self.key = f"learn:article:test:{uuid4().hex}"
        key_patch = patch.object(main, "VIEWS_KEY", self.key)
        key_patch.start()
        self.addCleanup(key_patch.stop)
        self.redis = Redis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"))
        self.addCleanup(self.redis.close)
        self.addCleanup(self.redis.delete, self.key)

    def test_queries_and_invalid_ids_do_not_count(self):
        with TestClient(main.app) as client:
            articles = client.get("/api/articles").json()
            self.assertTrue(articles)
            for article in articles:
                self.assertNotIn("content_html", article)
                self.assertEqual(article["views"], 0)
                detail = client.get(f"/api/articles/{article['id']}").json()
                self.assertIn("<h2>", detail["content_html"])
            self.assertEqual(client.get("/api/articles/999").status_code, 404)
            self.assertEqual(client.post("/api/articles/999/views").status_code, 404)
            self.assertEqual(self.redis.exists(self.key), 0)

    def test_counts_and_order_survive_app_restart(self):
        with TestClient(main.app) as client:
            for article_id in (1, 2, 2):
                client.post(f"/api/articles/{article_id}/views").raise_for_status()
        with TestClient(main.app) as client:
            articles = client.get("/api/articles").json()
            self.assertEqual(
                [(a["id"], a["views"]) for a in articles[:2]], [(2, 2), (1, 1)]
            )
            self.assertTrue(all(a["views"] == 0 for a in articles[2:]))

    def test_concurrent_reads(self):
        with TestClient(main.app) as client:

            def read_once(_):
                response = client.post("/api/articles/3/views")
                response.raise_for_status()
                return response.json()["views"]

            with ThreadPoolExecutor(max_workers=20) as pool:
                counts = list(pool.map(read_once, range(100)))
            self.assertEqual(sorted(counts), list(range(1, 101)))
            self.assertEqual(self.redis.zscore(self.key, "3"), 100)
            self.assertEqual(client.get("/api/articles").json()[0]["id"], 3)

    def test_redis_unavailable(self):
        with (
            TestClient(main.app) as client,
            patch.object(
                main.app.state.redis, "execute_command", side_effect=ConnectionError()
            ),
        ):
            self.assertEqual(client.get("/api/articles").status_code, 503)
            self.assertEqual(client.post("/api/articles/1/views").status_code, 503)
            self.assertEqual(client.get("/api/articles/1").status_code, 200)
