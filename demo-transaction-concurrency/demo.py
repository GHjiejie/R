"""用最后一件库存观察 Redis 事务的执行时机、写冲突和重复请求。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError

from redis.exceptions import ExecAbortError, RedisError, ResponseError

from lab import new_sale, open_redis, raw_client
from sale import Receipt, reserve_lua, reserve_unsafe, reserve_watch

SAFE_METHODS = (("WATCH", reserve_watch), ("Lua", reserve_lua))


def check(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label} 预期 {expected!r}，实际 {actual!r}")


def queue_demo(client):
    print("\n[queue] 库存 1 件，先取消一批命令，再让 B 在 A 排队时买走最后一件")
    # 固定 A 的连接，逐条发给 Redis，才能直接看到服务端的 QUEUED。
    with new_sale(client, 1) as key, raw_client(client) as a:
        a.execute_command("MULTI")
        queued = a.hincrby(key, "stock", -1)
        discard = a.execute_command("DISCARD")
        stock = client.hget(key, "stock")
        print(f"  A 排队扣减得到 {queued}，DISCARD 返回 {discard}，库存仍为 {stock}")
        check("取消事务", (queued, discard, stock), ("QUEUED", "OK", "1"))

        a.execute_command("MULTI")
        read = a.hget(key, "stock")
        write = a.hincrby(key, "stock", -1)
        other = client.hincrby(key, "stock", -1)
        result = a.execute_command("EXEC")
        print(f"  A 的 HGET 和 HINCRBY 分别返回 {read}、{write}")
        print(f"  B 扣完还剩 {other}，A 的 EXEC 返回 {result}，读到 0 仍执行了扣减")
        check("排队", (read, write, other), ("QUEUED", "QUEUED", 0))
        check("无条件扣减", result, ["0", -1])


def errors_demo(client):
    print("\n[errors] 库存 2 件，两次扣减之间放一条错误命令")
    with new_sale(client, 2) as key:
        with raw_client(client) as a:
            a.execute_command("MULTI")
            a.hincrby(key, "stock", -1)
            try:
                a.execute_command("HINCRBY", key, "stock")  # 故意少传增量
            except ResponseError:
                print("  入队时 HINCRBY 缺少增量，Redis 立即报错")
            else:
                raise AssertionError("预期 HINCRBY 入队失败")
            a.hincrby(key, "stock", -1)
            try:
                a.execute_command("EXEC")
            except ExecAbortError:
                stock = client.hget(key, "stock")
                print(f"  EXECABORT，整批未执行，库存仍为 {stock}")
                check("入队失败", stock, "2")
            else:
                raise AssertionError("预期 EXECABORT")

        with client.pipeline(transaction=True) as pipe:
            pipe.hincrby(key, "stock", -1)
            pipe.get(key)  # GET 用于 String，执行时才发现这是 Hash
            pipe.hincrby(key, "stock", -1)
            first, error, last = pipe.execute(raise_on_error=False)
        if not isinstance(error, ResponseError) or "WRONGTYPE" not in str(error):
            raise AssertionError(f"预期 GET 返回 WRONGTYPE，实际 {error!r}")
        print(f"  执行时收到 [{first}, WRONGTYPE, {last}]，前后两次扣减都生效")
        check("执行错误", (first, last, client.hget(key, "stock")), (1, 0, "0"))


def concurrent_orders(client, key, reserve, order_ids):
    # 每个请求占一个线程，首轮全部到齐再放行，不依赖线程调度顺序。
    gate = Barrier(len(order_ids), timeout=10)

    def buy(order_id):
        try:
            return reserve(client, key, order_id, gate.wait)
        except BrokenBarrierError:
            raise RuntimeError("并发请求未在 10 秒内到齐，请检查连接数或降低 --buyers。") from None

    with ThreadPoolExecutor(max_workers=len(order_ids)) as pool:
        return list(pool.map(buy, order_ids))


def race_demo(client, buyers, stock):
    print(f"\n[race] {buyers} 个不同订单争抢 {stock} 件，每单买 1 件")
    print("  账差 = 成功订单数 + 剩余库存 - 初始库存，应为 0")
    order_ids = [str(i + 1) for i in range(buyers)]
    for label, reserve in (("普通事务", reserve_unsafe), *SAFE_METHODS):
        with new_sale(client, stock) as key:
            receipts = concurrent_orders(client, key, reserve, order_ids)
            state = client.hgetall(key)

        left = int(state.pop("stock"))
        orders = {
            f"order:{order_id}": str(receipt.remaining)
            for order_id, receipt in zip(order_ids, receipts)
            if receipt.status == "ok"
        }
        check("成功回执与 Redis 订单记录", orders, state)
        sold_out = sum(r.status == "sold-out" for r in receipts)
        retries = sum(r.retries for r in receipts)
        gap = len(orders) + left - stock
        print(
            f"  {label} | 成功 {len(orders)} | 售罄 {sold_out} | 剩余 {left}"
            f" | 重试 {retries} | 账差 {gap}"
        )
        if reserve is reserve_unsafe and stock > 0:
            check("复现旧值覆盖", (len(orders), sold_out, left), (buyers, 0, stock - 1))
            print(f"    所有人都读到 {stock}，再各自写回 {left}，库存总共只少了 1 件")
        else:
            sold = min(buyers, stock)
            check("核对库存", (len(orders), sold_out, left), (sold, buyers - sold, stock - sold))
            check("每次扣减的余量", sorted(map(int, orders.values())), list(range(left, stock)))
        if reserve is reserve_watch and stock > 0:
            check("只有一个请求首轮成功", sum(r.retries == 0 for r in receipts), 1)
            if buyers <= 4:
                for order_id, receipt in zip(order_ids, receipts):
                    outcome = "成功" if receipt.status == "ok" else "售罄"
                    print(f"    订单 {order_id} 重试 {receipt.retries} 次，最终{outcome}")


def replay_demo(client):
    print("\n[replay] 库存 2 件，同一订单 A 并发提交两次，再由 B 买走最后一件")
    for label, reserve in SAFE_METHODS:
        with new_sale(client, 2) as key:
            pair = concurrent_orders(client, key, reserve, ["A", "A"])
            check(
                "同单并发",
                sorted((r.status, r.remaining) for r in pair),
                [("ok", 1), ("replay", 1)],
            )
            check("最后一件", reserve(client, key, "B"), Receipt("ok", 0))
            replay = reserve(client, key, "A")
            check("售罄后重发 A", replay, Receipt("replay", 1))
            check("新订单 C", reserve(client, key, "C"), Receipt("sold-out", 0))
            state = client.hgetall(key)
            check("重复请求只扣一次", state, {"stock": "0", "order:A": "1", "order:B": "0"})
            print(
                f"  {label} | A 只扣 1 次 | 重发 A 返回原余量 {replay.remaining}"
                f" | 当前库存 {state['stock']} | 新订单 C 售罄"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "scenario", nargs="?", default="all", choices=["all", "queue", "errors", "race", "replay"]
    )
    parser.add_argument("--buyers", type=int, default=2, help="race 的并发买家数，默认 2")
    parser.add_argument("--stock", type=int, default=1, help="race 的初始库存，默认 1")
    args = parser.parse_args()
    if not 2 <= args.buyers <= 64:
        parser.error("--buyers 必须在 2 到 64 之间")
    if not 0 <= args.stock <= 999_999_999:
        parser.error("--stock 必须是至多 9 位的非负整数")

    with open_redis() as client:
        scenarios = {
            "queue": queue_demo,
            "errors": errors_demo,
            "race": lambda r: race_demo(r, args.buyers, args.stock),
            "replay": replay_demo,
        }
        for name, run in scenarios.items():
            if args.scenario in ("all", name):
                run(client)
    print("\n所选实验均符合预期，已清理测试键。")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, RedisError) as exc:
        raise SystemExit(f"实验未完成，{exc}") from None
