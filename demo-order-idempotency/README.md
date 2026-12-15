# 同一订单并发提交 8 次，应扣几次库存？

商品有 3 件。Alice 的订单 A 买 2 件，网络重试造成同一个请求同时到达 8 次。目标是只扣 2 件，同时阻止换单号绕过每人限购一单的规则。

## 运行

在仓库根目录执行。需要 macOS 或 Linux、Python 3.9+、`uv`、`make` 和 PATH 中的 Redis 7+（`redis-server`）。第一条命令逐步暂停，按回车继续。第二条连续运行并校验结果。

```bash
make -C demo-order-idempotency step
make -C demo-order-idempotency
```

## 跟着订单号观察

| 请求 | 预期回执 | 当前库存 |
| --- | --- | ---: |
| Alice 的 A 并发 8 次 | 1 次 `NEW / OK`，7 次 `REPLAY / OK` | 1 |
| A 修改数量，或改为 Bob 提交 | `CONFLICT`，原订单内容保持不变 | 1 |
| Alice 使用新单号 B | `NEW / LIMIT`，已买过 | 1 |
| Bob 使用 C 买 2 件 | `NEW / INSUFFICIENT` | 1 |
| 补货 1 件后重发 C | `REPLAY / INSUFFICIENT`，历史余量仍是 1 | 2 |
| Bob 发起新购买 D | `NEW / OK` | 0 |
| 再次提交 A | `REPLAY / OK`，原订单成功时的余量为 1 | 0 |

[demo.py](./demo.py) 用 8 个线程同时调用 [reserve.lua](./reserve.lua)。脚本先按订单号读取历史回执，再核对用户和数量，最后判断限购与库存。成功分支用一条 `HSET` 写入余量、成功用户和回执。脚本执行期间其他客户端的命令无法插入。[Redis Lua 执行机制](https://redis.io/docs/latest/develop/programmability/eval-intro/)

**动手观察。** 在第二个问题出现时，用程序打印的连接命令进入临时 Redis，依次读取这三个字段。它们分别保存实际库存、Alice 的成功单号和原始业务结果。

```redis
HMGET sale stock buyer:Alice order:A
```

## 清理与常见问题

- 为什么补货后 C 仍被拒绝？这里特意保存每次请求的首次业务结果，包括拒绝。对比[只保留成功订单的实验](../demo-transaction-concurrency/README.md)，同一订单能否补货后重试取决于业务约定。
- 活动生命周期内每个订单增加一条记录，真实服务要规划保留期限和容量。本实验只运行在临时 Redis，退出后实例和数据一起回收。[返回实验目录](../transaction_labs/README.md)
