import os
from pathlib import Path
from uuid import uuid4

from redis import Redis

r = Redis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"))
key = "demo:pessimistic:lock"
stock_key = "demo:pessimistic:stock"
token = f"A:{uuid4().hex}"
decr = Path(__file__).with_name("decr_if_owner.lua").read_text(encoding="utf-8")
release = Path(__file__).with_name("release.lua").read_text(encoding="utf-8")

if r.set(key, token, nx=True, ex=60):
    try:
        # 只在首次运行时初始化，避免把剩余库存重置为 100。
        r.set(stock_key, 100, nx=True, ex=300)
        remaining = r.eval(decr, 2, key, stock_key, token)
        if remaining is None:
            print("A 的锁已失效，未扣减")
        elif remaining == -1:
            print("A 发现库存不足，未扣减")
        else:
            print(f"A 扣减 1 件，剩余 {remaining} 件")
            input("A 仍持有锁。先去运行 B，再回这里按回车释放锁。")
    finally:
        deleted = r.eval(release, 1, key, token)
        print("A 已释放锁" if deleted else "A 的锁已失效")
else:
    print("A 没拿到锁，退出")
