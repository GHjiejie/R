# 用 Redis 悲观锁保护库存扣减

A 和 B 竞争同一把锁。拿到锁后才查库存，有货就扣 1 件。没拿到锁就退出，库存不变。

| 操作 | 结果 | 剩余库存 |
| --- | --- | ---: |
| 首次运行 A | 初始化 100 件，扣 1 件，继续持锁 | 99 |
| A 持锁时运行 B | B 没拿到锁，直接退出 | 99 |
| A 释放锁后再次运行 B | B 获得锁，扣 1 件并释放锁 | 98 |

## 试一次

准备 Python 3.9+、`uv` 和本机 6379 端口的测试 Redis。两个终端都在仓库根目录运行，也可以设置相同的 `REDIS_URL`。

**1. 终端一运行 [A](./client_a.py)，先别按回车。**

```bash
uv run --locked python demo-pessimistic-lock/client_a.py
```

**2. 在 60 秒内，终端二运行 [B](./client_b.py)。**

```bash
uv run --locked python demo-pessimistic-lock/client_b.py
```

此时会看到 `B 发现锁由 A 持有` 和 `B 没拿到锁，未扣减`。B 只查询锁的持有者，不读取库存，也不会自动重试。

**3. 回到终端一按回车，再到终端二重新运行 B。**

这次会看到 `B 扣减 1 件，剩余 98 件`。B 在 `finally` 中释放自己的锁。可以在同一个测试数据库中查看实际库存。

```bash
redis-cli GET demo:pessimistic:stock
```

## 两个键分别做什么？

- `demo:pessimistic:lock` 保存持有者和本次随机 token。两个客户端都用 `SET NX EX 60` 加锁，退出时用 [release.lua](./release.lua) 校验 token 并解锁。
- `demo:pessimistic:stock` 保存库存。A 用 `SET NX` 只在键不存在时初始化。两个客户端都调用 [decr_if_owner.lua](./decr_if_owner.lua)，在同一次脚本执行中校验锁、检查库存并执行 `DECR`。返回 `0` 表示刚好扣完最后一件，`-1` 表示没有可扣的库存，`None` 表示锁已失效。

## 清理与常见问题

锁最多保留 60 秒，库存从初始化起保留 5 分钟。重复运行 A 会从上次的库存继续扣减。要立即从 100 件重新开始，等两端退出后在测试库执行以下命令。

```bash
redis-cli DEL demo:pessimistic:stock
```

若 B 第一次就扣减成功，请检查 A 的锁是否已经过期，以及两端是否连接同一数据库。使用自定义 `REDIS_URL` 时，以上 `redis-cli` 命令也要指定对应的实例和数据库。
