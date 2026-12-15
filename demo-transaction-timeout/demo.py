import sys
from pathlib import Path

from redis.connection import UnixDomainSocketConnection
from redis.exceptions import TimeoutError, WatchError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transaction_labs.runtime import expect, run, standalone


def lose_reply(r, key, *, send_exec, blind=False):
    """独占一次性连接，禁用回复后制造真实读超时，不改变观察连接的状态。"""
    conn = UnixDomainSocketConnection(
        path=r.connection_pool.connection_kwargs["path"], socket_timeout=0.3, decode_responses=True
    )
    try:
        if not blind:
            # 原请求与恢复请求采用相同的监视规则，避免延迟到达的原事务重复写入。
            conn.send_command("WATCH", key)
            expect("原请求开始监视", conn.read_response(), "OK")
            conn.send_command("HMGET", key, "stock", "order:A")
            stock, receipt = conn.read_response()
            if receipt is not None or int(stock) < 1:
                raise AssertionError("初始订单应不存在且库存充足")
        conn.send_command("CLIENT", "REPLY", "OFF")
        conn.send_command("MULTI")
        if blind:
            conn.send_command("HINCRBY", key, "stock", -1)
            conn.send_command("HSET", key, "order:A", "OK")
        else:
            conn.send_command("HSET", key, "stock", int(stock) - 1, "order:A", "OK")
        if send_exec:
            conn.send_command("EXEC")
        try:
            conn.read_response()
        except TimeoutError:
            print("  客户端收到 TimeoutError，本连接没有读到回复")
        else:
            raise AssertionError("预期本连接收不到响应")
    finally:
        conn.disconnect()


def retry_same_order(r, key):
    # 查询和决定补写之间仍可能出现并发修改，不能用两条裸命令替代。
    for attempt in range(3):
        try:
            with r.pipeline() as pipe:
                pipe.watch(key)
                stock, receipt = pipe.hmget(key, "stock", "order:A")
                if receipt:
                    pipe.unwatch()
                    return "原订单已成功"
                if int(stock) <= 0:
                    pipe.unwatch()
                    return "售罄"
                pipe.multi()
                pipe.hset(key, mapping={"stock": int(stock) - 1, "order:A": "OK"})
                pipe.execute()
                return "补提成功"
        except WatchError:
            if attempt == 2:
                raise


def experiment(ask):
    """事务超时 · 从 2 件库存开始，两次完全相同的超时能说明什么？"""
    with standalone() as r:
        for key, sent in (("before", False), ("after", True)):
            r.hset(key, "stock", 2)
            phase = "未发送 EXEC" if not sent else "已发送 EXEC"
            ask(f"{phase}，等不到回复后断开连接。库存与订单 A 是什么状态？")
            lose_reply(r, key, send_exec=sent)
            expect(
                "另一连接读取库存和回执",
                r.hmget(key, "stock", "order:A"),
                ["1", "OK"] if sent else ["2", None],
            )
            ask("使用原订单号 A 恢复，会再次扣库存吗？")
            expect("核对后处理", retry_same_order(r, key), "原订单已成功" if sent else "补提成功")
            expect("恢复后的数据", r.hgetall(key), {"stock": "1", "order:A": "OK"})

        ask("对照组。已经发送 EXEC，超时后盲目重发整批扣减，会怎样？")
        r.hset("blind", "stock", 2)
        lose_reply(r, "blind", send_exec=True, blind=True)
        with r.pipeline() as pipe:
            pipe.hincrby("blind", "stock", -1)
            pipe.hset("blind", "order:A", "OK")
            pipe.execute()
        expect("只有一笔回执却扣了两件", r.hgetall("blind"), {"stock": "0", "order:A": "OK"})


if __name__ == "__main__":
    run(experiment)
