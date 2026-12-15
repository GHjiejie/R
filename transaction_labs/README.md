# Redis 事务与并发控制 · 七个动手实验

从[最后一件商品的并发抢购](../demo-transaction-concurrency/README.md)继续。每个实验使用真实服务，独立初始化数据，逐步打印观察结果。任何一项结果不符合预期，程序都会以非零状态退出。

## 先跑一次超时实验

在仓库根目录执行。需要 macOS 或 Linux、Python 3.9+、`uv`、`make` 和 PATH 中的 `redis-server`（Redis 7+）。`redis-cli` 用于可选的手动观察。只有第 6 项需要运行中的 Docker 引擎。

```bash
make -C demo-transaction-timeout step
```

程序会问你能否根据 `TimeoutError` 判断订单状态。先猜一次，再按回车。想检查实际数据，可在第二个终端使用程序打印的 `redis-cli -s ...` 连接命令，在暂停期间执行该实验 README 中的只读命令。

## 实验导航

| 顺序 | 实验 | 运行后要能解释的问题 |
| --- | --- | --- |
| 1 | [幂等性与重复请求](../demo-order-idempotency/README.md) | 为什么重发原订单与同一用户换单号有不同结果？ |
| 2 | [事务超时与结果未知](../demo-transaction-timeout/README.md) | 两次相同的读超时，怎样判断是否还要扣库存？ |
| 3 | [多 Key 乐观锁](../demo-watch-multi-key/README.md) | 只监视库存为什么还能把余额扣成负数？ |
| 4 | [Lua 执行失败与部分写入](../demo-lua-transaction-errors/README.md) | 同样的类型错误，为什么会分别剩下 0、1、2 件？ |
| 5 | [事务与持久性](../demo-transaction-durability/README.md) | 相同的成功回执，进程重启后为什么读到不同结果？ |
| 6 | [Redis 与 MySQL 一致性](../demo-redis-mysql-consistency/README.md) | 数据库回滚、缓存失效中断后，怎样恢复并避免重复扣减？ |
| 7 | [Redis Cluster 事务限制](../demo-cluster-transactions/README.md) | 两个键都落在同一个主节点，为什么仍会收到 CROSSSLOT？ |

## 其他入口

运行全部 7 项，或跳过需要 Docker 的 MySQL 实验。

```bash
make -C transaction_labs
make -C transaction_labs redis
```

单个目录的 `make` 默认连续运行，`step` 分步运行，`test` 执行同一组真实服务校验。也可以直接调用脚本。

```bash
uv run --locked python demo-watch-multi-key/demo.py --step
```

## 环境和清理

- [runtime.py](./runtime.py) 负责临时进程、暂停和结果核对。[demo.mk](./demo.mk) 提供共同入口，[Makefile](./Makefile) 组织整套实验。每个主题的 Python、Lua、SQL 和操作说明均在各自目录。
- 全部实验忽略 `REDIS_URL`，使用独立临时目录和 Redis 子进程。单机仅开放 Unix socket。集群只绑定本机回环地址的临时端口。持久化实验强制停止自己创建的子进程。
- MySQL 使用临时容器、内存数据目录和本次随机生成的凭据，没有宿主机端口。退出后自动删除容器，镜像保留供下次使用。
- 正常返回、校验失败或在暂停处按 Ctrl+C 都会进入清理流程。请勿使用系统级强制退出结束整个 Python 进程。遇到 `redis-server` 未找到时，先用 `redis-server --version` 核对安装和 PATH。
