"""使用真实 Redis 核对事务结果和库存，不依赖哪个线程先提交。"""

import unittest
from contextlib import ExitStack, redirect_stdout
from io import StringIO

from redis.exceptions import ResponseError, WatchError

from demo import concurrent_orders, errors_demo, queue_demo
from lab import new_sale, open_redis, raw_client
from sale import Receipt, reserve_lua, reserve_unsafe, reserve_watch


class TransactionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        cls.client = stack.enter_context(open_redis())

    def test_queue_discard_and_exec(self):
        with redirect_stdout(StringIO()):
            queue_demo(self.client)  # 逐步校验服务端回复

    def test_queue_error_and_runtime_error(self):
        with redirect_stdout(StringIO()):
            errors_demo(self.client)

    def test_disconnect_before_exec_discards_pending_commands(self):
        with new_sale(self.client, 2) as key:
            with raw_client(self.client) as conn:
                conn.execute_command("MULTI")
                self.assertEqual(conn.hincrby(key, "stock", -1), "QUEUED")
            self.assertEqual(self.client.hget(key, "stock"), "2")
            self.assertEqual(self.client.hincrby(key, "stock", -1), 1)

    def test_stale_reads_hide_overselling(self):
        with new_sale(self.client, 1) as key:
            pair = concurrent_orders(self.client, key, reserve_unsafe, ["A", "B"])
            self.assertEqual(pair, [Receipt("ok", 0), Receipt("ok", 0)])
            self.assertEqual(
                self.client.hgetall(key), {"stock": "0", "order:A": "0", "order:B": "0"}
            )

    def test_distinct_orders(self):
        ids = [str(i) for i in range(12)]
        for reserve in (reserve_watch, reserve_lua):
            for stock in (0, 1, 3, 12, 15):
                with (
                    self.subTest(method=reserve.__name__, stock=stock),
                    new_sale(self.client, stock) as key,
                ):
                    results = concurrent_orders(self.client, key, reserve, ids)
                    sold = min(stock, len(ids))
                    self.assertEqual(sum(r.status == "ok" for r in results), sold)
                    self.assertEqual(sum(r.status == "sold-out" for r in results), len(ids) - sold)
                    self.assertEqual(self.client.hget(key, "stock"), str(stock - sold))
                    self.assertEqual(self.client.hlen(key), 1 + sold)
                    if reserve is reserve_watch and stock > 0:
                        self.assertEqual(sum(r.retries > 0 for r in results), len(ids) - 1)

    def test_duplicate_order_returns_original_receipt_even_when_sold_out(self):
        for reserve in (reserve_watch, reserve_lua):
            with self.subTest(method=reserve.__name__), new_sale(self.client, 2) as key:
                results = concurrent_orders(self.client, key, reserve, ["A"] * 8)
                self.assertCountEqual([r.status for r in results], ["ok"] + ["replay"] * 7)
                self.assertTrue(all(r.remaining == 1 for r in results))
                self.assertEqual(reserve(self.client, key, "B"), Receipt("ok", 0))
                self.assertEqual(reserve(self.client, key, "A"), Receipt("replay", 1))
                self.assertEqual(reserve(self.client, key, "B"), Receipt("replay", 0))
                self.assertEqual(reserve(self.client, key, "C"), Receipt("sold-out", 0))
                self.assertEqual(
                    self.client.hgetall(key), {"stock": "0", "order:A": "1", "order:B": "0"}
                )

    def test_watch_recomputes_after_restock(self):
        with new_sale(self.client, 1) as key:

            def restock():
                self.client.hincrby(key, "stock", 3)

            receipt = reserve_watch(self.client, key, "A", restock)
            self.assertEqual(receipt, Receipt("ok", 3, retries=1))
            self.assertEqual(self.client.hgetall(key), {"stock": "3", "order:A": "3"})

    def test_change_then_restore_still_aborts_and_respects_retry_limit(self):
        with new_sale(self.client, 1) as key:

            def change_then_restore():
                self.client.hset(key, "stock", 0)
                self.client.hset(key, "stock", 1)

            with self.assertRaises(WatchError):
                reserve_watch(self.client, key, "A", change_then_restore, max_attempts=1)
            self.assertEqual(self.client.hgetall(key), {"stock": "1"})

    def test_invalid_stock_never_creates_an_order(self):
        for reserve, error in ((reserve_watch, ValueError), (reserve_lua, ResponseError)):
            for stock in ("-1", "1.5", "x", ""):
                with (
                    self.subTest(method=reserve.__name__, stock=stock),
                    new_sale(self.client, stock) as key,
                ):
                    with self.assertRaises(error):
                        reserve(self.client, key, "A")
                    self.assertEqual(self.client.hgetall(key), {"stock": stock})

    def test_cleanup_on_failure_is_scoped_to_one_sale(self):
        with new_sale(self.client, 7) as other:
            with self.assertRaisesRegex(RuntimeError, "模拟中断"), new_sale(self.client, 1) as key:
                reserve_watch(self.client, key, "A")
                self.assertGreater(self.client.ttl(key), 0)
                raise RuntimeError("模拟中断")
            self.assertFalse(self.client.exists(key))
            self.assertEqual(self.client.hgetall(other), {"stock": "7"})


if __name__ == "__main__":
    unittest.main()
