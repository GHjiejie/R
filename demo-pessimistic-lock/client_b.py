import os
from pathlib import Path
from uuid import uuid4

from redis import Redis

r = Redis.from_url(
    os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"), decode_responses=True
)
key = "demo:pessimistic:lock"
stock_key = "demo:pessimistic:stock"
token = f"B:{uuid4().hex}"
decr = Path(__file__).with_name("decr_if_owner.lua").read_text(encoding="utf-8")
release = Path(__file__).with_name("release.lua").read_text(encoding="utf-8")

if r.set(key, token, nx=True, ex=60):
    try:
        # 拿到锁后才查库存，有货就减 1。
        remaining = r.eval(decr, 2, key, stock_key, token)
        if remaining is None:
            print("B 的锁已失效，未扣减")
        elif remaining == -1:
            print("B 发现库存不足或未初始化，未扣减")
        else:
            print(f"B 扣减 1 件，剩余 {remaining} 件")
    finally:
        r.eval(release, 1, key, token)
else:
    # 只查询当前锁的持有者，不读写库存。
    current_owner = r.get(key)
    if current_owner:
        print(f"B 发现锁由 {current_owner.split(':')[0]} 持有")
    else:
        print("B 查询时锁已释放")
    print("B 没拿到锁，未扣减")
