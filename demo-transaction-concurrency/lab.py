"""提供真实 Redis 连接，并隔离各次实验的数据。"""

import os
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import ConnectionError
from redis.retry import Retry


@contextmanager
def open_redis():
    options = dict(
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=5,
        retry=Retry(NoBackoff(), 0),  # 不让客户端自动重发演示中的写命令
    )
    url = os.getenv("REDIS_URL")
    if url:
        with Redis.from_url(url, **options) as client:
            client.ping()
            yield client
        return

    executable = shutil.which("redis-server")
    if not executable:
        raise RuntimeError("未找到 redis-server，请安装 Redis 或设置 REDIS_URL。")

    # 使用短路径，避免超过 macOS 的 Unix socket 路径长度限制。
    with TemporaryDirectory(prefix="redis-tx-", dir="/tmp") as directory:
        socket = Path(directory) / "redis.sock"
        log = Path(directory) / "redis.log"
        command = [
            executable,
            "--port",
            "0",
            "--unixsocket",
            str(socket),
            "--unixsocketperm",
            "700",
            "--dir",
            directory,
            "--logfile",
            str(log),
            "--save",
            "",
            "--appendonly",
            "no",
        ]
        with subprocess.Popen(command, stdout=subprocess.DEVNULL) as server:
            try:
                with Redis(unix_socket_path=str(socket), **options) as client:
                    deadline = time.monotonic() + 5
                    while True:
                        if server.poll() is not None:
                            detail = (
                                log.read_text().strip() if log.exists() else "请检查 redis-server"
                            )
                            raise RuntimeError(f"临时 Redis 启动失败，{detail}")
                        try:
                            client.ping()
                            break
                        except ConnectionError:
                            if time.monotonic() >= deadline:
                                raise RuntimeError("等待临时 Redis 启动超时。") from None
                            time.sleep(0.02)
                    yield client
            finally:
                if server.poll() is None:
                    server.terminate()


@contextmanager
def raw_client(client):
    """逐条发送 MULTI 等原始命令时，避免把未结束的事务带回连接池。"""
    with client.client() as conn:
        try:
            yield conn
        finally:
            # 包括在 EXEC / DISCARD 前中断的情况，断开这条专用连接会放弃队列。
            conn.connection.disconnect()


@contextmanager
def new_sale(client, stock):
    key = f"demo:tx:{uuid4().hex}"
    try:
        with client.pipeline(transaction=True) as pipe:
            pipe.hset(key, "stock", stock)
            pipe.expire(key, 300)
            pipe.execute()
        yield key
    finally:
        client.delete(key)
