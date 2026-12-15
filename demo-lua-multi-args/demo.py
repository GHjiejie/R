"""Python 只负责加载脚本、传入参数和核对结果，数据操作由四个 Lua 文件完成。"""

import os
from pathlib import Path
from uuid import uuid4

from redis import Redis


def load_script(client, filename):
    source = Path(__file__).with_name(filename).read_text(encoding="utf-8")
    return client.register_script(source)


def check(label, actual, expected):
    print(f"  {label}  {actual!r}")
    if actual != expected:
        raise AssertionError(f"{label} 预期得到 {expected!r}")


def run(client, alice, bob):
    create_user = load_script(client, "create_user.lua")
    update_fields = load_script(client, "update_fields.lua")
    read_users = load_script(client, "read_users.lua")
    increment_ages = load_script(client, "increment_ages.lua")

    print("1. 固定参数和可选参数")
    result = create_user(keys=[alice], args=["Alice", 95])
    check("省略城市", result, ["OK", "Alice", 95, "未填写"])
    result = create_user(keys=[bob], args=["Bob", 98, "深圳"])
    check("指定城市", result, ["OK", "Bob", 98, "深圳"])

    print("2. 每两个参数组成一对字段和值")
    result = update_fields(keys=[alice], args=["city", "杭州", "hobby", "跑步"])
    check("传入两对，新增一个字段", result, ["OK", 2, 1])
    result = update_fields(keys=[alice], args=["city", "上海", "hobby"])
    check("最后一个字段缺值", result, ["BAD_PAIRS"])

    print("3. KEYS 决定行顺序，ARGV 决定列顺序")
    rows = read_users(keys=[alice, bob], args=["name", "age", "city", "hobby"])
    check("查询四列", rows, [["Alice", "95", "杭州", "跑步"], ["Bob", "98", "深圳", None]])
    rows = read_users(keys=[bob, alice], args=["city", "name"])
    check("交换用户并调整字段顺序", rows, [["深圳", "Bob"], ["杭州", "Alice"]])

    print("4. 共用一个上限，每个用户各有一个增量")
    result = increment_ages(keys=[alice, bob], args=[100, 3])
    check("缺少 Bob 的增量", result, ["BAD_COUNT"])
    result = increment_ages(keys=[alice, bob], args=[100, 3, 3])
    check("Bob 增加 3 岁会超限", result, ["OVER_LIMIT", 2, 98, 3, 100])
    rows = read_users(keys=[alice, bob], args=["age"])
    check("两人的年龄都没变", rows, [["95"], ["98"]])

    result = increment_ages(keys=[alice, bob], args=[100, 3, 2])
    check("Alice 加 3，Bob 加 2", result, ["OK", [98, 100]])
    rows = read_users(keys=[alice, bob], args=["age"])
    check("读取实际保存的年龄", rows, [["98"], ["100"]])


def main():
    url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    prefix = f"demo:lua:multi:{uuid4().hex}"
    alice, bob = f"{prefix}:alice", f"{prefix}:bob"
    with Redis.from_url(url, decode_responses=True, socket_timeout=5) as client:
        try:
            run(client, alice, bob)
        finally:
            client.delete(alice, bob)


if __name__ == "__main__":
    main()
