"""热门文章 API 和同源静态页面。"""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from .catalog import ARTICLES, Article, Detail

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
VIEWS_KEY = "learn:article:views"
SUMMARIES = {
    str(item.id): item.model_dump(exclude={"content_html"})
    for item in ARTICLES.values()
}


class RankedArticle(Article):
    views: int


def get_article(article_id: int) -> Detail:
    if article_id not in ARTICLES:
        raise HTTPException(status_code=404, detail="文章不存在")
    return ARTICLES[article_id]


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with Redis.from_url(
        os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
        # 写入后丢失响应时，自动重发 ZINCRBY 可能会重复计数。
        retry=Retry(NoBackoff(), 0),
    ) as client:
        app.state.redis = client
        yield


app = FastAPI(title="热门文章阅读量", lifespan=lifespan)


@app.exception_handler(RedisError)
async def redis_error(request: Request, exc: RedisError):
    return JSONResponse(
        status_code=503,
        content={"detail": "无法访问阅读量，请检查 Redis 连接和计数键。"},
    )


@app.get("/api/articles", response_model=list[RankedArticle])
async def ranking(request: Request):
    """按阅读量降序返回榜单。未读文章无需写入 Redis，默认排在末尾。"""
    scores = await request.app.state.redis.zrevrange(VIEWS_KEY, 0, -1, withscores=True)
    # 保留 Redis 返回的排名，过滤已下架文章，再按目录顺序补上未读文章。
    views = {member: int(score) for member, score in scores if member in SUMMARIES}
    for member in SUMMARIES:
        views.setdefault(member, 0)
    return [{**SUMMARIES[member], "views": count} for member, count in views.items()]


@app.get("/api/articles/{article_id}")
async def article(article_id: int) -> Detail:
    """读取正文，不计数。即使 Redis 暂时离线也可以读文章。"""
    return get_article(article_id)


@app.post("/api/articles/{article_id}/views")
async def record_view(article_id: int, request: Request) -> dict[str, int]:
    """每次请求只计一次，直接返回 Redis 自增后的值。"""
    item = get_article(article_id)
    views = await request.app.state.redis.zincrby(VIEWS_KEY, 1, str(item.id))
    return {"id": item.id, "views": int(views)}


app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
