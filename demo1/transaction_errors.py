"""比较 Redis 事务的入队错误和执行错误。两组实验只改变第二条命令。"""

import os
from uuid import uuid4

from redis import Redis
from redis.exceptions import ExecAbortError, ResponseError


def queue_error(r, a, n, b):
    print("\n实验一：入队时出错，第二条 INCR 多了一个参数")
    print("MULTI ->", r.execute_command("MULTI"))
    print("INCR a ->", r.execute_command("INCR", a))

    # 直接发送原始命令，让 Redis 检查参数个数。
    try:
        r.execute_command("INCR", n, 1)
    except ResponseError as exc:
        print("INCR n 1 ->", exc)

    # 后续命令仍能入队，但 EXEC 会拒绝执行整个事务。
    print("INCR b ->", r.execute_command("INCR", b))
    try:
        r.execute_command("EXEC")
    except ExecAbortError as exc:
        print("EXEC -> EXECABORT", exc)
    else:
        raise RuntimeError("预期 Redis 拒绝执行事务")

    values = r.mget(a, n, b)
    print("最终 [a, n, b] ->", values)
    if values != ["0", "x", "0"]:
        raise RuntimeError("入队失败后，三个键都应保持原值")
    print("入队错误导致整批命令未执行，a 和 b 都保持为 0。")


def execution_error(r, a, n, b):
    print("\n实验二：执行时出错，n 的值 x 无法自增")
    print("MULTI ->", r.execute_command("MULTI"))
    print("INCR a ->", r.execute_command("INCR", a))
    # 参数正确，Redis 到 EXEC 执行这条命令时才检查 n 的值。
    print("INCR n ->", r.execute_command("INCR", n))
    print("INCR b ->", r.execute_command("INCR", b))

    # 直接发送 EXEC，返回列表中的每个元素对应一条命令。
    results = r.execute_command("EXEC")
    print("EXEC ->", results)
    values = r.mget(a, n, b)
    print("最终 [a, n, b] ->", values)
    if not isinstance(results[1], ResponseError) or values != ["1", "x", "1"]:
        raise RuntimeError("预期只有第二条命令失败，前后两次自增都生效")
    print("执行错误只影响 INCR n。a 的自增没有回滚，b 的自增也照常执行。")


if __name__ == "__main__":
    url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    prefix = f"demo:transaction:errors:{uuid4().hex}:"
    keys = [prefix + name for name in ("a", "n", "b")]
    with Redis.from_url(url, decode_responses=True, socket_timeout=5) as client:
        try:
            # 固定同一条连接，逐条发送命令，观察每次入队的回复。
            with client.client() as conn:
                for key, value in zip(keys, ("0", "x", "0")):
                    conn.set(key, value, ex=60)
                print("初始 [a, n, b] ->", conn.mget(keys))
                queue_error(conn, *keys)
                execution_error(conn, *keys)
        finally:
            client.delete(*keys)
