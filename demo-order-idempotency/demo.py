import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transaction_labs.runtime import expect, run, standalone

SCRIPT = Path(__file__).with_name("reserve.lua").read_text(encoding="utf-8")


def experiment(ask):
    """幂等与限购 · 库存 3 件，每个用户最多成功下一单。"""
    with standalone() as r:
        r.hset("sale", "stock", 3)

        def buy(order, user, qty):
            return r.eval(SCRIPT, 1, "sale", order, user, qty)

        ask("1. Alice 的订单 A 购买 2 件，同一请求并发到达 8 次，会扣几件？")
        gate = Barrier(8, timeout=10)

        def submit(_):
            gate.wait()
            return tuple(buy("A", "Alice", 2))

        with ThreadPoolExecutor(max_workers=8) as pool:
            replies = Counter(pool.map(submit, range(8)))
        expect("8 次响应的分布", replies, Counter({("NEW", "OK", 1): 1, ("REPLAY", "OK", 1): 7}))
        expect("实际库存", r.hget("sale", "stock"), "1")

        ask("2. 沿用 A 改买 1 件、换人提交 A、Alice 换单号 B，会怎样？")
        expect("修改件数", buy("A", "Alice", 1), ["CONFLICT"])
        expect("修改用户", buy("A", "Bob", 2), ["CONFLICT"])
        expect("同一用户另一单", buy("B", "Alice", 1), ["NEW", "LIMIT", 1])

        ask("3. Bob 的订单 C 需要 2 件。补货后仍用 C 重试，结果会变化吗？")
        expect("首次 C", buy("C", "Bob", 2), ["NEW", "INSUFFICIENT", 1])
        expect("补货后库存", r.hincrby("sale", "stock", 1), 2)
        expect("重放 C", buy("C", "Bob", 2), ["REPLAY", "INSUFFICIENT", 1])
        expect("新购买 D", buy("D", "Bob", 2), ["NEW", "OK", 0])
        expect("售罄后重放 A", buy("A", "Alice", 2), ["REPLAY", "OK", 1])
        expect(
            "最终库存、Alice 和 Bob 的成功单号",
            r.hmget("sale", "stock", "buyer:Alice", "buyer:Bob"),
            ["0", "A", "D"],
        )


if __name__ == "__main__":
    run(experiment)
