import os
from redis import Redis
from redis.exceptions import ResponseError


# 设置 Redis 连接 URL
url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
# 创建 Redis 连接实例
r = Redis.from_url(url, decode_responses=True, socket_timeout=5)

# 先将数据全部清空
# r.flushdb()


# with r.pipeline() as pipe:
#     try:
#         pipe.set("name", "zhengjie")
#         pipe.set("sex", "male")
#         # pipe.execute_command("SET", "age")
#         pipe.set("age", "25")
#         pipe.incr("name")
#         result = pipe.execute()
#         print(result)
#     except ResponseError as e:
#         print("An error occurred:", e)
#         result = pipe.execute()
#         print("Error occurred, result:", result)

# 直接取消这个事务
with r.pipeline() as pipe:
    try:
        pipe.set("name", "zhengjie")
        pipe.set("sex", "male")
        # pipe.execute_command("SET", "age")
        pipe.set("age", "25")

        # view command stack
        print("Command stack:", pipe.command_stack)
        result = pipe.execute()

        # view command stack after execute
        print("Command stack after execute:", pipe.command_stack)
        print(result)

    except ResponseError as e:
        print("An error occurred:", e)
        result = pipe.execute()
        print("Error occurred, result:", result)

print(r.get("name"))
print(r.get("sex"))
print(r.get("age"))
