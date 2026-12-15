"""七个实验共用的进程管理和交互入口。只操作由本次运行启动的实例。"""

import argparse
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import ConnectionError, RedisError
from redis.retry import Retry


def expect(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label} 预期 {expected!r}，实际 {actual!r}")
    print(f"  {label}  {actual}")


def run(experiment):
    parser = argparse.ArgumentParser(description=experiment.__doc__)
    parser.add_argument("--step", action="store_true", help="每个问题前暂停，回车继续")
    args = parser.parse_args()

    def question(text):
        print(f"\n{text}", flush=True)
        if args.step:
            input("  先猜结果，按回车继续 > ")

    try:
        print(experiment.__doc__, flush=True)
        experiment(question)
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("实验已中断。") from None
    except (RuntimeError, RedisError, OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"实验未完成，{exc}") from None
    print("\n校验通过，已清理本次实验环境。")


@contextmanager
def redis_server(directory, *, port=0, bus_port=None, aof=False):
    """独立目录可在重启时复用。仅 Cluster 节点监听本机 TCP 端口。"""
    executable = shutil.which("redis-server")
    if not executable:
        raise RuntimeError("未找到 redis-server，请安装 Redis 并加入 PATH。")
    directory = Path(directory)
    directory.mkdir(exist_ok=True)
    socket = directory / "redis.sock"
    log = directory / "redis.log"
    options = {
        "bind": "127.0.0.1",
        "port": port,
        "dir": directory,
        "logfile": log,
        "save": "",
        "appendonly": "yes" if aof else "no",
        "appendfsync": "always" if aof else "everysec",
    }
    if bus_port is not None:
        options.update(
            {
                "cluster-enabled": "yes",
                "cluster-config-file": "nodes.conf",
                "cluster-port": bus_port,
                "cluster-announce-ip": "127.0.0.1",
                "cluster-node-timeout": 3000,
            }
        )
        address = dict(host="127.0.0.1", port=port)
    else:
        options.update(unixsocket=socket, unixsocketperm="700")
        address = dict(unix_socket_path=str(socket))

    cmd = [executable]
    for option, value in options.items():
        cmd.extend([f"--{option}", str(value)])
    with subprocess.Popen(cmd) as server:
        try:
            with Redis(
                **address,
                decode_responses=True,
                socket_timeout=3,
                socket_connect_timeout=1,
                retry=Retry(NoBackoff(), 0),
            ) as client:
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline and server.poll() is None:
                    try:
                        if client.info("server")["process_id"] == server.pid:
                            break
                    except ConnectionError:
                        pass
                    time.sleep(0.03)
                else:
                    detail = log.read_text()[-800:] if log.exists() else "请检查 redis-server"
                    raise RuntimeError(f"Redis 启动失败，{detail}")
                yield client, server
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    server.kill()


@contextmanager
def standalone():
    # macOS 默认临时目录可能超过 Unix socket 路径长度限制。
    with (
        TemporaryDirectory(prefix="tx-", dir="/tmp") as directory,
        redis_server(directory) as (client, _),
    ):
        print(f"  运行期间可在另一终端观察数据  redis-cli -s {directory}/redis.sock")
        yield client
