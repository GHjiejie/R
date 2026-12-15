# WATCH 多个 Key · 监视库存就能保证交易有效吗？

A 想买一件单价 60 的商品。初始库存 2，余额 100，购买资格有效。A 读取三个条件后，B 在另一条连接上修改其中一个条件。观察哪些检查可能在提交前失效。

## 运行

在仓库根目录执行。需要 macOS 或 Linux、Python 3.9+、`uv`、`make` 和 PATH 中的 Redis 7+（`redis-server`）。第一条命令逐步暂停，按回车继续。第二条连续运行并校验结果。

```bash
make -C demo-watch-multi-key step
make -C demo-watch-multi-key
```

## 两次对照

[demo.py](./demo.py) 的 `purchase` 每轮重置相同的初值。A 先 `WATCH` 再 `MGET`，B 在第一次读取后修改数据，A 再尝试 `MULTI / EXEC`。实验明确安排先后次序，无需调节延时。

| B 的修改 | A 监视的键 | A 的结果 | 库存 | 余额 | 购买资格 |
| --- | --- | --- | ---: | ---: | ---: |
| 撤销资格 | `stock` | 错误成交 | 1 | 40 | 0 |
| 撤销资格 | 全部三个键 | 冲突后重读，拒绝下单 | 2 | 100 | 0 |
| 余额降到 50 | `stock` | 错误成交 | 1 | −10 | 1 |
| 余额降到 50 | 全部三个键 | 冲突后重读，拒绝下单 | 2 | 50 | 1 |

在同一连接上，典型的读取顺序如下。只要被监视的任一键在提交前被修改，Redis 就会取消本次事务。重新监视后还要重新判断购买条件。[Redis WATCH](https://redis.io/docs/latest/develop/using-commands/transactions/#watch-explained)

```redis
WATCH stock balance eligible
MGET stock balance eligible
UNWATCH
```

**动手观察。** 在最后一个问题暂停时，使用脚本打印的连接命令打开新终端。以下命令会显示第二组修复后的结果，最后一项为空。

```redis
MGET stock balance eligible order:A
```

## 清理与常见问题

- 为什么只改浏览量也可能发生冲突？第三组将 `stock` 和 `views` 放在同一个 Hash。修改 `views` 就修改了整个 `product` 键，监视它的事务会收到 `WatchError`。
- 这里用两个连接演示确定的写冲突，第二轮不再制造冲突。业务中还要处理重试耗尽和结果未知。退出会回收所有临时键和 Redis 进程。[返回实验目录](../transaction_labs/README.md)
