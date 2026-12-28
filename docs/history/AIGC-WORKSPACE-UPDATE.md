# AI 成分分析工作台更新

> 本文保留上一轮样本扩展与模型基线。2026-09-09 的三栏 V2 界面、SigLIP 检测、原件采样及最新实测结果见 [V2 验证记录](AIGC-V2-VALIDATION.md)。

## 本地入口

<http://127.0.0.1:8784/aigc>

双击 `打开新版工作台.command`。本次只更新本地应用，原 8764 离线版本、旧 ZIP 和线上站点保持不变。无需摄像头。

## 样本覆盖

| 指标 | 更新前 | 更新后 |
| --- | ---: | ---: |
| 可用样本 | 41 | 81 |
| 真实对照 | 9 | 19 |
| 生成 / 篡改样本 | 32 | 62 |
| 视频 / 图片 | 35 / 6 | 75 / 6 |

81 份原件 SHA-256 全部不同。新增 40 份均来自公开 GenBuster-Bench，按固定路径、文件名排序选择，不以模型检测成功率筛选：

- 近期生成器：11 组，每组 2 份，共 22 份。Gen 4.5、Hailuo 2.3、Kling 2.5 Turbo、Kling 2.6、PixVerse V5、Seedance 1.5 Pro、Seedance 2.0、Sora 2、Veo 3.1、Wan 2.5、Wan 2.6。
- 跨生成器参考：CogVideoX、EasyAnimate、HunyuanVideo、LTX-Video，每组 2 份，共 8 份。
- 真实来源对照：10 份。

模型名称来自研究数据集的原始目录标签，不是本项目对生成器来源的自动识别结论。“近期”指 BusterX 2026/06 Revised Edition 中的 wild 分组，不代表收集了截至今日的所有新模型。

新增样本按画面主题整理为剧情与人物、城市与公共场景、动作与运动、职场与访谈、视觉创意、商品与生活、自然与户外。另保留基础研究和人脸编辑样本。场景标签为人工主题整理，不是模型输出。

## 来源与许可

- GitHub 上游：<https://github.com/l8cv/BusterX/tree/734e280c894caca5eafa79e40aa08e2be1b30a85>
- 官方数据集：<https://huggingface.co/datasets/l8cv/GenBuster-Bench>
- 固定数据版本：`68e41ab55726013f1c7455980180114302196c23`
- 归档文件：`GenBuster-Bench.zip`，仅通过 HTTP Range 提取选定文件，不下载完整约 2.18GB 归档。
- 原始目录、CRC32、原件和预览 SHA-256：`frontend/lib/aigc-frontier.json`。
- 原件与 WebM：`frontend/public/aigc-frontier/`。
- 从真实帧提取的缩略图、统一 H.264/AAC 副本及解码元数据：`frontend/public/aigc-thumbnails/`、`frontend/lib/aigc-media-index.json`。

GenBuster-Bench 的数据卡声明为 MIT，上游代码为 BSD-3-Clause；声明不等同于对底层视频人物、作品及传播权的完整授权审计。既有 STALL / HiDF 媒体仍为 CC BY-NC 4.0。商业展示及再分发需按具体素材核实，未自动获得商业授权。

## 功能变更

1. 单项分析：真实模型逐帧推理；分数时间线；高分优先 / 时间排序；采样定位；来源详情；原件与实际采样副本分别进行 SHA-256 校验。
2. 样本库：实际画面缩略图、时长、分辨率、文件大小；生成器、集合、场景、类别和关键词联合筛选；分页、列表 / 缩略图切换、批量选择。
3. 批量任务：基准与用户文件均可入队，最多 8 项、用户文件总量 400MB；串行执行、进度、停止、失败重排及 JSON 导出。单文件仍限制视频 200MB、图片 20MB。
4. 复核记录：主动保存，最多 30 条；待复核 / 已复核 / 待补来源；备注、双结果对照、单项 JSON 和汇总 CSV 导出；CSV 防公式注入。
5. 前端设计：统一工作区标题、指标条、分段导航、工具栏、媒体预览与证据层级；绿、蓝、金分别用于工作状态、图表和关注状态；支持移动布局与 reduced-motion。

## 数据保存边界

单项与批量分析复用同一推理流程，不使用数据集标签、文件名或哈希生成分数。实际模型名称、权重哈希、采样方法、原件哈希、采样副本哈希随结果导出。

批量队列仅保存在当前页面内存，刷新后不恢复。复核记录使用当前浏览器 localStorage，只有点击保存后才落盘；保存分数、时间、文件名、来源、哈希与备注，不保存原视频、图片、缩略图或临时 Blob URL。复核记录不是后台协作数据库，也不构成防篡改审计存证；不要在共享浏览器中保存敏感备注。

取消操作停止后续抽帧与请求，已进入本机模型的一帧可能继续完成。视频/图片解码对象及 Blob URL 在任务结束或页面卸载时释放。损坏或超限的复核存储会报错，不自动覆盖原数据。

## 模型验证

已对全部 81 份样本运行同一冻结模型，视频抽 6 帧取中位数，保留所有样本：

- 通用模型：75 个视频，按 0.5 阈值与原始标签一致 **37/75（49.3%）**。
- 人脸模型：6 张正类深伪图像，一致 **5/6**；没有对应负类，不能作为整体准确率。
- 通用模型在保守 0.2/0.8 展示阈值下，74 个视频不确定，1 个低分，没有高分；不是可靠通用鉴定工具。
- 此次没有重新训练、更换检测模型或校准阈值。新样本增加不意味着检测准确率提升。

输出仅供视觉初筛和人工复核，不识别人脸身份，不分析音频或文本，不证明内容来源、真实性或侵权成立。

完整结果：`artifacts/aigc-expansion/benchmark.json`。

## 复现

```bash
uv pip install --python backend/.venv/bin/python -r backend/requirements-data-import.txt
backend/.venv/bin/python backend/scripts/import_frontier_samples.py
backend/.venv/bin/python backend/scripts/index_aigc_media.py
cd backend
PYTHONPATH=. .venv/bin/python scripts/evaluate_aigc_benchmarks.py --include-frontier
```

```bash
cd frontend
NEXT_PUBLIC_API_BASE=/api LEXFLOW_BACKEND_PROXY=http://127.0.0.1:8785 pnpm build
pnpm exec playwright test --config playwright.aigc.config.ts
```

构建日志、跨浏览器测试、旧工作流回归、后端测试、截图均保存在 `artifacts/aigc-expansion/`。

最终验证：

- 生产构建与 TypeScript 检查通过。
- Chromium、Firefox、WebKit、手机 Chromium：18 项通过、0 失败；6 项 API/取消/存储检查在非 Chromium 项目跳过，已在 Chromium 执行。
- 新增 40 个视频在四个浏览器项目逐一验证有限时长和播放推进；原件哈希及兼容副本哈希校验通过。
- 批量分析、复核备注、刷新后读取、双结果对照、CSV 公式防护通过。
- 既有工作流与媒体：7 项通过；后端健康、访问边界和案例目录：22 项通过。
- Firefox 首次加载分析另行重复 3 次，均通过。

测试使用本机浏览器引擎和手机视口仿真，不代表全部真实移动设备或所有视频编码的兼容性保证。
