# 本地文字识别模型

模型从固定版本 `rapidocr-onnxruntime==1.4.4` 的 PyPI wheel 提取，权重文件不进仓库，运行 `python scripts/install_ocr_models.py` 从该包复制并校验。推理不需要联网，不下载远程代码。

- PP-OCRv4 文字检测：`ch_PP-OCRv4_det_infer.onnx`
- 移动端方向分类：`ch_ppocr_mobile_v2.0_cls_infer.onnx`
- PP-OCRv4 中文/英文文字识别：`ch_PP-OCRv4_rec_infer.onnx`

来源：[RapidOCR](https://github.com/RapidAI/RapidOCR)、[PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)。上游及转换模型采用 Apache-2.0；许可证副本见 LICENSE。文件大小及 SHA-256 固定在 manifest.json，加载时全部校验。

本地运行 ONNX Runtime CPU，两线程。扫描 PDF 使用 PDFium 渲染空文本页；有文本层的页面保留原生文字。图片输出归一化四点文字框、逐行识别分数；PDF 保留页码及提取方式。

无本地微调。打印体中文、英文、数字是主要适用场景；手写、低清晰度、竖排文字、阅读顺序及复杂表格需要人工核对。置信分数不代表经过业务校准的准确率。通过合成清晰样本的功能验证不等于独立数据集精度评测。
