-- 2. 参数两两成组。keys=[alice]，args=["city", "杭州", "hobby", "跑步"]。
if #KEYS ~= 1 or #ARGV == 0 or #ARGV % 2 ~= 0 then
    return {'BAD_PAIRS'}
end
if redis.call('EXISTS', KEYS[1]) == 0 then
    return {'NO_USER'}
end

-- i 依次取 1、3、5……，每次检查一个字段及其对应的值。
for i = 1, #ARGV, 2 do
    local field = ARGV[i]
    local value = ARGV[i + 1]
    -- 年龄交给增龄脚本处理，防止直接修改时绕过上限检查。
    if field == '' or field == 'age' or value == '' then
        return {'BAD_PAIR', i}
    end
end

-- 所有参数通过检查后，展开为 HSET key field1 value1 field2 value2 ...
local added = redis.call('HSET', KEYS[1], unpack(ARGV))
return {'OK', #ARGV / 2, added}
