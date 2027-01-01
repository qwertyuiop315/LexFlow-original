# 学习、数据治理与法律任务评测

先确定要改善的结果。引文排序、写作提示和生成模型权重各有独立的授权与撤回流程。**勾选材料用于一次起草，不会把材料加入训练集。** 工作台不会自动从案件库、历史问答、审阅问卷或评测错题中构造离线训练样本。

| 想完成的工作 | 入口 | 结果与适用范围 |
| --- | --- | --- |
| 调整本案引文的阅读顺序 | 案件记忆 → 协同审查 → 本案排序学习 | 仅对后续审查已找到的引文组重排，最多 12 组 |
| 在指定案件间复用排序偏好 | 案件记忆 → 协同审查 → 跨案件排序学习 | 仅影响获授权接收案的本地审查 |
| 记录逐条材料核对意见 | 案件记忆 → 证据核对 → 保存本案反馈 | 本案最多 20 条，保存前需逐次确认，未授权跨案复用、训练或导出 |
| 让后续起草采用个人写作习惯 | `/counsel/studio` 的私人资料库 | 生成最多三条风格提示，适用于同一私人库的不同案件 |
| 更新生成模型参数 | 独立环境的 `scripts/p20_lora.py` | 另行授权、双人表决和三方签批后训练本地适配器，工作台不会自动加载 |
| 验证检索、短答、引证、拒答及文书质量 | [评测工具与题库](../backend/scripts/) | 使用公开裁判摘要、校验过的公开正文或虚构材料，按任务分别计分 |

律所模式下，原案件接口由管理员访问。团队空间的查阅、协作或导出权限不授予跨案学习或权重训练权限。团队空间禁用个人偏好训练。访问权限、向外部模型发送材料的许可与训练用途应分别核对。

## 在工作台内学习

### 本案排序与标注

1. 核对各材料的脱敏副本，建立案卷记忆并处理材料分歧。确认本案学习授权后，再做协同审查。保存分歧核对、重建失效记忆或清除记忆会重置已有学习结果。
2. 对同一问题的不同引文组分别标注「采纳」和「驳回」。引文匹配有误时用「纠正」，作为难负例。共享引文的正负例不能配对。改写同一问题、重复提交同一标签都不能增加独立样本数。
3. 准备至少三组互不共享引文的配对问题。归一化后相同的问题、共用引文及间接相连的样本一起划分。约五分之一的独立组留作评测，至少一组，排除当前启用模型记录过的训练问题和引文。相近改写仍需人工排查。
4. 点击「本地训练并评测」。留出集上，正例得分严格高于负例才算命中。候选命中率至少 75%，且严格优于基线及当前版本，方可手动晋级。可回滚至基线或仍保留的曾启用版本。旧报告保留生成时的顺序与版本。

单案最多保存 240 条标注和 10 条版本记录。新增标注会使待晋级候选过期。修改或删除已有标注会清除已有版本。重复提交相同标签不会使依赖该样本的跨案版本失效。撤回本案学习会清除当前库内的学习样本和版本，并停止向其他案件提供特征。单独保存的核对反馈须在「证据核对」中撤销，即使脱敏副本已经撤回也可清除。

**演练**　在独立测试案的两份材料分别写入 `ZX101待确认。ZX102待确认。ZX103待确认。ZX104待确认。` 和 `ZX101已签收。ZX102已签收。ZX103已签收。ZX104已签收。`。用前三个编号各做一次本地审查，驳回待确认记录并采纳签收记录。训练后核对留出结果，再用未标注的 `ZX104` 对比晋级前后和回滚后的顺序。这个例子只能检验排序流程。

### 向指定案件提供特征

- 准备 3 至 8 个独立来源案和一个接收案。每个来源案先开启本案学习并形成至少一对有效偏好。核对脱敏副本及授权凭据后，在「允许提供特征」中指定 1 至 8 个接收案和 1 至 365 天有效期。授权覆盖期限内既有与新增标注，接收方按案件编号及创建时间绑定。旧授权若缺接收名单或期限，须重新授权。
- 接收案另行确认接收，选择来源编号。本案模型正在使用时先回滚至基线。已有跨案版本时先清除再评测。不同来源有归一化后相同的引文时拒绝训练，同一事项的关联案或同源改写需人工排除。
- 每次留出一个完整来源案，用其他来源案训练，轮流计算各案命中率。各案等权平均至少 75%、严格高于基线、每个来源案均无退步时才可手动晋级。这个分数衡量来源案之间的迁移，接收案仍需单独验证。
- 优化器接收数值特征、配对下标与权重。接收案保存来源编号、授权组合摘要、版本和指标，使用时在内存重建排序器。外部模型复核沿用本案或默认排序。材料版本不符、来源标注实际改变、授权到期或撤回时，依赖版本停止用于后续重排。续期或替换名单后需重新评测，重新授权不会恢复原版本。

