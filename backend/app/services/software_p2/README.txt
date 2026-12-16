LexFlow 软件作品离线复验工具 v1

请先从可信渠道核对复验脚本。单独向归档方取得报告 SHA-256，避免只使用同一压缩包中提供的摘要。工具不会联网。请在独立环境中执行。原件、语义模型权重均不在复验包中。

1. 使用 Python 3.11 或更高版本，在解压目录中执行以下命令。按比较时的顺序提供 A、B 原件。若报告中包含共同上游，需在 B 后追加上游文件。GitHub 快照需要保留原 ZIP 的确切字节。

python -I -B verify.py report.json A.zip B.zip --expected 由独立渠道取得的报告摘要

2. 基础模式只使用 Python 标准库，检查报告、原件 SHA-256、源码文件数、抽样摘要、共同指纹数、上游扣除数、剩余指纹数、词元相似度、字节相同的不同源文件数量。退出码 0 表示上述项目一致，1 表示核验失败。输出中 semantic 字段标明模型是否复算。使用复验包内随附的分词实现。

3. 语义复算可选。在受信任的隔离环境预装 requirements-software.txt 和 requirements-semantic.txt 中的依赖。将 jinaai/jina-embeddings-v2-base-code 的提交 516f4baf13dec4ddddda8631e019b5737c8bc250 中 onnx/model_quantized.onnx 与 tokenizer.json 放入同一文件夹，在命令末尾加 --models 模型文件夹。程序在加载前校验两个文件的 SHA-256。候选位置需一致，余弦分数绝对差不超过 0.0001。不同 CPU、运行库可能造成数值变化。

4. 含已完成 P3 的报告会自动复算函数对应与区间覆盖，请预装 requirements-software.txt 中的解析器。refactoring 字段记录结果。

5. 含 P4 的报告会在已安装同版本解析器时复算组件、依赖、循环与对应关系。architecture 字段记录结果。

6. 基础 AST、谱系、旧版图关系、人工复核决定及法律意见不在复算范围内。摘要匹配无法确认签发人或证明内容真实。

7. 含 P5 的报告需要 requirements-software.txt 中的解析器。离线复算原件画像和追踪样本，检查已保存的首父链和引用归属。远程提交、历史文件及 PR / Issue 内容需要另行在线核对。
