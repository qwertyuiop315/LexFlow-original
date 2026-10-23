# LexFlow 免费演示版后端

前端使用 Vercel，完整 FastAPI API 和现有 CPU 检测模型使用 Modal。数据库使用 Neon PostgreSQL；原件、检测记录和导出目录使用 Modal Volume `lexflow-demo-originals`。模型已打包，不在每次请求时下载，不调用付费大模型。

## 准备独立发布目录

在源码根目录运行：

```powershell
python scripts/prepare-modal.py --output C:\LexFlow-releases\modal-20261020
```

输出必须是源码仓库外的新目录；已有目录、符号链接、junction 和缺失或哈希不一致的模型都会被拒绝。发布包只包含后端代码、迁移、CPU 模型、模型配置和公开样例，不包含本地案件库、上传原件、环境文件、Token、日志或 Python/Node 安装目录。`modal-release-manifest.json` 记录每个文件的字节数和 SHA-256。

在独立目录执行本地检查，无需 SDK 登录，不创建云资源或运行模型：

```powershell
python deploy/modal_app.py --check
```

不要在已准备目录中新增环境文件或修改代码。需要更新时，重新生成一个新目录。

## 配置和部署

1. 在 Modal 的 Billing/Usage 页面确认免费额度，并将付费预算设为 0；关闭自动充值，不绑定付费扩容。代码中的容器数限制不能代替账户预算限制。免费额度、存储计费和可用资源以账户页面为准，准备脚本不会配置或承诺免费预算。
2. 使用已连接的 Modal CLI 创建名为 `lexflow-free-demo` 的 Secret，包含 `DATABASE_URL`、`LEXFLOW_ACCESS_TOKEN`、`ADMIN_SETTINGS_TOKEN`、`API_KEY_ENCRYPTION_SECRET`。口令各至少 24 个字符，加密密钥须为有效 Fernet key。不要把密钥放入发布目录或发给前端。数据库应为独立 Neon 演示数据库，部署时会运行 `alembic upgrade head`。
3. 在独立发布目录运行 `modal deploy deploy/modal_app.py`。部署使用 Python 3.12、2 核 CPU、16 GiB 内存、无 GPU；最多一个容器，空闲约 60 秒后可缩容至 0。首次访问会冷启动。不要将 `min_containers` 改成 1，不要增加定时保活。
4. 记录 Modal 提供的 HTTPS 地址。使用 `scripts/prepare-vercel.py --output <另一个新目录> --backend-origin https://<Modal域名>` 准备前端；其 `/api/:path*` 转发到本服务的 `/api/:path*`。不要设置本地专用 `LEXFLOW_BACKEND_PROXY`。
5. 将实际 Vercel 域名加入 Secret 的 `CORS_ORIGINS`；团队通过现有工作区口令登录。Vercel 的公开变量只设置 `NEXT_PUBLIC_API_BASE=/api` 等非敏感前端参数。

Modal 暴露 `/api/...` 网关；原 API 仅监听容器内 `127.0.0.1:8000`，保留生产环境、数据库版本、访问口令和模型校验。单 worker 和单容器保证现有进程内任务队列不被拆分。网关在任务完成及写操作后提交 Volume，并在关机时再次提交。取消、进度轮询和下载沿用原接口。

## 上线检查

- `/api/health`、工作区登录、法务/律师入口、案件和法律案例地图。
- 公开正反样例的真实图片、视频、音频和 OCR 调用；查看进度、取消、失败重试、原件和导出。
- 修改事项/审阅后刷新；空闲缩容并重新冷启动后再检查记录及原件。未做这个检查前，不宣称持久化验收完成。
- Vercel 代理仍有平台上传体积和超时限制。现有前端保留约 4 MB 的上传限制；大视频需要后续直传入口，不要绕过界面限制提交大文件。
- 检测结果及模型分歧保持原样；免费额度不足时暂停服务，不能改为展示伪造检测结果。

## 官方资料

- [Modal ASGI 与生命周期](https://modal.com/docs/guide/webhooks#asgi-lifespan)
- [Modal 资源和缩容参数](https://modal.com/docs/sdk/py/latest/App#function)
- [Modal 持久 Volume](https://modal.com/docs/guide/volumes)
- [Modal 预算](https://modal.com/docs/guide/budgets)

准备发布包和本地检查不会上传文件。只有显式运行 `modal deploy` 才构建并发布云服务；预算设置、Secret 配置和线上验收需要分别完成。