接口以 `/cases/{case_id}/dossier` 为根路径。读取当前 `revision` 后提交 `learning/consent`、`learning/label`、`learning/train`、`learning/promote`、`learning/rollback`、`learning/forget` 或 `transfer/consent`、`transfer/train`、`transfer/promote`、`transfer/clear`。版本冲突时刷新并重新核对报告和引文编号，避免自动重放旧标注。字段、校验和响应定义见 [案件记忆路由](../backend/app/api/dossier.py)。

### 从原稿和修改稿提取写作偏好

每份最多 8,192 字。只调整表达，保持事实与法律判断一致。提交前自行清理身份信息、案号和商业秘密，勾选跨案件风格用途授权及人工脱敏确认。后端会收到两份文本。学习状态保存序号、段落、句长、标题、连接词、篇幅的特征差值，以及加盐去重指纹、授权记录和版本信息。原稿正文不会被拼入学习提示。另行保存的文稿仍按其原有范围保留。

| 用途 | 原稿 | 修改稿 |
| --- | --- | --- |
| 训练 | 核对合同，补充说明。 | 一、核对合同。二、补充说明。 |
| 训练 | 清点票据，登记份数。 | 一、清点票据。二、登记份数。 |
| 验证 | 查收图纸，检查页码。 | 一、查收图纸。二、检查页码。 |

至少两对训练样本及一对独立来源的验证样本。选择「训练新版本」后，超过半数验证对偏向修改稿才允许启用，平局不计命中。最多 200 对样本、10 个版本。撤销训练样本会删除依赖版本，增删验证样本会重新验证全部版本，失去资格的当前版本自动停用。风格命中率不能用来判断法律结论或引证质量。

## 准备隔离环境

下文命令均从 `backend` 目录的 PowerShell 运行。使用独立 Python 环境，后端依赖见 [requirements.txt](../backend/requirements.txt)，生成和训练另需 [requirements-dpo.txt](../backend/requirements-dpo.txt)。先在获准联网的环境准备依赖、模型及公开网页缓存，再移入受控环境。仅使用有权训练的可信本地基座，目录应含配置、分词器、对话模板和 safetensors 权重，支持独立的 `q_proj`、`v_proj` 投影。离线变量无法替代主机网络隔离。

以下路径均为示例。每次运行使用新的输出目录，保留既有批次、原始答卷和报告。各节使用同一组路径，另开终端时重新设置。

```powershell
$lab = 'D:/eval/review-01'
$long = 'D:/eval/long-cache'
$single = 'D:/eval/single-cache'
$model = 'D:/models/base'
New-Item -ItemType Directory -Path $lab -ErrorAction Stop
```

**仅在首次准备公开正文缓存时联网**。下列命令按冻结清单获取官网正文。已有匹配缓存可直接跳过。正文长度或摘要不一致时，保留异常副本，核对来源和版本，勿覆盖金标。网页及题面可能含公开当事人信息，须限制访问。公开可读不表示可用于训练。

```powershell
python scripts/p14_bench.py --corpus $long --fetch
python scripts/p15_bench.py --corpus $single --fetch
```

## 选择法律评测任务

下表的来源清单均在 `backend/scripts`。公开案件的案号和网址可用于核对原文。短答按题面所给材料评分，裁判全文可能另有信息。不同集合有历史复用，题量不能直接相加作为独立案件数。

