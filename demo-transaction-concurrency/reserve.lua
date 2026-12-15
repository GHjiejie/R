-- KEYS[1] 是本次活动的 Hash，ARGV[1] 是每次重试保持不变的订单号。
local field = 'order:' .. ARGV[1]
local values = redis.call('HMGET', KEYS[1], 'stock', field)
local stock, previous = values[1], values[2]

local function valid_count(value)
    return value and #value <= 9 and value:match('^%d+$')
end

-- 已成功的订单即使在售罄后重发，也要取回当时的余量。
if previous then
    if not valid_count(previous) then
        return redis.error_reply('invalid order receipt')
    end
    return {'replay', tonumber(previous)}
end
if not valid_count(stock) then
    return redis.error_reply('invalid stock')
end
if tonumber(stock) == 0 then
    return {'sold-out', 0}
end

-- 先做完校验，最后用一条命令同时更新库存和订单。
local remaining = tonumber(stock) - 1
redis.call('HSET', KEYS[1], 'stock', remaining, field, remaining)
return {'ok', remaining}
