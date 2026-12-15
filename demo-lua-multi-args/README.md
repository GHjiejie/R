# Redis Lua 多参数实验

给 Alice 和 Bob 分别增加 3 岁和 2 岁，两人的年龄上限都是 100。如何只用一次脚本调用传入两个键、一个公共上限和两个独立增量？

```python
increment_ages(keys=[alice, bob], args=[100, 3, 2])
```

这个实验接着 [KEYS 和 ARGV 入门](../demo-lua-args/README.md) 展开。[demo.py](./demo.py) 加载四个独立的 Lua 文件，依次传参、核对返回值并清理测试键。每个 Lua 文件都可以用 `redis-cli` 单独调用。

## 运行

准备 Python 3.9+、`uv` 和一个单机测试 Redis。在仓库根目录执行以下命令。默认地址为 `redis://127.0.0.1:6379/0`，可以通过环境变量 `REDIS_URL` 指定其他测试实例。

```bash
uv run --locked python demo-lua-multi-args/demo.py
```

如果还没有启动 Redis，可以先使用项目自带的 Docker Compose 配置。

```bash
docker compose -f demo-install-redis/docker-compose.yml up -d redis
```

## 1. 固定位置与可选参数

[create_user.lua](./create_user.lua) 将 `KEYS[1]` 作为用户的 Hash 键，按顺序读取姓名、年龄和城市。年龄通过 `tonumber` 转成数字。省略城市时，`ARGV[3]` 为 `nil`，表达式 `ARGV[3] or '未填写'` 会采用默认值。

```python
create_user(keys=[alice], args=["Alice", 95])         # ['OK', 'Alice', 95, '未填写']
create_user(keys=[bob], args=["Bob", 98, "深圳"])     # ['OK', 'Bob', 98, '深圳']
```

## 2. 每两个参数组成一对

[update_fields.lua](./update_fields.lua) 接收任意组字段和值。下面这次调用更新已有的 `city`，新增 `hobby`。

```python
update_fields(keys=[alice], args=["city", "杭州", "hobby", "跑步"])
```

| 循环变量 `i` | 字段 `ARGV[i]` | 值 `ARGV[i + 1]` |
| --- | --- | --- |
| 1 | `city` | `杭州` |
| 3 | `hobby` | `跑步` |

`#ARGV % 2` 用来检查是否缺值。Lua 每次向前移动两个位置，检查完所有字段后，用 `unpack(ARGV)` 将数组展开为 `HSET` 的多个参数。返回的 `['OK', 2, 1]` 表示传入两对参数，其中一个字段是新增的。直接更新 `age` 会被拒绝，年龄由第 4 个脚本处理。

## 3. 多个用户共用同一组字段

[read_users.lua](./read_users.lua) 用 `ipairs(KEYS)` 按顺序遍历用户，对每个用户执行一次 `HMGET`。调换 `keys` 的顺序会交换行，调换 `args` 的顺序会交换列。

```python
read_users(keys=[alice, bob], args=["name", "age", "city", "hobby"])
# [['Alice', '95', '杭州', '跑步'], ['Bob', '98', '深圳', None]]

read_users(keys=[bob, alice], args=["city", "name"])
# [['深圳', 'Bob'], ['杭州', 'Alice']]
```

Bob 没有设置 `hobby`，Python 收到的对应位置是 `None`。`HMGET` 取回的年龄是字符串，做数值计算时需要转换。

## 4. 一个公共参数和每人一个独立参数

[increment_ages.lua](./increment_ages.lua) 先检查 `#ARGV == #KEYS + 1`。公共上限占用 `ARGV[1]`，所以第 `i` 个用户的增量是 `ARGV[i + 1]`。

| 用户 | 当前年龄 | 公共上限 | 本人增量 | 计算结果 |
| --- | ---: | --- | --- | ---: |
| `KEYS[1]` Alice | 95 | `ARGV[1] = "100"` | `ARGV[2] = "3"` | 98 |
| `KEYS[2]` Bob | 98 | `ARGV[1] = "100"` | `ARGV[3] = "2"` | 100 |

Python 依次尝试以下三次调用，并通过第 3 个脚本回读年龄。

| 传入的 `args` | 脚本返回值 | 操作后的年龄 |
| --- | --- | --- |
| `[100, 3]` | `['BAD_COUNT']`，少了一个增量 | 95、98 |
| `[100, 3, 3]` | `['OVER_LIMIT', 2, 98, 3, 100]`，第 2 人原有 98 岁，加 3 会超过 100 | 95、98 |
| `[100, 3, 2]` | `['OK', [98, 100]]` | 98、100 |

**为什么要遍历两次？** Redis 执行 Lua 脚本时，其他客户端的命令无法插入，但提前返回或运行时报错不会自动撤销已经完成的写入。第一遍循环只读取和计算，检查参数、重复键及年龄上限。全部通过后，第二遍才执行 `HSET`。因此 Bob 超限时，Alice 仍为 95 岁。

## 用 redis-cli 调试独立脚本

以下命令使用本机 6379 端口的测试 Redis。请在仓库根目录的同一个终端里依次运行。逗号前后各留一个空格，左侧传 `KEYS`，右侧传 `ARGV`。

```bash
prefix="demo:lua:multi:manual:$$"
alice="$prefix:alice"
bob="$prefix:bob"
redis-cli --eval demo-lua-multi-args/create_user.lua "$alice" , Alice 95
redis-cli --eval demo-lua-multi-args/create_user.lua "$bob" , Bob 98 深圳
redis-cli --eval demo-lua-multi-args/update_fields.lua "$alice" , city 杭州 hobby 跑步
redis-cli --eval demo-lua-multi-args/read_users.lua "$alice" "$bob" , name age city hobby
redis-cli --eval demo-lua-multi-args/increment_ages.lua "$alice" "$bob" , 100 3 3
redis-cli --eval demo-lua-multi-args/increment_ages.lua "$alice" "$bob" , 100 3 2
redis-cli --eval demo-lua-multi-args/read_users.lua "$alice" "$bob" , name age
redis-cli DEL "$alice" "$bob"
```

## 清理与常见问题

- Python 示例使用随机键名，结束时自动删除两个键。手动实验用最后一条 `DEL` 清理。两种方式创建的键都在 60 秒后过期。
- 收到 `BAD_AGE` 时，检查用户键是否过期、`age` 字段是否存在且为 0～100 的整数。手动调试超时后重新创建两个用户即可。
- 收到 `BAD_STEP` 或 `DUPLICATE_KEY` 时，返回值的第二项给出出错用户在 `KEYS` 中的位置。请使用正整数增量，且每个键只传一次。
- 如果专为本实验启动了容器，结束后可以运行 `docker compose -f demo-install-redis/docker-compose.yml stop redis`。
