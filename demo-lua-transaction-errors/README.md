# 事务和 Lua 都遇到 WRONGTYPE，库存会剩几件？

四组库存都从 2 件开始。活动状态 `status` 本应为 String，初始化时故意写成 Hash，让 `GET status` 在执行阶段失败。观察错误前后的两次扣减是否生效。

## 运行

在仓库根目录执行。需要 macOS 或 Linux、Python 3.9+、`uv`、`make` 和 PATH 中的 Redis 7+（`redis-server`）。第一条命令逐步暂停，按回车继续。第二条连续运行并校验结果。

```bash
make -C demo-lua-transaction-errors step
make -C demo-lua-transaction-errors
```

## 先猜四个结果

| 文件与做法 | 遇到错误后 | 实际库存 |
| --- | --- | ---: |
| [demo.py](./demo.py) 中的事务 | `EXEC` 返回第一条成功、中间错误、最后一条成功 | 0 |
| [call.lua](./call.lua) | 未处理的 `redis.call` 错误使脚本停止，第一次扣减保留 | 1 |
| [pcall.lua](./pcall.lua) | `redis.pcall` 返回错误对象，本脚本选择返回 `CAUGHT` | 1 |
| [validate.lua](./validate.lua) | 先读取活动状态，失败时还没有发生写操作 | 2 |

第五步将 `status` 修正为字符串 `open`，重试预先校验的脚本，最终用一条 `HINCRBY` 扣 2 件，库存为 0。

**动手观察。** 在第五步按回车之前，在第二个终端进入程序打印的临时 Redis。下面四条查询依次应返回 0、1、1、2。

```redis
HGET tx stock
HGET call stock
HGET pcall stock
HGET validate stock
```

## 清理与常见问题

- `WRONGTYPE` 是实验设置的错误。`execute(raise_on_error=False)` 便于在 Python 中逐项查看命令结果。Redis 在事务执行阶段遇到命令错误后会继续执行其他命令。[Redis 事务错误处理](https://redis.io/docs/latest/develop/using-commands/transactions/#errors-inside-a-transaction)
- `pcall` 会将错误交给脚本处理，后续行为由脚本决定。它不会撤销前面的写入。前两个脚本故意在校验前扣库存，请参考最后一个脚本的操作顺序。[Lua 命令错误处理](https://redis.io/docs/latest/develop/programmability/eval-intro/#interacting-with-redis-from-a-script)
- 本次进程和临时目录在退出时自动回收。[返回实验目录](../transaction_labs/README.md)
