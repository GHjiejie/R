---
version: 1
slug: "frontend-index-html"
primary_target: "frontend/index.html"
related_targets: ["frontend/styles.css","frontend/app.js"]
---

# 热门文章与正文

Read · 供学习 Redis 的读者在桌面和手机上查看访问量、打开笔记、验证并发计数。沿用仓库 frontend 的中文手记界面。

## Direction contract

THESIS: 让读者从文章名次和右侧读数直接观察访问量的变化。

OWN-WORLD: 在明亮书桌旁阅读代码。沿用灰绿纸色、深绿正文、红色叠层标识和各章配色的立体小插画。

STORY: 打开文章，看到刚计入的阅读量。切回榜单，选择不同章节模拟多次访问，查看实际结果。

FIRST VIEWPORT: 页首是手记标识与 Redis 连接状态。左侧三分之二展示带名次、插画和眼睛图标读数的列表，整行可打开文章。右侧展示累计阅读量、模拟按钮。手机优先展示读数和文章，提供直达模拟的入口。

FORM: 沿用既有手记的阅读布局，桌面并排展示榜单和模拟面板，手机按阅读顺序上下排列。名次随读数更新，减少动态效果时直接显示新数。布局为本次实现选择，复核参考为第 6 项（seed:9887debf04546407）。

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
