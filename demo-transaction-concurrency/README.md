# Redis 事务与并发控制：最后一件商品能卖出几单？

库存只有 1 件，两位买家各下一单。两次 `EXEC` 都成功，最后库存显示 0。**真的只卖出了一件吗？**

这个 demo 用真实 Redis 重现两种超卖，再用 `WATCH` 和 Lua 修复。运行时会同时核对客户端回执、Redis 中的成功订单和剩余库存。一个订单固定购买一件。

## 快速运行

在仓库根目录执行。需要 Python 3.9+、`uv` 和 `make`。macOS 或 Linux 上只要能在 PATH 中找到 `redis-server`，就会自动启动一个临时单机 Redis，只监听专用的 Unix socket。Python 依赖沿用仓库的 `uv.lock`。

```bash
make -C demo-transaction-concurrency
```

先看输出中的 `[race]`。下表是默认参数下的结果，哪个订单先成功由线程调度决定。

| 做法 | 成功订单 | 售罄 | 剩余库存 | 总重试次数 | 账差 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 先读库存，再用普通事务写回 | 2 | 0 | 0 | 0 | 1 |
| 先 `WATCH` 再读，冲突后重新判断 | 1 | 1 | 0 | 1 | 0 |
| Lua 在 Redis 内判断并写入 | 1 | 1 | 0 | 0 | 0 |

**账差 = 成功订单数 + 剩余库存 − 初始库存。** 第一行中，两个人都从 1 算出 0，分别把 0 和自己的订单写入 Redis。两笔订单都在，库存却只减了一次。程序专门检查这个反例能否复现，所以看到“所选实验均符合预期”时，第一行依然会有账差。

## 选择实验

默认 `SCENARIO=all`。可以单独运行一个场景，也可以调整并发人数和库存。

```bash
make -C demo-transaction-concurrency SCENARIO=queue
make -C demo-transaction-concurrency SCENARIO=errors
make -C demo-transaction-concurrency SCENARIO=race BUYERS=12 STOCK=3
make -C demo-transaction-concurrency SCENARIO=replay
make -C demo-transaction-concurrency test
```

不使用 `make` 时可以直接运行 Python 入口。省略场景名会运行全部实验。

```bash
uv run --locked python demo-transaction-concurrency/demo.py race --buyers 12 --stock 3
```

`BUYERS`（2～64，默认 2）和 `STOCK`（0～999999999，默认 1）只影响 `race`。12 人抢 3 件时，反例会留下 12 笔订单和 2 件库存。两个修复方案都应得到 3 笔成功订单、9 次售罄、0 件库存。多件库存下，`WATCH` 的总重试次数会随调度变化。

### 1. queue · 为什么读到了 0 还会扣到 −1

[queue_demo](./demo.py) 让 A 独占一条连接，逐条发送原始命令。第一轮，A 在 `MULTI` 之后排入扣减命令，然后调用 `DISCARD`，库存保持为 1。第二轮，A 让 B 在自己排队期间买走最后一件。

| 顺序 | 客户端操作 | Redis 回复 |
| --- | --- | --- |
| 1 | A 发出 `MULTI` | `OK` |
| 2 | A 依次发出 `HGET sale stock` 和 `HINCRBY sale stock -1` | 两次 `QUEUED` |
| 3 | B 在另一条连接上发出 `HINCRBY sale stock -1` | 余量为 0 |
| 4 | A 发出 `EXEC` | `['0', -1]` |