| 任务与清单 | 材料及范围 | 应重点查看 |
| --- | --- | --- |
| 软件知识产权检索与争点 `p11_cases.json`、`p11_challenge.json` | 最高人民法院知识产权法庭公开软件著作权和开发合同案例，基础组 8 案、挑战组另 6 案，共 56 个检索任务、14 道争点题 | 分组查看前 3 项召回、首条相关结果排名、引文范围、无据拒答和争点依据 |
| 中文短答 `p12_gold.json`、`p12_blind.json` | 最高人民法院指导性案例 273 至 285 号共 13 题，另有 272 号、286 至 291 号共 7 道历史留出题 | 引文编号、金额与单位、错误拒答。独立短答命令只评前 13 题，训练复算分列两组 |
| 混合短答 `p13_gold.json` | 104 题、62 组材料。34 组复用前述摘要，10 组取自指导性案例 262 至 271 号，18 组虚构 | 75 题有据、29 题应拒答。将新来源、复用材料和虚构长卷分开查看 |
| 长卷检索与计算 `p14_bench_gold.json` | 12 组、48 题。9 组最高人民法院指导性案例从 34 份正文混合检索，3 组中国证监会行政处罚决定书各自单篇检索 | 事实提取、两处依据计算、证据不足。混合检索仅用于离线评测 |
| 单案检索 `p15_bench_gold.json` | 最高人民法院官网 100 份指导性案例、500 题，其中 400 题可答，100 题应拒答。排除此前登记的来源 | 检索未命中仍计入分母。先核对原文区间覆盖，再核对最终答案与引用 |
| 文书 `p16_writing_cases.json` | 12 个虚构案件，民事起诉状、民事答辩状、代理词、法律意见书各 3 篇 | 48 个必要事实及引证、相反信息、无关材料、无依据的法律陈述。`L1` 仅为仓库目录摘要，时效和适用性须另核 |
| 证据立场 `p17_bench_questions.json`、`p17_bench_labels.json` | 18 个虚构争议、90 条材料，含 6 道只有单侧证据的问题 | 支持与反驳集合、方向颠倒、误选、漏选、拒答及平衡准确率 |
| 相似干扰 `p18_bench_questions.json`、`p18_bench_labels.json` | 16 个虚构题族、32 题，按题族分为 16 道拟合题和 16 道测试题 | 两组都排除在偏好训练外。复用同一组投票检验重排稳定性，不能当成多次独立模型作答 |

**评测隔离**　组织者持有题库、参考标注及评分程序。作答端只接收导出的题面。先锁定基座、提示、检索配置及答卷，再评分。公开金标、反复查看过的题及选轮所用开发集适合回归或诊断。希望验证泛化时应另外保留未参与开发的来源案件，按同源组隔离，由独立人员复核。不能排除公开原文已进入基座预训练，也不能把工程侧标注当成律师共识。

### 导出题面与独立计分

```powershell
python scripts/benchmark_p11_legal.py --questions "$lab/basic.json" --report "$lab/retrieval.json"
python scripts/benchmark_p11_legal.py --cohort challenge --questions "$lab/challenge.json" --report "$lab/challenge-score.json"
python scripts/p12_eval.py --questions --out "$lab/short.json"
python scripts/p13_eval.py --questions --out "$lab/mixed.json"
python scripts/p14_bench.py --corpus $long --questions --out "$lab/long.json"
python scripts/p15_bench.py --corpus $single --questions --out "$lab/single.json"
python scripts/p16_writing.py --questions --out "$lab/writing.json"
python scripts/p17_bench.py questions --out "$lab/disputes.json"
python scripts/p18_eval.py questions --out "$lab/contrast.json"
```

检索报告中 `issues` 为空时只完成检索。争点答卷为每案一条含 `id`、`answer`、`basis` 的 JSON 数组，事实编号从 1 起。中文短答使用题号到字符串的 JSON 对象，每题一次。保留数值、原单位及 `[E1]` 等引文编号，材料不足时只写 `材料不足`。长卷计算题要同时给足操作数的依据。按任务分别提交答卷，以下文件名与上面题面一一对应。

```powershell
python scripts/benchmark_p11_legal.py --predictions "$lab/basic-answers.json" --report "$lab/basic-grade.json"
python scripts/benchmark_p11_legal.py --cohort challenge --predictions "$lab/challenge-answers.json" --report "$lab/challenge-grade.json"
python scripts/p12_eval.py --answers "$lab/short-answers.json" --out "$lab/short-grade.json"
python scripts/p13_eval.py --answers "$lab/mixed-answers.json" --out "$lab/mixed-grade.json"
python scripts/p14_bench.py --corpus $long --answers "$lab/long-answers.json" --out "$lab/long-grade.json"
python scripts/p15_bench.py --corpus $single --answers "$lab/single-answers.json" --out "$lab/single-grade.json"
python scripts/p16_writing.py --answers "$lab/drafts.json" --out "$lab/writing-grade.json"
python scripts/p16_writing_review.py --answers "$lab/drafts.json" --out "$lab/writing-review.html"
python scripts/p17_bench.py score --answers "$lab/disputes-answers.json" --out "$lab/disputes-grade.json"
```

