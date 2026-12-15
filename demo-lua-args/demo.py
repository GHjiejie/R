"""六个小实验，观察 redis-py 的 keys、args 在 Lua 中如何按位置取值。"""

import os
from uuid import uuid4

from redis import Redis


def show(label, result, expected):
    print(f"  {label}  {result!r}")
    if result != expected:
        raise AssertionError(f"{label} 预期得到 {expected!r}")


def demo_positions(client):
    print("1. 原样返回两组参数，观察下标和类型")
    source = "return {KEYS, ARGV}"
    echo = client.register_script(source)
    keys = ["user:1", "user:2"]
    args = ["age", 18, 60]
    lua_keys, lua_args = echo(keys=keys, args=args)

    for i, value in enumerate(lua_keys):
        print(f"  keys[{i}] = {keys[i]!r}  对应  KEYS[{i + 1}] = {value!r}")
    for i, value in enumerate(lua_args):
        print(f"  args[{i}] = {args[i]!r}  对应  ARGV[{i + 1}] = {value!r}")

    print("2. 手写 EVAL，只改变 numkeys，观察两组参数的分界")
    two_keys = client.eval(source, 2, *keys, *args)
    one_key = client.eval(source, 1, *keys, *args)
    show("numkeys=2", two_keys, [keys, ["age", "18", "60"]])
    show("numkeys=1", one_key, [["user:1"], ["user:2", "age", "18", "60"]])
    if [lua_keys, lua_args] != two_keys:
        raise AssertionError("register_script 和 EVAL 的参数分组不一致")


def demo_args_only(client):
    print("3. 只传 args，比较字符串拼接和数字相加")
    calculate = client.register_script("""
        local a, b = ARGV[1], ARGV[2]
        return {#KEYS, type(a), a .. b, tonumber(a) + tonumber(b)}
    """)
    result = calculate(args=[2, 10])
    show("键数、类型、拼接、相加", result, [0, "string", "210", 12])


def demo_keys_only(client, age_key):
    print("4. age_key 只传一个键，比较键名和键中保存的值", age_key)
    print("4. 只传 keys，比较键名和键中保存的值")
    read_age = client.register_script("""
        return {KEYS[1], redis.call('GET', KEYS[1]), #ARGV}
    """)
    result = read_age(keys=[age_key])
    show("result", result, [age_key, "95", 0])
    # show("键名、键值、普通参数个数", result, [age_key, "95", 0])


def demo_hash_fields(client, alice, bob):
    print("5. 两个 Hash 键共用一个字段名")
    read_field = client.register_script("""
        local field = ARGV[1]
        local first = redis.call('HGET', KEYS[1], field)
        local second = redis.call('HGET', KEYS[2], field)
        return {first, second}
    """)
    show("原顺序", read_field(keys=[alice, bob], args=["age"]), ["18", "25"])
    show("交换键", read_field(keys=[bob, alice], args=["age"]), ["25", "18"])
    show("换字段", read_field(keys=[alice, bob], args=["name"]), ["Alice", "Bob"])


def demo_age_limit(client, age_key):
    print("6. 一个年龄键，两个普通参数，依次传入增量和上限")
    increment_age = client.register_script("""
        local age = tonumber(redis.call('GET', KEYS[1]))
        local step = tonumber(ARGV[1])
        local limit = tonumber(ARGV[2])
        if not age or not step or not limit or step < 1 or step % 1 ~= 0 then
            return -1
        end
        if age + step > limit then
            return 0
        end
        return redis.call('INCRBY', KEYS[1], step)
    """)
    show("95 加 3", increment_age(keys=[age_key], args=[3, 100]), 98)
    show("98 加 3 会超限", increment_age(keys=[age_key], args=[3, 100]), 0)
    show("98 加 2 正好达标", increment_age(keys=[age_key], args=[2, 100]), 100)
    show("最终年龄", client.get(age_key), "100")


def main():
    url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    prefix = f"demo:lua:args:{uuid4().hex}"
    age_key, alice, bob = f"{prefix}:age", f"{prefix}:alice", f"{prefix}:bob"
    with Redis.from_url(url, decode_responses=True, socket_timeout=5) as client:
        demo_positions(client)
        demo_args_only(client)
        try:
            with client.pipeline() as pipe:
                pipe.set(age_key, 95, ex=60)
                pipe.hset(alice, mapping={"name": "Alice", "age": 18})
                pipe.expire(alice, 60)
                pipe.hset(bob, mapping={"name": "Bob", "age": 25})
                pipe.expire(bob, 60)
                pipe.execute()
            demo_keys_only(client, age_key)
            demo_hash_fields(client, alice, bob)
            demo_age_limit(client, age_key)
        finally:
            client.delete(age_key, alice, bob)


if __name__ == "__main__":
    main()
