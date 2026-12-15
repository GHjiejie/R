"""并发调用同一段 Redis Lua 脚本，验证年龄最多增加到 100。"""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from redis import Redis

INITIAL_AGE = 25
MAX_AGE = 100
REQUESTS = 1000


def main():
    url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    key = f"demo:lua:age:{uuid4().hex}"
    print(f"Redis URL: {url}，测试键：{key}")
    script = Path(__file__).with_name("increment_age.lua").read_text(encoding="utf-8")

    with Redis.from_url(url, decode_responses=True, socket_timeout=5) as client:
        increment_age = client.register_script(script)
        print(f"注册 Lua 脚本，SHA1: {increment_age}")

        client.set(key, INITIAL_AGE, ex=60)
        try:
            with ThreadPoolExecutor(max_workers=32) as pool:
                futures = [
                    pool.submit(increment_age, keys=[key]) for _ in range(REQUESTS)
                ]
                results = [future.result() for future in futures]

            ages = sorted(result for result in results if result > 0)
            limited = results.count(0)
            final_age = client.get(key)
            print(f"初始年龄 {INITIAL_AGE}，请求 {REQUESTS} 次")
            print(
                f"成功自增 {len(ages)} 次，达到上限 {limited} 次，最终年龄 {final_age}"
            )

            # 每个新年龄应只出现一次，避免只看最终值而漏掉重复成功。
            expected_ages = list(range(INITIAL_AGE + 1, MAX_AGE + 1))
            if ages != expected_ages or final_age != str(MAX_AGE):
                raise RuntimeError("成功自增的年龄序列或最终年龄异常")
            if limited != REQUESTS - len(ages):
                raise RuntimeError("有请求读到了缺失或格式无效的年龄")
        finally:
            client.delete(key)


if __name__ == "__main__":
    main()
