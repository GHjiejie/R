-- 先检查活动状态和库存。读取或计算失败时还没有发生写入。
if redis.call('GET', KEYS[2]) ~= 'open' then
    return 'CLOSED'
end
local stock = tonumber(redis.call('HGET', KEYS[1], 'stock'))
if not stock or stock < 2 then
    return 'INSUFFICIENT'
end
return redis.call('HINCRBY', KEYS[1], 'stock', -2)
