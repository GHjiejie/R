# 简单的redis事务示例
import os
from redis import Redis

# 设置 Redis 连接 URL
url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")

# 创建 Redis 连接实例
r = Redis.from_url(url, decode_responses=True, socket_timeout=5)

# 创建事务
with r.pipeline(transaction=True) as pipe:
    pipe.set("key1", "value1")
    pipe.set("key2", "value2")

    result = pipe.execute()

    print(result)
