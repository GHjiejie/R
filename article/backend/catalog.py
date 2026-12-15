"""从仓库已有的 Redis 入门笔记中选取示例文章，只在启动时读取一次。"""

import re
from pathlib import Path

from markdown_it import MarkdownIt
from pydantic import BaseModel


class Article(BaseModel):
    id: int
    title: str
    summary: str
    category: str
    cover: str


class Detail(Article):
    content_html: str


NOTES = (
    Path(__file__).resolve().parents[2]
    / "summarize"
    / "2026-10-19-174516-Redis入门分章"
)
markdown = MarkdownIt("commonmark", {"html": False})


def load_note(article_id: int, chapter: str, category: str, cover: str) -> Detail:
    source = (NOTES / f"2026-10-19-174516-{chapter}.md").read_text(encoding="utf-8")
    # 去掉原目录的导航和来源链接。前四段分别是时间、章名、问题标题和问题。
    _, title, _, summary, body = source.partition("\n\n返回：")[0].split("\n\n", 4)
    body = re.sub(r"^\*\*(.+?)\*\*$", r"## \1", body, flags=re.MULTILINE)
    return Detail(
        id=article_id,
        title=title.strip("*").split("｜")[-1],
        summary=summary,
        category=category,
        cover=cover,
        content_html=markdown.render(body),
    )


# ID 是 Redis 中的成员。调整展示顺序或文章标题时保留原 ID。
ARTICLES = {
    item.id: item
    for item in (
        load_note(1, "09-INCR与原子性", "并发控制", "counter"),
        load_note(2, "07-SortedSet", "数据结构", "podium"),
        load_note(3, "08-过期时间", "过期策略", "clock"),
        load_note(4, "16-缓存击穿", "缓存设计", "cache"),
        load_note(5, "13-RDB快照", "持久化", "disk"),
        load_note(6, "02-Redis为什么快", "性能原理", "speed"),
    )
}
