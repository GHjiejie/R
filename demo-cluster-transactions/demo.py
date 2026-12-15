import socket
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from redis.exceptions import ClusterCrossSlotError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transaction_labs.runtime import expect, redis_server, run

SLOTS = [(0, 5460), (5461, 10922), (10923, 16383)]


def available_ports():
    # 同时申请六个临时端口，三个供客户端使用，另三个用于集群总线。
    with ExitStack() as stack:
        ports = []
        for _ in range(6):
            sock = stack.enter_context(socket.socket())
            sock.bind(("127.0.0.1", 0))
            ports.append(sock.getsockname()[1])
        return ports


@contextmanager
def cluster():
    with TemporaryDirectory(prefix="tx-cluster-", dir="/tmp") as root, ExitStack() as stack:
        ports = available_ports()
        nodes = []
        for i, (low, high) in enumerate(SLOTS):
            client, _ = stack.enter_context(
                redis_server(Path(root) / str(i), port=ports[i], bus_port=ports[i + 3])
            )
            client.execute_command("CLUSTER", "ADDSLOTSRANGE", low, high)
            nodes.append(client)
            print(f"  节点 {i + 1}  127.0.0.1:{ports[i]}  槽 {low}～{high}", flush=True)
        for i in (1, 2):
            nodes[0].execute_command("CLUSTER", "MEET", "127.0.0.1", ports[i], ports[i + 3])

        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            info = [n.execute_command("CLUSTER INFO") for n in nodes]
            if all(
                node["cluster_state"] == "ok"
                and int(node["cluster_slots_ok"]) == 16384
                and int(node["cluster_size"]) == 3
                for node in info
            ):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("集群未在 20 秒内就绪，请检查本机回环网络和 Redis 版本。")
        yield nodes


def transaction(r, stock, order):
    with r.pipeline(transaction=True) as pipe:
        pipe.decr(stock)
        pipe.set(order, "OK")
        return pipe.execute()


def script(r, stock, order):
    return r.eval("return redis.call('MGET', KEYS[1], KEYS[2])", 2, stock, order)


def experiment(ask):
    """Redis Cluster · 同一个节点上的两个键能一起提交吗？"""
    with cluster() as nodes:
        for tagged in (False, True):
            suffix = "{1001}" if tagged else "1001"
            stock, order = f"stock:{suffix}", f"order:{suffix}"
            slots = [nodes[0].execute_command("CLUSTER", "KEYSLOT", k) for k in (stock, order)]
            owners = [next(i for i, (lo, hi) in enumerate(SLOTS) if lo <= s <= hi) for s in slots]
            expect(f"{stock} 和 {order} 的槽号", slots, [15391, 15391] if tagged else [3197, 241])
            expect("两个键是否归同一节点", owners[0] == owners[1], True)
            r = nodes[owners[0]]
            r.set(stock, 2)
            ask(
                "加入哈希标签后再执行事务和脚本，能成功吗？"
                if tagged
                else "两个键都在第一个主节点，槽不同。事务和脚本能执行吗？"
            )
            if not tagged:
                for label, operation in [("MULTI/EXEC", transaction), ("Lua", script)]:
                    try:
                        operation(r, stock, order)
                    except ClusterCrossSlotError:
                        print(f"  {label} 收到 CROSSSLOT")
                    else:
                        raise AssertionError(f"{label} 应拒绝跨槽操作")
                # 跨槽时连一次 MGET 都不能用，分别读取以核对有无部分写入。
                expect("两次 GET 的结果", [r.get(stock), r.get(order)], ["2", None])
            else:
                expect("EXEC 的结果", transaction(r, stock, order), [1, True])
                expect("Lua 回读库存和订单", script(r, stock, order), ["1", "OK"])


if __name__ == "__main__":
    run(experiment)
