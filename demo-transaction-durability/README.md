# 事务已经返回成功，重启后订单还在吗？

四组实验都先写入库存 2，再使用 `MULTI / EXEC` 扣一件并创建订单 A。每组的事务回复都是 `[1, True]`。随后强制停止实验进程，使用相同目录和配置重新启动 Redis，读取恢复出的库存和订单。

## 运行

在仓库根目录执行。需要 macOS 或 Linux、Python 3.9+、`uv`、`make` 和 PATH 中的 Redis 7+（`redis-server`）。第一条命令逐步暂停，按回车继续。第二条连续运行并校验结果。

```bash
make -C demo-transaction-durability step
make -C demo-transaction-durability
```

## 预测重启后的值

| 持久化设置 | 强制停止前 | 重启后库存 | 重启后订单 A |
| --- | --- | ---: | --- |
| 关闭 RDB 自动保存和 AOF | 只在内存中写入 | 无 | 无 |
| 事务提交前执行 `SAVE` | 快照只包含初始库存 | 2 | 无 |
| 事务提交后执行 `SAVE` | 快照包含新库存和订单 | 1 | OK |
| `appendonly yes` 和 `appendfsync always` | 依靠 AOF 恢复 | 1 | OK |

[demo.py](./demo.py) 的 `restart_case` 只停止自己通过 `Popen` 创建的进程。四组各有独立目录。所有组都关闭按时间触发的快照，RDB 组使用显式 `SAVE` 控制时机。[共享启动器](../transaction_labs/runtime.py) 在重启时复用当前组的临时目录。

**动手观察。** 使用分步模式，每次暂停时在另一个终端进入程序打印的临时目录，再执行下面的只读命令。对照 RDB 组的 `dump.rdb` 和 AOF 组的 `appendonlydir`。

```bash
ls -la
redis-cli -s "$PWD/redis.sock" MGET stock order:A
redis-cli -s "$PWD/redis.sock" INFO persistence
```

## 清理与常见问题

- 为什么不直接断言 `appendfsync everysec` 会丢最后一秒的数据？本实验重现进程异常退出，操作系统仍在运行，页缓存也可能保留。断电、磁盘损坏、主从切换需要另做验证。[Redis 持久化策略](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)
- 每组恢复并核对完成后会自动移除对应目录。观察时请在该轮继续前切回原工作目录。程序忽略 `REDIS_URL`，不接触已有 Redis 实例。[返回实验目录](../transaction_labs/README.md)
