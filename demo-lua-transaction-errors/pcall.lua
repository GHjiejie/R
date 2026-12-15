-- pcall 把 Redis 命令错误交给脚本。这里选择返回错误，保留已经执行的写入。
local left = redis.call('HINCRBY', KEYS[1], 'stock', -1)
local value = redis.pcall('GET', KEYS[2])
if type(value) == 'table' and value.err then
    return {'CAUGHT', value.err, left}
end
return {'OK', redis.call('HINCRBY', KEYS[1], 'stock', -1)}
