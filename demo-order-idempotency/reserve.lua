-- 一个商品的活动 Hash。ARGV 依次为订单号、用户标识、件数。
local key, order, user = KEYS[1], ARGV[1], ARGV[2]
local qty = tonumber(ARGV[3])
if not order or order == '' or not user or user == '' or
   not qty or qty < 1 or qty > 999999 or qty % 1 ~= 0 then
    return redis.error_reply('invalid request')
end

local receipt = 'order:' .. order
local previous = redis.call('HGET', key, receipt)
if previous then
    local old = cjson.decode(previous)
    if old.user ~= user or old.qty ~= qty then
        return {'CONFLICT'}
    end
    return {'REPLAY', old.result, old.left}
end

local stock = tonumber(redis.call('HGET', key, 'stock'))
if not stock or stock < 0 or stock > 999999999 or stock % 1 ~= 0 then
    return redis.error_reply('invalid stock')
end
local buyer = 'buyer:' .. user
local result = 'OK'
if redis.call('HEXISTS', key, buyer) == 1 then
    result = 'LIMIT'
elseif stock < qty then
    result = 'INSUFFICIENT'
else
    stock = stock - qty
end

-- 这个实验约定每个请求的第一次业务结果都保留，包括拒绝结果。
local data = cjson.encode({user=user, qty=qty, result=result, left=stock})
if result == 'OK' then
    redis.call('HSET', key, 'stock', stock, buyer, order, receipt, data)
else
    redis.call('HSET', key, receipt, data)
end
return {'NEW', result, stock}
