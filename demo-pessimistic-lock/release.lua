-- KEYS[1] 是锁键，ARGV[1] 是本次加锁的 token。
if redis.call('GET', KEYS[1]) ~= ARGV[1] then
    return 0
end
return redis.call('DEL', KEYS[1])
