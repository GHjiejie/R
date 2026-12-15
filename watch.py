from redis import Redis
from redis.exceptions import WatchError

# 客户端 A
r1 = Redis(host="localhost", port=6379, db=0, decode_responses=True)

# 客户端 B
r2 = Redis(host="localhost", port=6379, db=0, decode_responses=True)

# 初始化数据
r1.set("test:age", 25)

with r1.pipeline() as pipe:
    try:
        # 客户端 A 开始监视
        pipe.watch("test:age")

        print("客户端 A 开始监视 age")

        # 客户端 A 读取数据
        age = int(pipe.get("test:age"))

        print("客户端 A 读取到年龄：", age)

        # 客户端 A 计算新值
        new_age = age + 1

        print("客户端 A 准备写入年龄：", new_age)

        # 模拟客户端 B 在此期间修改数据
        r2.set("test:age", 30)

        print("客户端 B 将年龄修改为 30")

        # 客户端 A 开启事务
        pipe.multi()

        pipe.set("test:age", new_age)

        # 尝试提交
        result = pipe.execute()

        print("客户端 A 事务执行成功：", result)

    except WatchError as e:
        print("客户端 A 事务执行失败")
        print("失败原因：", e)

print("Redis 最终年龄：", r1.get("test:age"))
