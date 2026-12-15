# 热门文章阅读量

打开一篇文章，阅读量增加 1。刷新浏览器再增加 1。这个示例用 Redis Sorted Set 同时保存 6 篇文章的累计阅读量（PV）和排名，可以观察多个请求同时访问一篇文章时的结果。

## 启动

需要 Python 3.9 或更高版本、uv、Make 和可连接的 Redis。以下命令都在仓库根目录执行。Redis 默认地址为 `redis://127.0.0.1:6379/0`。

```bash
# 本机已有 Redis 时可直接执行
make -C article dev
```

打开 [热门文章](http://127.0.0.1:8010/) 或 [API 文档](http://127.0.0.1:8010/docs)。FastAPI 在同一端口提供前端静态文件和后端接口。Makefile 复用仓库的 Python 依赖，uv 额外加载 Markdown 渲染库，前端无需安装 Node.js。

如果还没有 Redis，可使用仓库已有的 Compose 配置启动 Redis，再执行上面的启动命令。

```bash
docker compose -f demo-install-redis/docker-compose.yml up -d redis
```

需要更换地址或端口时，可按实际环境覆盖默认值。

```bash
REDIS_URL=redis://127.0.0.1:6380/0 make -C article dev PORT=8011
```

安装了 `screen` 时也可以选择后台启动。前台和后台方式选一种即可。

```bash
screen -dmS redis-article-demo make -C article dev
```

## 验证阅读量

1. 首次打开榜单时，未读文章显示 0。点开 [文章 1](http://127.0.0.1:8010/?id=1)，正文标题下出现“本次 +1”。
2. 刷新浏览器，阅读量变为 2。返回榜单、搜索、点击“同步读数”或等待页面每 5 秒自动同步，都不会增加阅读量。
3. 在“并发模拟”选择另一篇未读文章，点击“模拟 10 次阅读”。如果没有其他访问且请求全部成功，这篇文章从 0 增至 10，排到榜首，累计阅读量变为 12。
4. **模拟会写入真实榜单**。页面发出 10 个独立请求，实际并行度取决于浏览器。手机上可点榜单上方的“并发模拟”跳到操作区。

在另一个终端中对照 Redis 的数据。下面的命令使用默认地址，修改过 `REDIS_URL` 时请让 redis-cli 连接同一个库。

```bash
redis-cli ZSCORE learn:article:views 1
redis-cli ZREVRANGE learn:article:views 0 -1 WITHSCORES
```

## 请求和 Redis 操作

| 方法及路径 | 行为 |
| --- | --- |
| `GET /api/articles` | 按累计阅读量降序返回标题、摘要和读数。未读文章按目录顺序补在末尾。 |
| `GET /api/articles/{id}` | 返回文章正文，供页面渲染。单独请求这个接口不计数。 |
| `POST /api/articles/{id}/views` | 校验文章 ID，执行一次原子自增，返回 ID 和最新阅读量。 |

浏览器成功加载正文后发出一次 POST。同一读者重复打开会重复计数。可以直接调用接口，下面的 POST 也会计入阅读量。

```bash
curl -sS -X POST http://127.0.0.1:8010/api/articles/1/views
curl -sS http://127.0.0.1:8010/api/articles
```

每篇文章的 ID 是有序集合的成员，分数就是阅读量。以文章 1 为例，后端执行的 Redis 命令如下。

```redis
ZINCRBY learn:article:views 1 1
```

第一个 `1` 是增量，第二个 `1` 是文章 ID。Redis 一次完成加分和排序，首次写入时从 0 开始。并发访问同一篇文章时，应用无需先读旧值或处理 `WATCH` 冲突。已读文章同分时按 Redis 的成员逆字典序排列。这个示例的榜单只有 6 篇，使用 `ZREVRANGE` 一次读完。

## 关键文件和测试

| 文件 | 用途 |
| --- | --- |
| [backend/main.py](backend/main.py) | FastAPI 接口、Redis 异步连接、榜单查询和计数。 |
| [backend/catalog.py](backend/catalog.py) | 从仓库的 [Redis 入门分章](../summarize/2026-10-19-174516-Redis入门分章/) 读取文章。目录在启动时加载，文章 ID 与榜单位置无关。 |
| [frontend/index.html](frontend/index.html)、[app.js](frontend/app.js)、[styles.css](frontend/styles.css) | 榜单、详情、同步读数和并发模拟。 |
| [tests/test_articles.py](tests/test_articles.py) | 检查只读请求、无效文章、应用重启、并发计数和 Redis 异常。 |

确保 Redis 可连接后运行测试。无需先启动 Web 服务。

```bash
make -C article test
```

测试使用独立的随机键，结束时只清理各自的键。并发用例用 20 个工作线程共发起 100 次计数，检查返回值完整覆盖 1 到 100，并核对 Redis 最终读数和榜首文章。

## 常见问题与清理

- **显示连接异常**时，先用 `redis-cli PING` 检查 Redis，再核对地址、库号和键类型。计数或榜单请求遇到 Redis 异常会返回 503，正文仍可通过详情链接读取。
- **出现“本次计数未确认”**时，网络可能在 Redis 写入后中断。页面不会自动重发写请求。点击“同步读数”可查看当前数值，刷新整个详情页会产生一次新访问。
- **重启 Web 服务后读数仍在**属于正常现象。计数键没有设置过期时间，重启 Redis 后能否保留取决于 Redis 的持久化配置。
- 这是本地学习示例。写接口未做用户去重、身份认证或防刷限制，默认只监听本机地址。

前台运行时按 `Ctrl+C` 停止 Web 服务。使用上面的后台方式时，执行以下命令停止对应会话。

```bash
screen -S redis-article-demo -X quit
```

若要清空本示例的全部阅读量，确认当前 Redis 实例和数据库后，仅删除本示例的键。

```bash
redis-cli DEL learn:article:views
```

如果是为本次示例单独启动的 Compose 服务，用完可以停止它。

```bash
docker compose -f demo-install-redis/docker-compose.yml stop redis
```
