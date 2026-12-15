import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transaction_labs.runtime import expect, run, standalone

if __package__:
    from .database import temporary_mysql
else:
    from database import temporary_mysql

KEY = "stock:1"


def read_sql(filename):
    return Path(__file__).with_name(filename).read_text(encoding="utf-8")


def experiment(ask):
    """MySQL 与 Redis · 单笔购买如何避免重复扣减，并在中断后恢复缓存？"""
    with temporary_mysql() as sql, standalone() as r:
        sql(read_sql("schema.sql"))
        r.set(KEY, 2)

        def state():
            row = sql("""
                SELECT stock, (SELECT COUNT(*) FROM orders),
                       (SELECT COUNT(*) FROM outbox WHERE delivered = FALSE)
                FROM inventory WHERE sku = 1;
            """)
            return (r.get(KEY), *map(int, row.split()))

        print("  后续每组数据依次为 Redis 缓存、MySQL 库存、成功订单数、待投递数")
        ask("1. Redis 先扣一件，MySQL 再扣一件并回滚。Redis 会随之恢复吗？")
        r.decr(KEY)
        sql("""
            START TRANSACTION;
            UPDATE inventory SET stock = stock - 1 WHERE sku = 1;
            INSERT INTO orders (order_id, sku) VALUES ('A', 1);
            ROLLBACK;
        """)
        expect("MySQL 回滚后", state(), ("1", 2, 0, 0))
        r.set(KEY, sql("SELECT stock FROM inventory WHERE sku = 1;"))
        expect("按数据库恢复实验初值", state(), ("2", 2, 0, 0))

        ask("2. 将扣减、订单与待办一起提交。模拟提交后尚未来得及删除缓存。")
        place_order = read_sql("place_order.sql")
        expect("新建订单 A", sql(place_order), "1")
        expect("缓存暂时过时", state(), ("2", 1, 1, 1))
        expect("重发 A 新建的订单数", sql(place_order), "0")
        expect("库存未重复扣减，待办仍只有一条", state(), ("2", 1, 1, 1))

        def deliver(*, interrupted):
            # 从 MySQL 重新获取待办。删除缓存成功后才能标记已处理。
            sku = sql("SELECT sku FROM outbox WHERE order_id = 'A' AND delivered = FALSE;")
            expect("待处理商品", sku, "1")
            deleted = r.delete(f"stock:{sku}")
            if not interrupted:
                sql("UPDATE outbox SET delivered = TRUE WHERE order_id = 'A';")
            return deleted

        ask("3. 第一次 DEL 成功后，若投递进程来不及确认，会留下什么？")
        expect("第一次删除的键数", deliver(interrupted=True), 1)
        expect("尚未确认的待办仍在", state(), (None, 1, 1, 1))

        ask("4. 再次投递这条删除任务，库存会再次扣减吗？")
        expect("重复删除的键数", deliver(interrupted=False), 0)
        expect("待办已确认", state(), (None, 1, 1, 0))
        if r.get(KEY) is None:
            r.set(KEY, sql("SELECT stock FROM inventory WHERE sku = 1;"))
        expect("下一次读取从 MySQL 回填", state(), ("1", 1, 1, 0))


if __name__ == "__main__":
    run(experiment)
