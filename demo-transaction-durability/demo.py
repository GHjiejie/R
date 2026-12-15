import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transaction_labs.runtime import expect, redis_server, run


def restart_case(ask, mode, expected):
    aof = mode == "AOF always"
    with TemporaryDirectory(prefix="tx-disk-", dir="/tmp") as directory:
        with redis_server(directory, aof=aof) as (r, process):
            print(f"\n[{mode}] 仅操作临时目录 {directory}")
            r.set("stock", 2)
            if mode == "RDB 提交前":
                r.save()
            with r.pipeline(transaction=True) as pipe:
                pipe.decr("stock")
                pipe.set("order:A", "OK")
                expect("EXEC 返回", pipe.execute(), [1, True])
            if mode == "RDB 提交后":
                r.save()
            expect("中断前的库存和订单", r.mget("stock", "order:A"), ["1", "OK"])

            ask("现在强制停止本次实验的 Redis 进程，同一目录重启后能读到什么？")
            # 只对本次 Popen 返回的子进程发信号。绕过正常退出可能生成的快照。
            process.kill()
            process.wait(timeout=5)

        with redis_server(directory, aof=aof) as (restored, _):
            expect("重启后的库存和订单", restored.mget("stock", "order:A"), expected)


def experiment(ask):
    """事务持久性 · 比较四组相同的 EXEC 在进程异常退出后的恢复结果。"""
    for mode, expected in [
        ("关闭持久化", [None, None]),
        ("RDB 提交前", ["2", None]),
        ("RDB 提交后", ["1", "OK"]),
        ("AOF always", ["1", "OK"]),
    ]:
        restart_case(ask, mode, expected)


if __name__ == "__main__":
    run(experiment)
