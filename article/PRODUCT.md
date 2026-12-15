# 热门文章阅读量

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

本项目供 Redis 学习与实践使用。

## Product Purpose

在浏览文章时用 Redis 累加阅读量，展示热门文章。读者能从榜单打开正文，再返回列表查看变化。

## Capabilities and Constraints

- 文章取自仓库的 Redis 入门分章，服务只读取原文。
- 每次打开或刷新文章详情，阅读量增加一次（PV）。刷新榜单和查询 API 不增加阅读量。
- 模拟阅读也通过真实的单次计数接口写入，便于对照并发请求数与最终读数。
