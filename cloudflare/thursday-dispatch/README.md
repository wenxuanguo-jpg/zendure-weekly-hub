# 周四定时触发 GitHub 工作流

这个 Cloudflare Worker 只负责在每周四 09:00（Asia/Shanghai）调用三个仓库里已经存在的 GitHub Actions `workflow_dispatch`。页面更新本身仍在 GitHub Actions 里执行，Worker 不生成价格页、舆论周报或认证矩阵。

本目录只准备源码和配置。当前变更不会部署 Worker，也不会合并。

## 触发时间

Cloudflare Cron Trigger 使用 UTC。周四 09:00 Asia/Shanghai 等于周四 01:00 UTC。

Cloudflare 的星期编号与 GitHub Actions 不同：Cloudflare 里 `1` 是周日，周四是 `THU`（或 `5`）。GitHub Actions 里周四是 `4`。因此这里使用：

```text
0 1 * * THU
```

如果写成 GitHub 风格的 `0 1 * * 4`，Cloudflare 会在周三 01:00 UTC 触发。

## 触发目标

全部针对 `main`：

| 仓库 | 工作流 |
| --- | --- |
| `wenxuanguo-jpg/zendure-weekly-hub` | `weekly-price.yml` |
| `wenxuanguo-jpg/zendure-opinion-weekly` | `weekly-opinion.yml` |
| `wenxuanguo-jpg/cert-matrix` | `weekly-update.yml` |

某个 `workflow_dispatch` 失败时，Worker 仍会继续请求另外两个，并分别记录结果。日志里不会写入 token。

HTTP 访问这个 Worker 不会触发工作流。

## 密钥

GitHub token 只从 Worker secret `GITHUB_DISPATCH_TOKEN` 读取，不要写进源码或 `wrangler.jsonc`。

部署前需要配置这个 secret。token 需要对上面三个仓库具备触发 Actions 工作流的权限：

- Fine-grained personal access token：三个仓库的 **Actions: Read and write**
- Classic personal access token：`repo` 或 `workflow`，并且能访问这三个仓库

配置示例（交互输入，不要把 token 写在命令行参数里）：

```sh
npx wrangler secret put GITHUB_DISPATCH_TOKEN
```

`wrangler secret put` 会立刻发布一个新版本。如果只是先准备、暂不部署，可以等真正部署时再写入 secret。

本地开发可把同名变量放进未提交的 `.dev.vars`。

## 本地检查

```sh
npm install
npx wrangler types
npx wrangler deploy --dry-run
```

不要在这个准备步骤里运行 `wrangler deploy`。
