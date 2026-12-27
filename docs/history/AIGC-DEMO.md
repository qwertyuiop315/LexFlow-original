# AI 成分分析：本地实验版本

本文保留首版 41 份样本的基线记录。最新 81 份样本、批量分析与复核工作流见 [工作台更新说明](AIGC-WORKSPACE-UPDATE.md)。

## 入口与功能

本地入口：<http://127.0.0.1:8784/aigc>。双击根目录 `打开新版工作台.command` 会打开此页，不要求摄像头。

支持视频 MP4/WebM/MOV/M4V/MKV/AVI 和图片 JPEG/PNG/WebP 上传。视频均匀抽取 6/12/24 帧，图像或帧送到本机 ONNX 模型，返回逐帧模型分数、原件 SHA-256、帧哈希、模型版本与导出 JSON。视频播放器负责定位采样时刻；播放不兼容的用户文件可用本地 FFmpeg 转换前 3 分钟的视频预览，原件不变。

范围是**视觉初筛 demo**，不是通用“AI 成分含量测定”。没有分析语音、音乐或文本，也没有部署 STALL 原论文的 DINOv3 时序算法。使用 STALL 样本不等于使用 STALL 检测器。YOLOX 仍作为独立目标定位工具，不参与合成真假判断。

## GitHub 样本

| 来源 | 本地范围 | 标签依据 | 固定提交 |
| --- | --- | --- | --- |
| STALL | 官方 demo_dataset 中实际存在的 35 个视频，9 real、26 fake | 原 `videos.csv` 与目录逐项一致 | `bfcc603ae83b4e609681277b9b5e80e7a9497e15` |
| HiDF | `samples/images` 排序前 6 张公开图片，均为 deepfake | 官方 README 对样本目录的描述 | `0319a5ab688d5e2e2a41cd8ae427b7b03fd1bb0f` |

总计 41 份，含真实来源对照和 Gen2、Sora、VEO3、HotShot、ModelScope、MoonValley、Text2Video-Zero、VideoCrafter2 等生成器样本。STALL CSV 有一条对应文件未包含在 Git 仓库内，未伪造补齐；导入覆盖所有实际存在的演示视频。HiDF 的 6 张图片在模型评分前按文件名选定，没有按效果挑选。

- 仓库：<https://github.com/OmerBenHayun/STALL>、<https://github.com/DSAIL-SKKU/HiDF>
- 本地 checkout：`.external/STALL`、`.external/HiDF`
- 原件、兼容 WebM 与许可证：`frontend/public/aigc-benchmarks/`
- 来源、标签、原件和预览哈希：`frontend/lib/aigc-benchmarks.json`
- 可重跑导入脚本：`frontend/scripts/import-aigc-benchmarks.mjs`

**两组媒体均有 CC BY-NC 4.0 非商业限制。** GitHub 公开可下载不代表可无条件用于商业路演或对外营销。此处用于本地研究验证；商业展示和再分发需另行核查作者及底层素材权利。本次没有访问需申请的完整数据集，也没有获得商业授权。

## 检测模型

| 模型 | 用途 | 权重 | 上游许可声明 |
| --- | --- | --- | --- |
| jacoballessio/ai-image-detect-distilled | 通用生成图像视觉初筛 | ONNX UINT8，15,258,532 字节 | MIT |
| prithivMLmods/Deep-Fake-Detector-v2-Model | 人脸图像深伪初筛 | ONNX UINT8，87,333,629 字节 | Apache-2.0 |

使用 onnx-community 转换版本，版本、标签映射、原模型及哈希见 `backend/models/aigc/manifest.json`。预处理按模型配置执行 RGB、双线性缩放到 224×224、归一化 mean/std=0.5；fake 类索引分别是 0 和 1。启动时检查文件 SHA-256 与标签配置。

本次没有后训练或微调；上游模型卡的训练成绩不是本项目成绩。两模型训练数据披露程度不同，训练集授权链没有完成独立审计，不应仅凭模型文件许可推断所有训练素材商业合规。

模型分数来自实际 ONNX 输出，不读取文件名、样本标签或文件哈希来生成预测。标签只用于独立对照。分数不经过人为放大，也不是 AI 内容占比。0.2/0.8 是预设保守展示区间，不是经过业务标注集校准的决策阈值。

## 全量验证结果

所有导入样本均参与测试，视频原件逐个抽 6 帧后取中位数，未排除失败分类：

- 通用模型：35 个视频，阈值 0.5 时与原标签一致 **17/35（48.6%）**。
- 人脸模型：6 张深伪图片，阈值 0.5 时与原标签一致 **5/6**；仅有正类，不能计算可信整体准确率。
- 0.2/0.8 保守展示区间下，41 份样本均落在“不确定”范围。没有为获得好看的结果调整阈值。
- INT8 版本在当前 Apple Silicon CPU 算子上不支持，使用上游 UINT8 替代；未量化模型对同一 HiDF 图片的核对仍呈不确定，不能简单归因于量化。

**结论：流程可用，当前模型对这些较新视频生成器的泛化不足。不能据此承诺 95% 或其他生产级准确率。** 下一阶段需要专门视频/音频检测模型、完整授权数据、独立正负测试集和分场景校准。

完整逐样本记录：`artifacts/aigc/benchmark.json`。运行：

```bash
cd backend
PYTHONPATH=. .venv/bin/python scripts/evaluate_aigc_benchmarks.py
```

## 产品安全边界

- 原件留在浏览器，分析帧只发送至本机回环服务；不上传第三方模型。
- 单任务逐帧串行、可取消；帧接口有尺寸和大小限制、Origin 校验与单推理锁。
- 旧核验页预置数值明确标为参考展示；文件熵不再作为 AI 检测分数。
- 前端测试分别覆盖 Chromium、Firefox、WebKit、手机 Chromium 的内置视频、真实对照、图片上传及 JSON 导出；另验证取消、非法格式和 Origin 拒绝。
- 自动化禁止使用摄像头，确保演示无需外设。
- 线上站点和旧离线 ZIP 未更新。全部测试与截图位于 `artifacts/aigc/`。
