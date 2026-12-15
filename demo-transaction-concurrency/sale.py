"""每个订单买一件。三个实现使用相同的库存字段和成功订单记录。"""

import random
import time
from dataclasses import dataclass
from pathlib import Path

from redis.exceptions import WatchError

RESERVE_LUA = Path(__file__).with_name("reserve.lua").read_text(encoding="utf-8")


@dataclass(frozen=True)
class Receipt:
    status: str  # ok 首次成功，replay 返回原订单，sold-out 售罄
    remaining: int  # 首次成功时的余量，售罄时为 0
    retries: int = 0


def read_count(value):
    if not value or len(value) > 9 or not value.isascii() or not value.isdigit():
        raise ValueError("库存或订单余量缺失，或不是有效的非负整数")
    return int(value)


def reserve_unsafe(client, key, order_id, sync=None):
    """反例。不同订单都可能根据同一份旧库存写回，事务仍会全部成功。"""
    stock = read_count(client.hget(key, "stock"))
    if sync:
        sync()  # 仅用于实验，让每个买家都读完才开始写
    if stock == 0:
        return Receipt("sold-out", 0)

    remaining = stock - 1
    with client.pipeline(transaction=True) as pipe:
        pipe.hset(key, mapping={"stock": remaining, f"order:{order_id}": remaining})
        pipe.execute()
    return Receipt("ok", remaining)


def reserve_watch(client, key, order_id, sync=None, *, max_attempts=64):
    """WATCH 覆盖整段读、判断、提交过程，每次重试都使用原订单号。"""
    field = f"order:{order_id}"
    for attempt in range(max_attempts):
        try:
            with client.pipeline() as pipe:
                pipe.watch(key)
                # WATCH 后、multi() 前的读取立即执行，使用当前监视连接。
                raw_stock, previous = pipe.hmget(key, "stock", field)
                if sync and attempt == 0:
                    sync()  # 重试时其他线程可能已经退出，不能再次等待
                if previous is not None:
                    pipe.unwatch()
                    return Receipt("replay", read_count(previous), attempt)
                stock = read_count(raw_stock)
                if stock == 0:
                    pipe.unwatch()
                    return Receipt("sold-out", 0, attempt)

                remaining = stock - 1
                pipe.multi()
                pipe.hset(key, mapping={"stock": remaining, field: remaining})
                pipe.execute()
                return Receipt("ok", remaining, attempt)
        except WatchError:
            if attempt + 1 == max_attempts:
                raise  # 耗尽预算时保留错误，不能据此判定售罄
            # 已归还连接。随机退避以减少重试时再次撞在一起的机会。
            time.sleep(random.uniform(0, min(0.001 * 2**attempt, 0.02)))
    raise ValueError("max_attempts 必须为正整数")


def reserve_lua(client, key, order_id, sync=None):
    if sync:
        sync()  # 读写都在服务端完成，只在调用脚本前集合
    status, remaining = client.eval(RESERVE_LUA, 1, key, order_id)
    return Receipt(status, remaining)
