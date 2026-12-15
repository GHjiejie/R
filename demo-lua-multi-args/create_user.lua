-- 1. 固定位置和可选参数。keys=[alice]，args=["Alice", 95, "杭州"]。
if #KEYS ~= 1 or (#ARGV ~= 2 and #ARGV ~= 3) then
    return {'BAD_COUNT'}
end

local key = KEYS[1]
local name = ARGV[1]
local age = tonumber(ARGV[2])
local city = ARGV[3] or '未填写'

if name == '' or not ARGV[2]:match('^%d+$') or age > 100 then
    return {'BAD_USER'}
end
if redis.call('EXISTS', key) == 1 then
    return {'USER_EXISTS'}
end

redis.call('HSET', key, 'name', name, 'age', age, 'city', city)
redis.call('EXPIRE', key, 60)
return {'OK', name, age, city}
