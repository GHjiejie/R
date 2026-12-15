
-- 3. 多个键共用一组字段。keys=[alice, bob]，args=["name", "age", "city"]。
if #KEYS == 0 or #ARGV == 0 then
    return {'BAD_COUNT'}
end

local rows = {}
for i, key in ipairs(KEYS) do
    -- 每个用户占一行。HMGET 按 ARGV 的顺序返回各列，保留缺失字段的位置。
    rows[i] = redis.call('HMGET', key, unpack(ARGV))
end
return rows
