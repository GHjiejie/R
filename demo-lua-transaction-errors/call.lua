-- 第一条扣减已生效。活动状态错误地存成了 Hash，GET 会抛出 WRONGTYPE。
redis.call('HINCRBY', KEYS[1], 'stock', -1)
redis.call('GET', KEYS[2])
return redis.call('HINCRBY', KEYS[1], 'stock', -1)
