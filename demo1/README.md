# Redis String 基础、Pipeline 性能与事务

## Demo 目的与知识点

通过 Python 的 redis-py 客户端练习 String 的读写和过期时间，比较逐条写入与 Pipeline 的耗时，观察事务隔离以及入队错误和执行错误对写入结果的影响。

## 关键文件

| 文件 | 用途 |
| --- | --- |
| `test.py` | 比较逐条写入与非事务 Pipeline 的耗时和吞吐量 |
| `transaction.py` | 用事务执行两条 `SET` |
| `transaction_isolation.py` | 用两个连接对比普通 Pipeline 和事务中计数器的可见值 |
| `transaction_errors.py` | 逐条观察事务入队回复、`EXEC` 结果和出错后的键值 |
| `redis_string.py` | 用 `SET ... EX`、`GET` 和 `TTL` 观察字符串及其剩余生存时间 |
| `demo2.py` | 检查连接并向数据库 0 写入三个 String 键 |
| `demo3.py` | 在数据库 2 中练习相同操作，观察不同逻辑数据库的键空间 |

## 运行前置条件

使用项目根目录的 `pyproject.toml` 和 `uv.lock` 安装依赖。以下命令均在项目根目录运行。也可用已安装 redis-py 的 Python 环境代替 `uv run python`。

```bash
uv sync
```

默认使用本机 6379 端口的单机 Redis，请选择测试实例。已有 Redis 服务时可以跳过下面的启动步骤。若使用仓库内的安装 Demo，需先启动 Docker Desktop 或 Docker Engine，并安装 Compose v2。

```bash
docker compose -f demo-install-redis/docker-compose.yml up -d redis
docker compose -f demo-install-redis/docker-compose.yml exec redis redis-cli ping
# PONG
```

## 运行 Pipeline 性能对比

```bash
uv run python demo1/test.py
```

每轮两组各写入 5,000 个键，值均为 `hello`，过期时间均为 300 秒。逐条写入每次等待一个回复。Pipeline 使用 `transaction=False` 关闭 redis-py 默认开启的事务，每批 100 条，共调用 50 次 `execute()`。

脚本先预热两种写法，再交替两组的执行顺序，默认测 5 轮。计时包含客户端组装写入命令、发送和接收结果。连接预热、生成键名、用 `MGET` 校验数据和清理均在计时范围外。

### 预期输出

脚本打印每轮耗时，最后用各组的中位耗时计算吞吐量和比值。以下为本机 TCP 连接 Redis 8.10.1、redis-py 6.4.0、关闭持久化时的一次实测摘要。

```text
逐条写入：中位耗时 155.41 ms，32,173 条/秒
Pipeline：中位耗时 19.18 ms，260,743 条/秒
吞吐量比值（Pipeline / 逐条）：8.10 倍
```

比值大于 1 表示 Pipeline 吞吐量更高。网络延迟、机器负载、持久化配置和批次大小都会影响结果。仓库的 Compose 配置启用了 AOF，实测数字可能不同。

### 调整参数

```bash
# 改成每组 503 条、每批 100 条、测试 3 轮，最后一批有 3 条
uv run python demo1/test.py --count 503 --batch-size 100 --rounds 3

# 每条命令都等一次回复，观察批量发送的收益如何变化
uv run python demo1/test.py --batch-size 1

# 连接其他测试实例
REDIS_URL=redis://127.0.0.1:6380/0 uv run python demo1/test.py
```

三个数值参数都必须是正整数。默认地址为 `redis://127.0.0.1:6379/0`。

## 验证事务执行时其他客户端能否读写

在测试实例上运行下列命令。脚本会自动建立两个连接，无需手动切换终端。

```bash
uv run python demo1/transaction_isolation.py
```

以下为本机一次实测输出。

```text
A 的 GET 返回 QUEUED，B 的 INCR 返回 1，A 的 EXEC 返回 ['1']
普通 Pipeline：B 采样 7 次，读到 4 个不同的中间值，示例 [304, 1903, 3457, 9673]，最终值 20000
事务：B 采样 14 次，读到 0 个不同的中间值，示例 []，最终值 20000
```

1. **排队阶段**。A 向 Redis 发送 `MULTI` 和 `GET`，收到 `QUEUED`。B 仍能把同一个键从 0 加到 1。随后 A 发送 `EXEC`，排队的 `GET` 读到 1。
2. **普通 Pipeline**。A 从 0 开始连续执行 20,000 次 `INCR`，B 同时反复 `GET`。只要 B 读到 1 到 19,999 之间的值，就说明一次读取插在了两次自增之间。是否观察到穿插取决于调度和网络分批情况。
3. **事务**。重置计数器后，A 用 `transaction=True` 执行相同操作。Redis 在 `EXEC` 内连续执行全部自增。B 可以发送请求，读到的只会是 0 或 20,000。采样覆盖整个 `pipe.execute()` 调用，包括发送命令和解析回复的时间。

