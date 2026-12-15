# 从 Python 的 keys、args 到 Redis Lua 的 KEYS、ARGV

这六个实验用 [demo.py](./demo.py) 演示参数如何传到 Lua。每段 Lua 都紧挨着调用它的 Python 代码。先看第 1 个实验的参数对照，再看第 5、6 个实验如何用这些参数读写数据。

## 运行

需要 Python 3.9+、`uv` 和一个单机测试 Redis。在仓库根目录运行以下命令。默认连接 `redis://127.0.0.1:6379/0`，也可以设置 `REDIS_URL` 指向其他测试实例。

```bash
uv run --locked python demo-lua-args/demo.py
```

如果本机还没有运行 Redis，可以先用仓库自带的 Docker Compose 配置启动。

```bash
docker compose -f demo-install-redis/docker-compose.yml up -d redis
```

## 1. 两组参数分别从 1 开始编号

在 `demo_positions` 中，Lua 直接返回收到的两个数组，方便观察传参本身。这里不会读取或修改 `user:1` 和 `user:2`。

```python
echo = client.register_script("return {KEYS, ARGV}")
lua_keys, lua_args = echo(keys=["user:1", "user:2"], args=["age", 18, 60])
```

| Python 表达式 | Python 传入 | Lua 表达式 | Lua 收到 |
| --- | --- | --- | --- |
| `keys[0]` | `"user:1"` | `KEYS[1]` | `"user:1"` |
| `keys[1]` | `"user:2"` | `KEYS[2]` | `"user:2"` |
| `args[0]` | `"age"` | `ARGV[1]` | `"age"` |
| `args[1]` | `18` | `ARGV[2]` | `"18"` |
| `args[2]` | `60` | `ARGV[3]` | `"60"` |

两组的长度可以不同。即使传入了两个键，第一个普通参数依然是 `ARGV[1]`。哪个参数用于哪个键，由 Lua 脚本决定。

## 2. Redis 怎样区分键名和普通参数

`register_script` 返回的可调用对象会根据 `len(keys)` 传入键的个数。直接调用 `client.eval` 时，第二个参数 `numkeys` 需要自己填写。用下面的命令可以单独复现实验。

```bash
redis-cli EVAL 'return {KEYS, ARGV}' 2 user:1 user:2 age 18 60
redis-cli EVAL 'return {KEYS, ARGV}' 1 user:1 user:2 age 18 60
```

Python 中的两次调用分别得到以下结果。观察第二行的 `user:2` 移到了哪里。

```text
numkeys=2  [['user:1', 'user:2'], ['age', '18', '60']]
numkeys=1  [['user:1'], ['user:2', 'age', '18', '60']]
```

## 3～4. 只传其中一组参数

| 调用 | 在 Lua 中观察什么 | 预期结果 |
| --- | --- | --- |
| `calculate(args=[2, 10])` | `#KEYS`、`type(ARGV[1])`、拼接、转数字求和 | `[0, 'string', '210', 12]` |
| `read_age(keys=[age_key])` | `KEYS[1]`、`redis.call('GET', KEYS[1])`、`#ARGV` | `[随机键名, '95', 0]` |

Lua 中的 `#` 用于取数组长度。这里省略的一组长度为 0。年龄键名由 Python 传入，年龄值要通过 `GET` 读取。对数字做大小比较前，先用 `tonumber` 转换，避免按字符串顺序比较。

## 5. 两个 Hash 键共用一个字段名

`demo_hash_fields` 把两个用户的 Redis 键名放在 `keys` 中，把 Hash 内部的字段名放在 `args` 中。两个 `HGET` 都可以使用同一个 `ARGV[1]`。

```lua
local field = ARGV[1]
local first = redis.call('HGET', KEYS[1], field)
local second = redis.call('HGET', KEYS[2], field)
return {first, second}
```

| Python 调用 | 返回值 |
| --- | --- |
| `read_field(keys=[alice, bob], args=["age"])` | `['18', '25']` |
| `read_field(keys=[bob, alice], args=["age"])` | `['25', '18']` |
| `read_field(keys=[alice, bob], args=["name"])` | `['Alice', 'Bob']` |

## 6. 一个年龄键搭配两个普通参数

沿用 [年龄上限实验](../demo-lua-age/README.md) 的场景，把增量和上限交给 Python 指定。`KEYS[1]` 是年龄键，`ARGV[1]` 是增量，`ARGV[2]` 是上限。Lua 检查加完后的年龄，超限时返回 0 并保留原值。

```python
increment_age(keys=[age_key], args=[3, 100])  # 95 加 3，返回 98
increment_age(keys=[age_key], args=[3, 100])  # 98 加 3 会超限，返回 0，仍为 98
increment_age(keys=[age_key], args=[2, 100])  # 98 加 2，返回 100
```

## 清理与常见问题

- 脚本逐项检查返回值。若手动修改参数做实验，请同步调整 `show` 的第三个参数，它代表预期结果。
- 遇到 `Connection refused` 时，检查 Redis 是否启动，以及 `REDIS_URL` 的地址和端口。可选的 `redis-cli` 命令默认连接本机 6379。
- 示例使用三个带随机前缀的测试键，均设置 60 秒过期时间，退出时由 `finally` 删除。如果专为本实验启动了容器，结束后可以停掉它。

```bash
docker compose -f demo-install-redis/docker-compose.yml stop redis
```
