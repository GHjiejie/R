-- 4. 一个公共上限，每个键再配一个增量。keys=[alice, bob]，args=[100, 3, 2]。
if #KEYS == 0 or #ARGV ~= #KEYS + 1 then
    return {'BAD_COUNT'}
end

-- 本例的年龄、上限和增量都在 0～100 之间，增量还必须大于 0。
local function parse_number(text)
    if not text or not text:match('^%d+$') then
        return nil
    end
    local value = tonumber(text)
    if value <= 100 then
        return value
    end
end

local limit = parse_number(ARGV[1])
if not limit then
    return {'BAD_LIMIT'}
end

-- 第一遍只读。ARGV[1] 已被上限占用，所以 KEYS[i] 对应 ARGV[i + 1]。
local seen = {}
local new_ages = {}
for i, key in ipairs(KEYS) do
    if seen[key] then
        return {'DUPLICATE_KEY', i}
    end
    seen[key] = true

    local step = parse_number(ARGV[i + 1])
    if not step or step == 0 then
        return {'BAD_STEP', i}
    end
    local age = parse_number(redis.call('HGET', key, 'age'))
    if not age then
        return {'BAD_AGE', i}
    end
    if age + step > limit then
        return {'OVER_LIMIT', i, age, step, limit}
    end
    new_ages[i] = age + step
end

-- 第二遍才写入。这样即使最后一个用户超限，前面的用户也不会被提前修改。
for i, key in ipairs(KEYS) do
    redis.call('HSET', key, 'age', new_ages[i])
end
return {'OK', new_ages}
