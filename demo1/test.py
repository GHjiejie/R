"""用相同的 SET 命令比较逐条写入与非事务 Pipeline 的耗时。"""

import argparse
import os
from statistics import median
from time import perf_counter
from uuid import uuid4

from redis import Redis
from redis.exceptions import RedisError


def write_one_by_one(r, keys):
    # 每次 SET 收到回复后，才发送下一条。
    for key in keys:
        r.set(key, "hello", ex=300)


def write_pipeline(r, keys, batch_size):
    # redis-py 默认开启事务。这里关闭事务，只比较批量发送带来的差异。
    with r.pipeline(transaction=False) as pipe:
        for start in range(0, len(keys), batch_size):
            for key in keys[start : start + batch_size]:
                pipe.set(key, "hello", ex=300)
            pipe.execute()  # 每批集中发送并接收回复，包括最后不足一批的部分


def measure(r, keys, write, *args):
    try:
        start = perf_counter()
        write(r, keys, *args)
        elapsed = perf_counter() - start

        # 校验与清理不计时，每组都写入一批新键。
        for i in range(0, len(keys), 1000):
            batch = keys[i : i + 1000]
            if r.mget(batch) != ["hello"] * len(batch):
                raise SystemExit("写入校验失败，请检查 Redis 内存和键过期情况。")
        return elapsed
    finally:
        for i in range(0, len(keys), 1000):
            r.delete(*keys[i : i + 1000])


def benchmark(r, count, batch_size, rounds):
    prefix = f"demo:pipeline:{uuid4().hex}:"
    keys = [f"{prefix}{i}" for i in range(count)]
    print(f"每组 {count} 次 SET，Pipeline 每批 {batch_size} 条，共 {rounds} 轮")

    # 先建立连接并预热两种写法，再交替测试顺序。
    r.ping()
    warmup = keys[:100]
    measure(r, warmup, write_one_by_one)
    measure(r, warmup, write_pipeline, batch_size)

    normal, pipelined = [], []
    for i in range(rounds):
        if i % 2 == 0:
            normal.append(measure(r, keys, write_one_by_one))
            pipelined.append(measure(r, keys, write_pipeline, batch_size))
        else:
            pipelined.append(measure(r, keys, write_pipeline, batch_size))
            normal.append(measure(r, keys, write_one_by_one))
        print(
            f"第 {i + 1} 轮：逐条 {normal[-1] * 1000:.2f} ms，"
            f"Pipeline {pipelined[-1] * 1000:.2f} ms"
        )

    single, bulk = median(normal), median(pipelined)
    print(f"\n逐条写入：中位耗时 {single * 1000:.2f} ms，{count / single:,.0f} 条/秒")
    print(f"Pipeline：中位耗时 {bulk * 1000:.2f} ms，{count / bulk:,.0f} 条/秒")
    print(f"吞吐量比值（Pipeline / 逐条）：{single / bulk:.2f} 倍")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=5000, help="每组写入条数")
    parser.add_argument("--batch-size", type=int, default=100, help="Pipeline 每批条数")
    parser.add_argument("--rounds", type=int, default=5, help="测试轮数")
    args = parser.parse_args()
    if min(args.count, args.batch_size, args.rounds) < 1:
        parser.error("写入条数、每批条数和测试轮数必须大于 0")

    url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    try:
        with Redis.from_url(url, decode_responses=True, socket_timeout=5) as client:
            benchmark(client, args.count, args.batch_size, args.rounds)
    except (RedisError, ValueError) as exc:
        raise SystemExit(f"测试失败，请检查 Redis 服务和 REDIS_URL。{exc}") from None