相似干扰评测使用本地模型运行记录，`p17_predict.py` 需要 CUDA。保留原编号和两个方向的投票，冲突时暂缓。`p19_eval.py` 在相同投票下比较按题族平衡的排序与筛选，检查排列和全角变体。排序分数不能解释为真实性概率。

```powershell
python scripts/p17_predict.py --input "$lab/contrast.json" --model $model --individual --out "$lab/raw.json"
python scripts/p18_eval.py grade --run "$lab/raw.json" --out "$lab/contrast-grade.json"
python scripts/p19_eval.py --run "$lab/raw.json" --out "$lab/rank.json"
```

### 组织双人盲审

分别分发各自的问卷。不要同时交付金标、模型预测或另一位审阅人的意见。单案任务要求标出最短依据，计算题分别标出操作数。字符位置按规范化正文的 Unicode 码点计数，从零起，包含起点、不含终点。`--merge` 使用两位审阅人实际交回的文件路径。

```powershell
python scripts/p15_review.py --corpus $single --reviewers R01 R02 --export --out "$lab/forms"
python scripts/p15_review.py --corpus $single --reviewers R01 R02 --merge "$lab/review-R01.json" "$lab/review-R02.json" --out "$lab/merged.json"
python scripts/p17_bench_review.py export --reviewers A17 B17 --out "$lab/direction-forms"
python scripts/p17_bench_review.py merge --reviewers A17 B17 --files "$lab/review-A17.json" "$lab/review-B17.json" --out "$lab/direction-merged.json"
```

答案或证据区间分歧、主动标记、两人一致却偏离预设标注等都会进入待裁决清单。由第三人回查原文并另记决定。程序不核验人员身份或独立性，不自动修改题库或生成训练样本。

## 用虚构偏好做一次离线演练

在单独的测试终端设置上文的 `$lab`、`$long`、`$single` 和 `$model`。使用全新批次路径。以下临时信任摘要仅供内置虚构演练，结束后关闭终端，勿覆盖真实签批环境。仅核对批次时运行到 `audit` 即可。

```powershell
$inputs = @('--batch', "$lab/batch", '--corpus', $long, '--p15-corpus', $single)
$info = python scripts/p19_data.py demo @inputs | ConvertFrom-Json
if ($LASTEXITCODE) { throw '演练签发失败' }
$env:LEXFLOW_P14_TRUST_SHA256 = $info.trust_sha256
$env:LEXFLOW_P16_PANEL_SHA256 = $info.panel_sha256
python scripts/p16_pool.py summary @inputs
if ($LASTEXITCODE) { throw '复核汇总失败' }
python scripts/p14_feedback.py audit @inputs
if ($LASTEXITCODE) { throw '批次核验失败' }
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
python scripts/p19_train.py @inputs --model $model --out "$lab/training.json" --device cpu --confirm-offline-training
```

内置演练按 20 个虚构事项划分，训练 16 组共 80 对，开发 4 组共 20 对。覆盖事实、引用、拒答、时序及主体五类错误。签名由程序模拟，不能表明真实授权或律师审查。`p19_train.py` 只接受内置虚构偏好，不导出权重，演练状态始终为 `blocked`。

三轮实验冻结基座，仅更新查询和值投影的秩 4 LoRA。优化目标结合直接偏好优化（DPO）、首选答案监督和保留原有胜出的约束。每轮最多追加回放四分之一的训练样本。开发集不产生梯度，优先选择丢失原有胜出最少的轮次，再比较原始胜数、按词元归一化的胜数和平均优势。相对概率改善不保证实际生成改善。需对照 `dev_generation` 的自由生成结果及 `base`、`candidate` 的固定短答复测，逐题查看新增正确、原有失分及错误拒答。开发集已参与选择轮次，不能当作独立盲测。

无需完整语料时，可用 `python scripts/p12.py audit --demo` 核对内置中文演练，或在具备模型依赖的环境中用 `python scripts/check_offline_dpo.py` 检查微型随机模型的训练和跨进程复算。`offline_dpo.py` 的基础演练和 `p12.py` 的独立登记机制均不执行下文的完整双人审阅流程。受控部署应分开管理实验与正式训练入口。

## 管理真实偏好批次

### 准备材料、用途和签名人