**排队时其他连接可以改库存。** 到了 `EXEC`，Redis 连续执行队列中的命令，其他客户端无法在这两条命令之间插入操作。A 收到读取结果时，扣减也已经执行。要根据库存决定能否扣减，需要让这个判断参与并发控制。[Redis 事务的执行规则](https://redis.io/docs/latest/develop/using-commands/transactions/)

### 2. errors · 错误发生在哪一步

从 2 件库存开始，第一条和第三条命令各扣 1 件。中间换一条不同的错误命令。

| 中间的命令 | 失败时刻 | 最终库存 |
| --- | --- | ---: |
| `HINCRBY` 缺少增量 | 入队时报错，`EXEC` 返回 `EXECABORT`，整批跳过 | 2 |
| 对 Hash 使用 `GET` | 执行时返回 `[1, WRONGTYPE, 0]`，前后两次扣减都成功 | 0 |

`DISCARD` 能放弃尚未执行的队列。运行时报错时，Redis 不会回滚已完成的写入，后面的命令仍会执行。[errors_demo](./demo.py) 用 `execute(raise_on_error=False)` 取得每条命令的结果，逐项核对。直接重放整批命令可能再次扣库存。[Redis 事务错误处理](https://redis.io/docs/latest/develop/using-commands/transactions/#errors-inside-a-transaction)

### 3. race · WATCH 如何阻止旧结果覆盖新库存

[sale.py](./sale.py) 用一个 Hash 保存本轮活动。字段 `stock` 是当前库存，字段 `order:A` 是 A 首次成功时的余量。三个实现都用一次 `HSET` 同时更新库存和订单。关键区别在于，**从读取到写入之间，谁来确认读取依据还有效？**

- `reserve_unsafe` 在事务外读，事务里无条件写回。即使用一条 `HSET` 一起写两个字段，也可能写入过期的计算结果。
- `reserve_watch` 先监视整个 Hash，再读取库存和订单。若提交前有人修改了这个键，本次 `EXEC` 取消，redis-py 抛出 `WatchError`。
- `reserve_lua` 调用 [reserve.lua](./reserve.lua)，在 Redis 内完成查重、校验、判断和写入。脚本执行时其他客户端无法穿插，脚本应当短小。这里把唯一一次写入放在所有校验之后。[Redis Lua 脚本](https://redis.io/docs/latest/develop/programmability/eval-intro/)

下图假设 A 先提交，两位买家各自使用独立的 Pipeline。

```mermaid
sequenceDiagram
    participant A as 买家 A
    participant R as Redis
    participant B as 买家 B
    A->>R: WATCH sale
    B->>R: WATCH sale
    A->>R: HMGET sale stock order:A
    R-->>A: 库存 1，未下单
    B->>R: HMGET sale stock order:B
    R-->>B: 库存 1，未下单
    A->>R: MULTI / HSET sale stock 0 order:A 0 / EXEC
    R-->>A: 写入成功
    B->>R: MULTI / HSET sale stock 0 order:B 0 / EXEC
    R-->>B: EXEC 返回空值，客户端抛出 WatchError
    B->>R: 重新 WATCH 并执行 HMGET
    R-->>B: 库存 0，未下单
    B->>R: UNWATCH
    Note over B: 返回售罄
```

在单机 redis-py 中，`pipeline(transaction=False)` 用于批量发送普通命令，`pipeline()` 默认使用事务。调用 `watch()` 后，`hmget()` 立即读取。调用 `multi()` 后，写命令先留在客户端，`execute()` 才发出事务。每次冲突都从监视和读取重新开始，随机退避最多 20 毫秒，最多尝试 64 次，耗尽次数会抛出错误。[redis-py 的 Pipeline 和 WATCH](https://redis.io/docs/latest/develop/clients/redis-py/transpipe/)

为了稳定复现冲突，[concurrent_orders](./demo.py) 用 `threading.Barrier` 等待所有买家完成首轮读取，再允许写入。Lua 组在调用脚本前集合。这里刻意安排了并发顺序，重试次数不能用来推算线上吞吐量。

### 4. replay · 售罄后重发一笔成功订单

初始库存改为 2，同时提交两次订单 A，再提交 B、A、C。两种修复方案都先检查成功订单，再判断库存。

| 请求 | 返回结果 | 实际余量 |
| --- | --- | ---: |
| 两个 A 并发到达 | 一次 `ok`，一次 `replay`，两次的订单余量都是 1 | 1 |
| B | `ok`，买走最后一件 | 0 |
| A 再次到达 | `replay`，返回原订单余量 1 | 0 |
| C | `sold-out`，没有创建订单 | 0 |

如果提交后丢失回复，调用方应沿用原订单号核对结果。重发 A 时的 1 是历史回执，当前库存依然是 0。示例只记录成功订单，售罄结果不留存。去重只在这个活动键存在期间有效，不覆盖外部数据库、支付或 Redis 数据丢失等情况。

## 代码与验证

| 文件 | 建议关注的内容 |
| --- | --- |
| [Makefile](./Makefile) | 运行单个场景、全部场景和测试 |
| [demo.py](./demo.py) | 两条真实连接、并发屏障、回执与库存核对 |
| [sale.py](./sale.py) | 普通事务反例、乐观并发控制、Lua 调用入口 |
| [reserve.lua](./reserve.lua) | `KEYS[1]` 接收活动键，`ARGV[1]` 接收订单号 |
| [lab.py](./lab.py) | 启动临时 Redis、初始化随机测试键、退出清理 |
| [test_demo.py](./test_demo.py) | 10 项集成测试，覆盖提交前断线、并发下单、同单重发、改回原值、重试上限、无效库存和异常清理等情况 |

更多背景见已有笔记 [Redis 事务与并发控制](../summarize/2026-12-15-095036-Redis事务与并发控制.md) 和 [WATCH 与热点键写冲突](../summarize/2026-12-15-104716-WATCH与热点键写冲突.md)。

## 清理与常见问题

- **没有安装 redis-server 怎么办？** 可以复用仓库中的 Docker Compose 配置，或直接将 `REDIS_URL` 指向已有的单机测试实例。演示会故意制造负库存和命令错误，请使用测试环境。

  ```bash
  docker compose -f demo-install-redis/docker-compose.yml up -d redis
  REDIS_URL=redis://127.0.0.1:6379/0 make -C demo-transaction-concurrency
  ```

- **为什么等待并发请求超时？** 每个处于 `WATCH` 状态的请求都占用一条连接。检查实例的连接限制，或降低 `BUYERS`。外部实例还需要允许事务、Hash 操作和 `EVAL`。
- **运行后需要删数据吗？** 每组实验都生成独立的 `demo:tx:<UUID>` 键，设置 300 秒过期，并在 `finally` 中只删除本组的键。脚本会关闭自行启动的 Redis，保留外部实例。若专为本实验启动了 Docker 服务，结束后可执行以下命令。

  ```bash
  docker compose -f demo-install-redis/docker-compose.yml stop redis
  ```
