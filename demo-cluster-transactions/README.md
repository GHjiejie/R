# Redis Cluster · 同一主节点为什么仍然会报 CROSSSLOT？

[demo.py](./demo.py) 启动 3 个真实主节点，划分全部 16384 个槽。先把两个键放到同一主节点的不同槽，再加上相同的哈希标签。两组都执行一次扣库存并创建订单的事务，再用 Lua 读取两个键。

## 运行

在仓库根目录执行。需要 macOS 或 Linux、Python 3.9+、`uv`、`make` 和 PATH 中的 Redis 7+（`redis-server`）。第一条命令逐步暂停，按回车继续。第二条连续运行并校验结果。

```bash
make -C demo-cluster-transactions step
make -C demo-cluster-transactions
```

## 两组键的区别

| 键 | 槽号 | 所在节点 | 实验结果 |
| --- | --- | --- | --- |
| `stock:1001` 和 `order:1001` | 3197 和 241 | 都在节点 1 | 事务和 Lua 均收到 `CROSSSLOT`，库存仍是 2，订单不存在 |
| `stock:{1001}` 和 `order:{1001}` | 都是 15391 | 都在节点 3 | `EXEC` 返回 `[1, True]`，Lua 读到库存 1 和订单 OK |

本实验使用 `CLUSTER KEYSLOT` 查槽号，再用直连客户端访问对应节点，让你看到服务端的实际判定。节点 1 管理 0～5460，节点 2 管理 5461～10922，节点 3 管理 10923～16383。这是本次实验的分配方式。

**动手观察。** 分步模式下复制输出中任意一个节点的端口，在第二个终端执行下面的命令。输入端口号后回车。

```bash
read -r port
redis-cli -h 127.0.0.1 -p "$port" CLUSTER INFO
redis-cli -h 127.0.0.1 -p "$port" CLUSTER KEYSLOT 'stock:1001'
redis-cli -h 127.0.0.1 -p "$port" CLUSTER KEYSLOT 'order:1001'
redis-cli -h 127.0.0.1 -p "$port" CLUSTER KEYSLOT 'stock:{1001}'
redis-cli -h 127.0.0.1 -p "$port" CLUSTER KEYSLOT 'order:{1001}'
```

## 清理与常见问题

- 为什么标签有效？示例第二组只对花括号中的 `1001` 计算槽号。标签应按需要一起操作的业务数据安排，所有商品共用同一标签会集中到同一个槽。[Redis Cluster 哈希标签规则](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/#hash-tags)
- 如果启动失败，请检查 Redis 版本及本机回环通信。程序使用 3 个客户端端口和 3 个集群总线端口，均为临时端口。组网可能需要几秒，最长等待 20 秒。
- 实验没有配置副本，不测试故障切换。所有进程只监听 `127.0.0.1`，退出后回收 3 个子进程和临时节点配置。[返回实验目录](../transaction_labs/README.md)
