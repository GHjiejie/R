-- KEYS[1] 是锁键，KEYS[2] 是库存键。只有当前持锁者可以扣减。
if redis.call('GET', KEYS[1]) ~= ARGV[1] then
    return false
end
-- 缺少库存或已经售罄时返回 -1，避免 DECR 把库存扣成负数。
local stock = tonumber(redis.call('GET', KEYS[2]))
if not stock or stock <= 0 then
    return -1
end
return redis.call('DECR', KEYS[2])