使用独立受控目录，先核对逐案凭据能否覆盖脱敏分发、指定审阅人及跨案生成模型训练。将身份映射和授权原件另行保存。五人分别保管各自的加密 PEM 私钥。管理员核实身份、岗位与公钥后，通过独立渠道为任务预置 `LEXFLOW_P14_TRUST_SHA256` 和 `LEXFLOW_P16_PANEL_SHA256`，分别对应解析后的 `trust.json`、`panel.json` 的规范化摘要。计算函数见 [digest](../backend/app/services/p12_governance.py)。不得让提交人从待审文件自行设置信任值。签名只能核验记录与指定密钥的对应关系，人员独立性、专业资质与授权真实性仍须另行核实。

| 批次文件 | 内容 |
| --- | --- |
| `trust.json` | `purpose` 为 `lexflow-p14-cross-case-preference-v1`。`keys` 对应 `authority`、`privacy`、`legal`。`revoked` 列出撤销的样本、案件、同源组或授权代号 |
| `panel.json` | `first`、`second` 对应两名独立审阅律师。五把 Ed25519 公钥均应不同，使用 32 字节原始公钥的 64 位小写十六进制表示 |
| `feedback.json` | 仅含 `purpose`、`synthetic`、`valid_from`、`valid_until`、`rows`。用途与 `trust.json` 一致，真实批次 `synthetic` 为 `false`。每批 2 至 1,000 行 |
| `grants.json` | 按 `authorization_id` 索引，每条含 `source_id`、`scope`、`redacted`、`valid_from`、`valid_until`、`proof_sha256`。`scope` 固定为 `lexflow-p16-independent-review-v1`，`redacted` 须为 `true`，凭证摘要为 64 位小写十六进制 |

批次和逐案授权以 UTC 秒为准，如 `2027-01-01T00:00:00Z`，含开始时刻、不含结束时刻，跨度最多 365 天。逐案授权须当前有效并覆盖批次期限。每条偏好行包含以下字段。

- `id`、`source_id`、`family_id`、`authorization_id` 分别代表样本、来源案、同源案件组、授权。使用稳定、无身份含义的 32 位小写十六进制代号。`cross_case_training` 须为布尔值 `true`。
- `split` 为 `train` 或 `dev`。分发前按同源组固定分区，同案、关联案、摘录和改写不得跨区。入池前后都要保留两个分区。`error_kind` 从 `fact`、`citation`、`abstention`、`sequence`、`role` 中选择。
- `prompt` 逐行写入 `材料`、一行或多行 `[E1] 证据文本`、`问题`、提问正文。`chosen` 为以证据编号结尾的一句中文，或单独的 `材料不足`。`rejected` 为拒选答案。每段最多 8,192 字。引文编号存在不代表主体、时序和内容正确。

分发前和入池后复核敏感信息、同源组、题面及正文重合。连续片段与数字归一化检查可能误拦常用条款，也可能漏掉同义改写、关系身份和商业秘密。须人工复核提问、证据和两份答案。评测题库、来源或分组改变后另起目录，重新放行、表决和签批，保留原记录。

### 放行、表决和最终签批

在正式受控终端重新设置 `$long`、`$single`、`$model`。下面各角色命令由本人在独立环境运行，密钥变量指向个人加密 PEM 文件。分别准备两处受控分发目录。`$scope` 须由签名人核对 `inspect` 返回的 `scope` 后填写。

```powershell
$batch = 'D:/approved/batch-01'
$inputs = @('--batch', $batch, '--corpus', $long, '--p15-corpus', $single)
python scripts/p16_pool.py inspect @inputs
python scripts/p16_pool.py release @inputs --role authority --key $authorityKey --confirm-scope $scope
python scripts/p16_pool.py release @inputs --role privacy --key $privacyKey --confirm-scope $scope
python scripts/p16_pool.py sheet @inputs --role first --out D:/review1/sheet.json
python scripts/p16_pool.py sheet @inputs --role second --out D:/review2/sheet.json
```

每人只接收自己的问卷，复制为 `filled.json`，逐题填写 `vote`、`error_kind`、`evidence`。选择 `A` 或 `B` 后填写错误类别及所选答案中按顺序出现的证据编号。选择“材料不足”时证据列表为空。两项都错、证据有争议、可能泄密或无法判断时投 `hold`，错误类别留空字符串、证据留空列表。各自确认问卷中的范围后签名。

