# Redis 与 MySQL · 订单提交了，缓存没删怎么办？

初始库存 2。先观察 MySQL 回滚后 Redis 仍然缺一件商品，再让 MySQL 负责订单和库存，Redis 只缓存余量。通过一张待办表（Outbox）保存尚未完成的缓存失效任务，演示两个中断位置。

## 运行

在仓库根目录执行。需要 macOS 或 Linux、Python 3.9+、`uv`、`make` 和 PATH 中的 Redis 7+（`redis-server`）。还需要已启动的 Docker 引擎，首次运行会拉取 `mysql:8.4` 镜像。第一条命令逐步暂停，按回车继续。第二条连续运行并校验结果。

```bash
make -C demo-redis-mysql-consistency step
make -C demo-redis-mysql-consistency
```

## 逐步核对四个值

运行时输出依次表示 Redis 缓存、MySQL 库存、已成交订单数、未确认待办数。Redis 返回的字符串会带引号。

| 观察点 | Redis | MySQL | 订单数 | 待办数 |
| --- | ---: | ---: | ---: | ---: |
| 先扣 Redis，再让 MySQL 事务回滚 | 1 | 2 | 0 | 0 |
| 从 MySQL 恢复初始值 | 2 | 2 | 0 | 0 |
| 提交订单 A，尚未删除缓存 | 2 | 1 | 1 | 1 |
| 再次提交订单 A | 2 | 1 | 1 | 1 |
| 已执行 `DEL`，尚未确认 | 空 | 1 | 1 | 1 |
| 再次执行 `DEL` 并确认 | 空 | 1 | 1 | 0 |
| 下次读取从 MySQL 回填 | 1 | 1 | 1 | 0 |

```mermaid
sequenceDiagram
    participant A as 下单请求
    participant M as MySQL
    participant W as 投递任务
    participant R as Redis
    A->>M: 同一事务写入库存、订单与待办
    M-->>A: COMMIT 成功
    Note over M,R: 此时缓存可能仍是旧值
    W->>M: 取出未确认待办
    W->>R: DEL stock:1
    Note over W: 模拟删除后中断，未确认
    W->>M: 再读同一待办
    W->>R: DEL stock:1
    R-->>W: 已不存在，返回 0
    W->>M: 标记已投递
```

## 读代码与操作

- [database.py](./database.py) 启动隔离的 MySQL 8.4 容器，通过容器内的 mysql 客户端执行 SQL。无需在宿主机安装 MySQL 或 Python 数据库驱动。
- [schema.sql](./schema.sql) 创建三张 InnoDB 表。[place_order.sql](./place_order.sql) 锁定商品行，检查订单号，条件扣库存，并在同一事务中创建订单和待办。MySQL 的 `ROLLBACK` 只撤销该事务内的变更。[MySQL 事务控制](https://dev.mysql.com/doc/refman/8.4/en/commit.html)
- [demo.py](./demo.py) 通过暂停投递和提前返回模拟中断。进入第 3 步时，可在程序打印的 Redis 连接里执行 `GET stock:1`，会看到旧值 2。第 4 步开始时这个键已经不存在，待办仍在数据库里。
- 这里展示单商品、单投递者的最终一致性。数据库提交与缓存失效之间有短暂旧值窗口，没有模拟多投递者竞争或慢查询的旧值回填。后者可继续看[缓存一致性实验](../demo-cache-consistency/README.md)。

## 清理与常见问题

- 若 Docker 连接失败，先运行 `docker version` 确认服务可用。首次拉取镜像需要网络，后续可复用本机镜像。
- 每次创建独立容器和随机凭据，禁用容器网络，数据目录使用 tmpfs。退出后只移除本次容器，保留镜像。若 Python 被系统强制终止，可用 `docker ps` 核对启动时打印的唯一名称，仅停止那个临时容器。该容器设置了 `--rm`。[返回实验目录](../transaction_labs/README.md)
