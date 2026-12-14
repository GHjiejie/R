from redis import Redis
from redis.exceptions import RedisError

# 创建 Redis 客户端
r = Redis(host="localhost", port=6379, db=0, decode_responses=True)

# 测试是否连接成功
try:
    r.ping()
except RedisError as exc:
    raise SystemExit(f"Redis 连接失败：{exc}") from None
print("Redis 连接成功")


r.set("name", "zhengjie")
r.set("sex", "male")
r.set("age", 18)


# 显示redis里面的所有数据
print(r.keys("*"))