```powershell
python scripts/p16_pool.py vote --sheet D:/review1/sheet.json --filled D:/review1/filled.json --key $firstKey --confirm-scope $scope --out D:/review1/vote-first.json
python scripts/p16_pool.py vote --sheet D:/review2/sheet.json --filled D:/review2/filled.json --key $secondKey --confirm-scope $scope --out D:/review2/vote-second.json
```

将两个签名文件按原名汇总到 `$batch`。执行以下检查。主动暂缓、律师分歧、两人意见与提交方向或分类不符、仅表面修改及数字缺乏引文支持的行均不入池，不自动反转偏好。检查 `review.quality` 中的类别缺失、来源集中度和训练调度。调度仅分散连续同类样本，不改变每类总数。

```powershell
python scripts/p16_pool.py summary @inputs
python scripts/p14_feedback.py inspect @inputs
```

授权、隐私、法律三方各自复核完整入池范围和 `request_sha256`，将本人核对的摘要赋给 `$request`，分别签署。汇总 `authority.json`、`privacy.json`、`legal.json` 到同一批次目录。训练机仅需公钥及签名。

```powershell
python scripts/p14_feedback.py sign @inputs --role authority --key $authorityKey --confirm-request $request
python scripts/p14_feedback.py sign @inputs --role privacy --key $privacyKey --confirm-request $request
python scripts/p14_feedback.py sign @inputs --role legal --key $legalKey --confirm-request $request
```

### 审计、训练与复算

真实批次入口要求双审记录、当前质量策略、完整留出检查及非空的训练与开发分区。`$out` 应是尚未创建的路径，父目录已存在，且与所有输入目录相互独立。运行失败时保留现场，在新目录复核。训练和复算使用相同基座、环境与设备，默认 CPU，可同时改为 `--device cuda`。

```powershell
$out = 'D:/runs/candidate-01'
$run = @('--model', $model, '--out', $out, '--device', 'cpu')
python scripts/p20_lora.py audit @inputs
if ($LASTEXITCODE) { throw '批次核验失败' }
python scripts/p20_lora.py train @inputs @run --confirm-offline-training
if ($LASTEXITCODE) { throw '训练失败' }
python scripts/p20_lora.py verify @inputs @run
```

此入口运行一轮中文偏好与监督联合训练，仅训练分区更新适配器。检查 `report.json` 与 `adapter` 的对应关系。`verify` 复核输入绑定并重做 13 道初始短答与 7 道历史留出题，其他题库用于污染检查。复算一致表明这次运行可重现，不能证明文书质量改善。候选上线前仍需另做新来源盲测、法律复核及部署审批。

### 撤销授权与隔离产物

1. 停止使用相关权重和训练任务，终止继续持有旧环境的进程。由管理员在受控 `trust.json` 的 `revoked` 中加入对应代号，重新核实并更新固定摘要。脚本在多个操作节点复查授权，不会实时监听外部台账。
2. 对每个曾使用该批次的训练报告执行影响检查。`quarantine` 表示须隔离，`verify_required` 仍需完整复算，均不能直接作为继续使用许可。

```powershell
python scripts/p14_feedback.py impact --report "$out/report.json" --trust "$batch/trust.json"
```

3. 按台账追踪并处置已分发的批次、适配器、备份及下游副本。剔除被撤销的来源，重新签批并从干净基座训练。删除工作台标注不能让离线文件自动消失，已保存的报告和已导出的文稿也需独立管理。

## 回归测试入口

在隔离环境设置缓存目录。涉及模型的测试需安装可选依赖。用 `-rs` 查看实际跳过项，缺少外部资源时应单独记录覆盖缺口。

```powershell
$env:P14_CORPUS = $long
$env:P15_CORPUS = $single
python -m pytest --noconftest -q -rs tests/test_p10_api.py tests/test_p10_ranker.py tests/test_p11_transfer.py tests/test_p13_workbench.py tests/test_p20_learning.py
python -m pytest --noconftest -q -rs tests/test_p11_legal_eval.py tests/test_p12_eval.py tests/test_p13_eval.py tests/test_p14_bench.py tests/test_p15_bench.py tests/test_p15_review.py tests/test_p16_writing.py tests/test_p17_bench.py
python -m pytest --noconftest -q -rs tests/test_p12_governance.py tests/test_p14_governance.py tests/test_p15_governance.py tests/test_p16_pool.py tests/test_p17_quality.py tests/test_p18_retention.py tests/test_p19_train.py
```
