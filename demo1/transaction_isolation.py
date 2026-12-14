"""用两个独立连接观察 MULTI 排队时和 EXEC 执行时的区别。"""

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from redis import Redis

COUNT = 20_000


def observe_queue(a, b, key):
    # 直接发送 MULTI 和 GET，确保命令已经在 Redis 排队。
    a.set(key, 0, ex=60)
    a.execute_command("MULTI")
    queued = a.get(key)
    written = b.incr(key)
    result = a.execute_command("EXEC")
    print(f"A 的 GET 返回 {queued}，B 的 INCR 返回 {written}，A 的 EXEC 返回 {result}")
    if (queued, written, result) != ("QUEUED", 1, ["1"]):
        raise RuntimeError("排队阶段的结果与预期不符")


def observe_batch(a, b, key, transaction):
    a.set(key, 0, ex=60)
    with a.pipeline(transaction=transaction) as pipe:
        for _ in range(COUNT):
            pipe.incr(key)

        # 整批命令准备好后再开始并发。A 负责写，B 只读。
        with ThreadPoolExecutor(max_workers=1) as worker:
            writer = worker.submit(pipe.execute)
            samples = []
            while not writer.done():
                samples.append(int(b.get(key)))
            results = writer.result()
    final = int(b.get(key))
    if results != list(range(1, COUNT + 1)) or final != COUNT:
        raise RuntimeError("计数器结果异常，请检查测试实例")

    middle = sorted({value for value in samples if 0 < value < COUNT})
    label = "事务" if transaction else "普通 Pipeline"
    print(
        f"{label}：B 采样 {len(samples)} 次，读到 {len(middle)} 个不同的中间值，"
        f"示例 {middle[:5]}，最终值 {final}"
    )
    if transaction and middle:
        raise RuntimeError("B 读到了事务中间值")
    if not transaction and not middle:
        print("本轮未观察到穿插。普通 Pipeline 允许穿插，但不保证每次都发生。")


if __name__ == "__main__":
    url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    key = f"demo:transaction:{uuid4().hex}"
    with Redis.from_url(url, decode_responses=True, socket_timeout=5) as client:
        # B 独占一个连接。A 在排队实验中固定连接，之后由 Pipeline 复用。
        with client.client() as b:
            try:
                with client.client() as a:
                    observe_queue(a, b, key)
                observe_batch(client, b, key, transaction=False)
                observe_batch(client, b, key, transaction=True)
            finally:
                b.delete(key)
