# 等不到 EXEC 回复，订单究竟成功了吗？

两组实验各从 2 件库存开始。客户端都收到 `TimeoutError`，需要通过另一条连接确定实际发生了什么。

## 运行

在仓库根目录执行。需要 macOS 或 Linux、Python 3.9+、`uv`、`make` 和 PATH 中的 Redis 7+（`redis-server`）。第一条命令逐步暂停，按回车继续。第二条连续运行并校验结果。

```bash
make -C demo-transaction-timeout step
make -C demo-transaction-timeout
```

## 先观察，再决定是否补提

| 实验组 | 超时后另一连接读到的库存、订单 A | 恢复操作 | 最终库存 |
| --- | --- | --- | ---: |
| `before`，只排队，未发送 `EXEC` | 2、无回执 | 使用原单号并重新检查库存，补提一次 | 1 |
| `after`，发送了 `EXEC` | 1、已有回执 | 返回原订单成功结果 | 1 |
| `blind`，发送了 `EXEC` | 已扣 1 件 | 不查订单，盲目重放扣减 | 0 |

[demo.py](./demo.py) 中的 `lose_reply` 在专用连接上用 `CLIENT REPLY OFF` 关闭回复，发送命令后执行真实的 socket 读取。300 毫秒后读取超时，随后断开该连接。这样可以控制请求是否发送，模拟客户端看不到响应的情况。实验没有切断整台机器的网络。[CLIENT REPLY](https://redis.io/docs/latest/commands/client-reply/)

前两组的原请求和 `retry_same_order` 都先 `WATCH` 再查询回执与库存，用同一条 `HSET` 写入新库存和回执。即使原请求迟到，两次提交也会相互检查。对照组 `blind` 直接重发 `HINCRBY` 和 `HSET`。此处只有一个商品，订单 A 固定购买 1 件。仅在回执仍能可靠反映扣减结果时，才可以据此决定补写。

```mermaid
sequenceDiagram
    participant A as 请求连接
    participant R as Redis
    participant B as 恢复连接
    A->>R: WATCH 并检查库存和订单 A
    A->>R: MULTI，扣库存，写订单 A
    opt after 组发送 EXEC
        A->>R: EXEC
        Note over R: 写入库存和订单 A
    end
    Note over A: 读取超时后断开
    B->>R: WATCH 并读取库存和订单 A
    alt 回执存在
        R-->>B: 返回历史成功结果
    else 回执不存在且库存充足
        B->>R: MULTI，补写，EXEC
    end
```

**动手观察。** 在两次“使用原订单号 A 恢复”提示处，使用脚本打印的连接命令，在第二个终端进入临时 Redis。分别检查当前组的数据。

```redis
HGETALL before
HGETALL after
```

## 清理与常见问题

- 超时是预期现象。只有专用连接关闭了回复，观察连接仍然正常。客户端没有收到回复时，不能由此推断 Redis 是否已经执行。
- 退出时专用连接、临时 Redis 和数据目录都会清理。实测时请保留原有订单号，换单号会失去原有去重依据。[返回实验目录](../transaction_labs/README.md)
