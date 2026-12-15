"""启动与回收独立的 MySQL 8.4 容器。SQL 通过容器内的 mysql 客户端传入。"""

import os
import secrets
import shutil
import subprocess
import time
from contextlib import contextmanager
from uuid import uuid4


@contextmanager
def temporary_mysql():
    if not shutil.which("docker"):
        raise RuntimeError("需要 Docker 和正在运行的 Docker 引擎。")
    name = f"tx-mysql-{uuid4().hex[:12]}"
    secret = secrets.token_urlsafe(24)
    print(f"  启动临时容器 {name}，首次运行可能需要拉取 mysql:8.4", flush=True)
    container = subprocess.check_output(
        [
            "docker",
            "run",
            "--detach",
            "--rm",
            "--name",
            name,
            "--network",
            "none",
            "--tmpfs",
            "/var/lib/mysql",
            "--env",
            "MYSQL_ROOT_PASSWORD",
            "--env",
            "MYSQL_DATABASE=shop",
            "mysql:8.4",
            "--skip-networking",
            "--mysqlx=0",
        ],
        env={**os.environ, "MYSQL_ROOT_PASSWORD": secret},
        text=True,
    ).strip()

    def sql(statement):
        # 初始化阶段有一次临时 mysqld 启停。等待 PID 1 成为正式服务再执行 SQL。
        command = (
            'test "$(cat /proc/1/comm)" = mysqld && '
            "exec mysql --protocol=socket --user=root --batch --raw --skip-column-names shop"
        )
        result = subprocess.run(
            ["docker", "exec", "-i", "--env", "MYSQL_PWD", container, "sh", "-c", command],
            input=statement,
            text=True,
            capture_output=True,
            timeout=15,
            env={**os.environ, "MYSQL_PWD": secret},
        )
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "MySQL 正在初始化")
        return result.stdout.strip()

    try:
        deadline = time.monotonic() + 90
        while True:
            try:
                print("  MySQL 版本", sql("SELECT VERSION();"))
                break
            except RuntimeError as exc:
                if time.monotonic() > deadline or "No such container" in str(exc):
                    raise RuntimeError(f"无法启动 MySQL，{exc}") from exc
                time.sleep(0.5)
        yield sql
    finally:
        # 使用 docker run 返回的唯一 ID，避免影响同一台机器上的其他容器。
        subprocess.run(
            ["docker", "rm", "--force", container], check=True, stdout=subprocess.DEVNULL
        )