### 为什么在两行 pipe.set() 之间加 sleep() 看不到事务执行过程？

`transaction.py` 中的两条 `SET` 先缓存在 Python 进程中，直到 `pipe.execute()` 才发给 Redis。中途暂停只会推迟发送。运行这个基础示例会覆盖当前测试库的 `key1`、`key2`，成功时输出 `[True, True]`。

```bash
uv run python demo1/transaction.py
```

## 对比事务入队时和执行时的错误

```bash
uv run python demo1/transaction_errors.py
```

两组事务都从 `a=0`、`n=x`、`b=0` 开始，第一条命令是 `INCR a`，第三条是 `INCR b`。观察第二条命令是否收到 `QUEUED`，再看 `EXEC` 的结果。

| 第二条命令 | 入队回复 | EXEC 结果 | 最终 [a, n, b] |
| --- | --- | --- | --- |
| `INCR n 1` | 参数个数错误 | `EXECABORT`，整批未执行 | `['0', 'x', '0']` |
| `INCR n` | `QUEUED` | `[1, ResponseError(...), 1]` | `['1', 'x', '1']` |

第一组故意给 `INCR` 多传一个参数。即使第三条命令仍收到 `QUEUED`，Redis 也会在 `EXEC` 时拒绝整批命令。第二组的参数正确，执行时才发现 `x` 无法自增。第一条的修改保留，第三条照常执行。

脚本在同一个连接上逐条发送命令，便于看到 Redis 在哪个阶段报错。若改用 `pipeline(transaction=True)`，redis-py 会在调用 `pipe.execute()` 时才发送命令。要查看第二组每条命令的执行结果，可用 `pipe.execute(raise_on_error=False)`。第一组仍会抛出入队异常。

## 运行其他 String 练习

```bash
uv run python demo1/redis_string.py
```

脚本在数据库 0 中写入 `mykey`，输出 `Hello, Redis!` 和剩余秒数。该键会在写入 10 秒后过期。

要运行连接练习，在项目根目录执行以下命令。

```bash
uv run python -m demo1.demo2
```

`demo2.py` 向 `localhost:6379` 发送 `PING`。成功时先输出“Redis 连接成功”，再向数据库 0 写入 `name`、`sex`、`age` 并打印该库的键名列表。连接失败时，脚本在写入前退出并输出错误原因。

```bash
uv run python -m demo1.demo3
```

`demo3.py` 在数据库 2 中执行类似操作。上述三个 String 练习会覆盖同名键，运行前应确认这些键可用于练习。

## 清理方式

`transaction_errors.py` 使用带随机前缀的三个键，结束时自动删除。若进程意外中断，键会在创建后 60 秒过期。

`transaction_isolation.py` 只使用一个随机命名的 `demo:transaction:<随机标识>` 键，退出时自动删除，每轮开始时设置 60 秒过期时间。手动运行 `transaction.py` 后，如确认两个键只用于练习，可在对应测试库执行 `DEL key1 key2`。

`test.py` 每次运行生成独立的 `demo:pipeline:<随机标识>:` 前缀，每组结束后只删除本组写入的键。若进程意外终止，剩余键会在写入 300 秒后过期。

`redis_string.py` 的键自动过期。若确认 `demo2.py` 和 `demo3.py` 写入的键仅用于练习，可分别清理。

```bash
redis-cli -n 0 DEL name sex age
redis-cli -n 2 DEL name sex age
```

如果 Redis 是由本仓库的 Compose 启动，并且希望同时停止容器：

```bash
docker compose -f demo-install-redis/docker-compose.yml down
```

## 常见问题

### 无法连接 Redis

检查服务是否启动、地址和端口是否正确。`test.py`、`transaction.py`、`transaction_isolation.py` 和 `transaction_errors.py` 读取 `REDIS_URL`，其他示例使用脚本中 `Redis(...)` 的连接参数。

### 为什么 Pipeline 有时更慢？

每批只有一条命令时，仍需逐条等待回复，还增加了管理 Pipeline 的开销。保持总条数和轮数相同，分别用 `--batch-size 1`、`10`、`100` 运行，观察中位耗时的变化。

### 找不到 redis 模块

在项目根目录执行 `uv sync`，然后使用 `uv run python demo1/test.py`。
