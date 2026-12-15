# Zendure 竞争情报周报汇总

合并页：价格情况 / 日报情况 / 舆论情况 / 认证情况，顶部按钮切换。

| 分区 | 来源 |
|---|---|
| 价格情况 | `price/index.html`：逐 SKU 价格趋势样稿 v3 的副本（单文件，图片内嵌） |
| 日报情况 | iframe 嵌入 https://wenxuanguo-jpg.github.io/balcony-energy-weekly-review/ |
| 舆论情况 | iframe 嵌入 https://wenxuanguo-jpg.github.io/zendure-opinion-weekly/ |
| 认证情况 | iframe 嵌入 https://wenxuanguo-jpg.github.io/cert-matrix/ |

URL hash 可直达：`#price` `#news` `#opinion` `#cert`。

三个 iframe 分区直接读取源站，源站更新后这里自动显示最新内容。价格分区目前为手工放入的样稿；计划后续在 GitHub Actions 上设置每周五 9:00（Asia/Shanghai）更新，尚未配置。
