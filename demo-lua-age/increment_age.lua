-- KEYS[1] 是年龄键。成功返回新年龄，达到上限返回 0，缺失或格式无效返回 -1。
local key = KEYS[1]
local value = redis.call('GET', key)

-- INCR 接受 0 或不带前导零的正整数作为非负年龄。
if not value or (value ~= '0' and not value:match('^[1-9]%d*$')) then
    return -1
end

if tonumber(value) >= 100 then
    return 0
end

return redis.call('INCR', key)
