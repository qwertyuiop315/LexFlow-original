# LexFlow 本地视觉工作台

## 运行入口

- 双击项目根目录的 `打开新版工作台.command`。
- 工作台：<http://127.0.0.1:8784/>
- 视频追踪：<http://127.0.0.1:8784/vision>
- 停止新版：`bash scripts/stop-local-vision.sh`。
- 旧离线版本继续使用 8764/8765，不会被新版覆盖或停止。线上版本及原 ZIP 未更新。

当前机器已经安装视觉依赖、下载权重并构建前端。重新安装开发环境时：

```bash
uv pip install --python backend/.venv/bin/python -r backend/requirements-vision.txt
cd frontend
NEXT_PUBLIC_API_BASE=/api LEXFLOW_BACKEND_PROXY=http://127.0.0.1:8785 pnpm build
```

## 已实现

- 原有案件、法律研究、案例地图和内容核验工作流保留；统一工作区配色、层级、响应式布局及 reduced-motion 支持。
- 首页按真实接口统计中美欧坐标、研究来源、案件与记忆；移除旧的硬编码“59 个案例”统计。
- 全局检索支持案名、案号、当事人、承办人及法律记忆关键词；案件按类别、办理状态、待处理数筛选排序。
- 本地 YOLOX-Nano 检测 COCO 80 类目标，YuNet 定位人脸，Norfair 完成 IoU 关联与 Kalman 短期预测。
- 视频及摄像头输入，置信度、NMS IoU、4/8/12 fps 采样上限、检测框、目标轨迹、目标筛选和出现时间轴。
- 关键帧冻结后重新推理，保证标记与导出画面的时间戳一致；导出 JPEG 标记图、原采样 JPEG 哈希和 JSON 检测记录。
- 最多保留 240 帧观察记录、8 张关键帧，JSON 明示已处理帧与保留帧数量；切换源时释放记录和对象 URL。

## 模型与边界

| 组件 | 版本或权重 | 用途 | 许可 |
| --- | --- | --- | --- |
| YOLOX-Nano | 官方 0.1.1rc0 ONNX，0.91M 参数，3,659,407 字节 | 人物及物体检测 | Apache-2.0 |
| YuNet | face_detection_yunet_2023mar.onnx，232,589 字节 | 人脸定位，不识别身份 | MIT |
| ONNX Runtime | 1.22.1，CPUExecutionProvider | YOLOX 推理 | MIT |
| OpenCV | 4.11.0 | 解码、NMS、YuNet 推理 | Apache-2.0 |
| Norfair | 2.3.0 | IoU + Kalman 多目标追踪 | BSD-3-Clause |

权重来源、SHA-256、输入规格与许可证副本位于 `backend/models/vision/`。本次使用官方预训练权重，没有进行本地微调或后训练，也未声称训练了自有人脸模型。YOLOX 通用模型不直接提供人脸类别，所以人脸由独立 YuNet 模型检测。

源项目：

- <https://github.com/Megvii-BaseDetection/YOLOX>
- <https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet>
- <https://github.com/tryolabs/norfair>

推理输出不能证明人物身份、视频真实性、深伪成分或侵权成立；追踪 ID 是短期空间关联编号。遮挡、镜头切换、转身、极小人脸均可能造成漏检、误检或 ID 改变，预测框用虚线区分。

## 性能验收口径

200ms 是热身后的逐采样帧目标，不是首次模型加载时间。界面 P95 包含 Canvas 抽帧、JPEG 编码、本机 HTTP、模型推理、跟踪与响应，不含源视频解码等待及屏幕刷新；播放与推理解耦，视频按原始帧率播放。

单客户端只有一个在途推理请求，忙时丢帧、不积压；后台标签暂停采样。服务只绑定 loopback，检测必须显式启用 `LEXFLOW_LOCAL_VISION=true`，限制 Origin。帧最大 1.5MB、边长 32–1280 像素；两线程 CPU 推理；最多 8 个会话，15 分钟无活动会过期。页面退出主动释放会话，同一标签页重建时替换旧会话；名额不足时允许回收超过 60 秒未处理帧的闲置会话。

**95% 人脸准确率尚未通过验收。** 仓库中没有独立的人脸框标注集，置信度不能替代准确率。严肃验收应约定场景和指标，例如 IoU >= 0.5 下 Precision 与 Recall 均 >= 95%，按视频、人物身份和来源划分数据，避免相邻帧泄漏。YuNet 的官方 WIDER FACE AP 也不能直接换算成本项目的 95% 准确率。

```bash
cd backend
.venv/bin/python scripts/benchmark_local_vision.py
.venv/bin/python scripts/benchmark_local_vision.py --annotations /absolute/path/to/labels.json
```

标注文件为 JSON 数组，每条含 `image`（本地图片绝对路径）与 `faces_xyxy_normalized`（0–1 范围的全部人脸框，空场景用空数组）。脚本输出 TP/FP/FN、Precision、Recall、F1；未提供人工标注时明确输出 `not_validated`。

## 格式与隐私

支持导入 MP4、WebM、MOV、M4V、MKV、AVI，但容器扩展名不保证浏览器能解码其中任意编码。内置样本提供 WebM 和 H.264/AAC 副本，浏览器选择兼容版本；副本哈希与转码信息保存在 `frontend/lib/vision-previews.json`，原始文件不变。

浏览器无法播放的上传文件可选择本地 FFmpeg 转码，最多 200MB、前 180 秒，仅生成视频预览，原音频和原文件不变。转码任务单并发，90 秒超时，限制格式与协议，临时文件在发送完毕后删除。检测帧发送到本机 FastAPI，不发送至云端，也不持久保存。摄像头只请求视频权限，关闭或离开页面时停止所有轨道。

内置样本来自已有 IDForge、CHUG、STALL 库，沿用原许可。CHUG、STALL 等含非商业限制，公开营销或商业使用须另行核实授权；代码开源不代表仓库内所有媒体可无条件商用。

## 测试

```bash
cd frontend
pnpm exec playwright test --config playwright.vision.config.ts
```

这条命令跑三个文件：`AI内容检测.spec.ts`、`视频定位.spec.ts`、`内置样例播放.spec.ts`。要先装好 `backend/models/` 里的模型权重和 `frontend/public/` 里的内置视频、录音。命令自己起后端时会打开引擎；用已经在跑的后端，那边要设 `LEXFLOW_LOCAL_VISION=true`，格式转换还要设 `LEXFLOW_FFMPEG`。缺哪样，用到它的测试就跳过，并写明缺什么。

测试涵盖 Chromium、Firefox、WebKit 与手机 Chromium。摄像头自动化使用 Chromium 虚拟设备，并单独验证拒绝授权；没有替用户开启物理摄像头，真实设备仍需现场检查。「速度」那条要求页面刷新间隔 P95 不到 80 毫秒、单帧耗时 P95 不到 200 毫秒，要在空闲的机器上跑。
