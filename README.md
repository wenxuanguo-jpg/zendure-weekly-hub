# Zendure 竞争情报周报汇总

合并页：价格情况 / 日报情况 / 舆论情况 / 认证情况 / 独立站对比，顶部按钮切换。

| 分区 | 来源 |
|---|---|
| 价格情况 | `price/index.html`：逐 SKU 价格趋势样稿 v3 版式（单文件，图片内嵌），屏幕上等比放大到页面宽度。各国比价走势后附该周比价价增减（金额与百分比） |
| 日报情况 | iframe 嵌入 https://wenxuanguo-jpg.github.io/balcony-energy-weekly-review/ |
| 舆论情况 | iframe 嵌入 https://wenxuanguo-jpg.github.io/zendure-opinion-weekly/ |
| 认证情况 | iframe 嵌入 https://wenxuanguo-jpg.github.io/cert-matrix/ |
| 独立站对比 | `sites/index.html`：安克 Anker SOLIX / EcoFlow / Zendure 独立站对比（单文件，含德国 / 荷兰 / 英国切换） |

URL hash 可直达：`#price` `#news` `#opinion` `#cert` `#sites`。

三个 iframe 分区直接读取源站，源站更新后这里自动显示最新内容。价格分区由 `.github/workflows/weekly-price.yml` 每周四 09:00（Asia/Shanghai）运行 `scripts/build_price_page.py`，从公开的 https://plug-in-energy-price-monitor.pages.dev/api/snapshot 与 /api/price-history 重新生成。周增减按该国窗口内比价价的起点到终点计算，不改差额口径。

独立站对比由站外每周产出新版 HTML，替换 `sites/index.html` 后发布即可；本仓库不为该分区安排定时生成任务。
