import sys
from pathlib import Path

from redis.exceptions import ResponseError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transaction_labs.runtime import expect, run, standalone


def wrong_type(error):
    if not isinstance(error, ResponseError) or "WRONGTYPE" not in str(error):
        raise AssertionError(f"预期 WRONGTYPE，实际 {error!r}")
    print("  Redis 返回 WRONGTYPE")


def execute(r, name):
    script = Path(__file__).with_name(f"{name}.lua").read_text(encoding="utf-8")
    return r.eval(script, 2, name, "status")


def experiment(ask):
    """运行时错误 · 每轮从 2 件开始，对 Hash 误用 GET，观察写入是否保留。"""
    with standalone() as r:
        r.hset("status", "value", "open")  # 故意把应该是 String 的活动状态存成 Hash
        r.hset("tx", "stock", 2)
        ask("1. 事务中先扣 1 件，错误读取，再扣 1 件。后一次扣减会执行吗？")
        with r.pipeline(transaction=True) as pipe:
            pipe.hincrby("tx", "stock", -1)
            pipe.get("status")
            pipe.hincrby("tx", "stock", -1)
            first, error, last = pipe.execute(raise_on_error=False)
        wrong_type(error)
        expect("前后两次扣减的返回值", [first, last], [1, 0])
        expect("事务结束后库存", r.hget("tx", "stock"), "0")

        for name, question, left in [
            ("call", "2. redis.call 抛出错误，第一条写入还在吗？", "1"),
            ("pcall", "3. redis.pcall 捕获错误并提前返回，已经扣的库存会恢复吗？", "1"),
            ("validate", "4. 将有风险的读取提前到所有写操作之前，会保留多少库存？", "2"),
        ]:
            r.hset(name, "stock", 2)
            ask(question)
            if name == "pcall":
                status, message, remaining = execute(r, name)
                expect(
                    "脚本自行处理错误",
                    (status, message.split()[0], remaining),
                    ("CAUGHT", "WRONGTYPE", 1),
                )
            else:
                try:
                    execute(r, name)
                except ResponseError as exc:
                    wrong_type(exc)
                else:
                    raise AssertionError("预期 GET 抛出类型错误")
            expect(f"{name}.lua 结束后库存", r.hget(name, "stock"), left)

        ask("5. 把活动状态修正为 String 后，先校验的版本能正常扣减吗？")
        r.set("status", "open")
        expect("一次扣两件", execute(r, "validate"), 0)
        expect("实际剩余", r.hget("validate", "stock"), "0")


if __name__ == "__main__":
    run(experiment)
