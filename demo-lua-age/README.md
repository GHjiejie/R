# Redis Lua 实验：年龄最多增加到 100

让多个客户端同时对同一个 String 键执行“年龄小于 100 就加 1”。[increment_age.lua](./increment_age.lua) 在 Redis 内连续完成读取、判断和 `INCR`，其他客户端的命令无法插入这三个步骤之间。两个请求同时遇到 99 岁的用户时，先执行的请求返回 100，后一个读到 100 并返回 0。

## 用 redis-cli 观察边界

在仓库根目录运行命令，需要 `redis-cli` 和本机 6379 端口上的单机测试 Redis。若使用仓库的 Docker Compose 配置，可先启动 Redis。

```bash
docker compose -f demo-install-redis/docker-compose.yml up -d redis
```

用一个新的临时键模拟初始年龄 99。下面两次调用使用同一个键，`KEYS[1]` 就是传给脚本的键名。

```bash
age_key="demo:lua:age:manual:$$"
redis-cli SET "$age_key" 99 EX 60
redis-cli --eval demo-lua-age/increment_age.lua "$age_key"
redis-cli --eval demo-lua-age/increment_age.lua "$age_key"
redis-cli GET "$age_key"
redis-cli DEL "$age_key"
```

两次脚本调用依次返回 `100`、`0`，最后读到的年龄是 `100`。`INCR` 保留键已有的过期时间。

| 脚本读取的值 | 返回值 | 对键的操作 |
| --- | --- | --- |
| 0～99 的整数 | 加一后的年龄 | 执行一次 `INCR` |
| 100 或更大的整数 | 0 | 保留原值 |
| 键缺失、负数、小数、带前导零的多位数或其他非整数字符串 | −1 | 跳过写入 |

## 并发执行 1,000 次

[demo.py](./demo.py) 使用项目已有的 redis-py 依赖，通过 `register_script` 调用同一个 Lua 文件。需要 Python 3.9+ 和 `uv`。默认连接 `redis://127.0.0.1:6379/0`，也可通过 `REDIS_URL` 指定测试实例。

```bash
uv run --locked python demo-lua-age/demo.py
```

脚本用 32 个工作线程向同一个键提交 1,000 次请求，并检查成功返回的年龄恰好覆盖 26～100，每个值只出现一次。预期输出如下。

```text
初始年龄 25，请求 1000 次
成功自增 75 次，达到上限 925 次，最终年龄 100
```

## 清理与常见问题

Python 示例使用随机键，结束时自动删除。手动实验的最后一条命令删除临时键。两个实验都设置了 60 秒过期时间。若为本次实验单独启动了 Redis，可在结束后停止它。

```bash
docker compose -f demo-install-redis/docker-compose.yml stop redis
```

如果脚本返回 `-1`，先检查年龄键是否存在、是否已经到期，以及值的格式。若收到 `WRONGTYPE`，请用 `TYPE` 确认传入的是 String 键。
