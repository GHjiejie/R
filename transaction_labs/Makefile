REDIS_LABS := demo-order-idempotency demo-transaction-timeout demo-watch-multi-key \
              demo-lua-transaction-errors demo-transaction-durability demo-cluster-transactions

.PHONY: all redis test $(REDIS_LABS) demo-redis-mysql-consistency
all: redis demo-redis-mysql-consistency
redis: $(REDIS_LABS)
test: all

$(REDIS_LABS) demo-redis-mysql-consistency:
	@echo
	@echo "=== $@ ==="
	@$(MAKE) -C ../$@ run
