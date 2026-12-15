import sys
from pathlib import Path

from redis.exceptions import WatchError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transaction_labs.runtime import expect, run, standalone

KEYS = ("stock", "balance", "eligible")
PRICE = 60


def purchase(r, watched, change):
    """A 处理下单，B 在 A 首次读完之后改变购买条件。"""
    r.mset({"stock": 2, "balance": 100, "eligible": 1})
    r.delete("order:A")
    for attempt in range(2):
        try:
            with r.pipeline() as pipe:
                pipe.watch(*watched)
                stock, balance, eligible = map(int, pipe.mget(KEYS))
                if not eligible or stock < 1 or balance < PRICE:
                    pipe.unwatch()
                    return "拒绝", attempt
                if attempt == 0:
                    r.mset(change)  # B 使用连接池中的另一条连接
                pipe.multi()
                pipe.decr("stock")
                pipe.decrby("balance", PRICE)
                pipe.set("order:A", "OK")
                pipe.execute()
                return "成交", attempt
        except WatchError:
            if attempt:
                raise


def experiment(ask):
    """多 Key 乐观锁 · 单价 60，库存 2，余额 100，用户最初有资格购买。"""
    with standalone() as r:
        for label, change, unsafe, safe in [
            ("B 撤销购买资格", {"eligible": 0}, ["1", "40", "0", "OK"], ["2", "100", "0", None]),
            ("B 将余额改成 50", {"balance": 50}, ["1", "-10", "1", "OK"], ["2", "50", "1", None]),
        ]:
            ask(f"{label}。只监视库存和监视全部三个键，结果有什么不同？")
            for watched, expected, state in [
                (("stock",), ("成交", 0), unsafe),
                (KEYS, ("拒绝", 1), safe),
            ]:
                expect(
                    f"WATCH {', '.join(watched)} 的结果和重试次数",
                    purchase(r, watched, change),
                    expected,
                )
                expect("库存、余额、资格、订单", r.mget(*KEYS, "order:A"), state)

        ask("同一个 Hash 里，B 只增加浏览量，会让 A 对库存的修改失败吗？")
        r.hset("product", mapping={"stock": 2, "views": 0})
        with r.pipeline() as pipe:
            pipe.watch("product")
            stock = int(pipe.hget("product", "stock"))
            r.hincrby("product", "views", 1)
            pipe.multi()
            pipe.hset("product", "stock", stock - 1)
            try:
                pipe.execute()
            except WatchError:
                print("  收到 WatchError，监视粒度为整个 Key")
            else:
                raise AssertionError("修改同一 Hash 的另一个字段应取消事务")
        expect("Hash 的实际状态", r.hgetall("product"), {"stock": "2", "views": "1"})


if __name__ == "__main__":
    run(experiment)
