from __future__ import annotations

from copy import deepcopy

from .flagship_case_expansion import ADDITIONAL_AI_CASES

AI_CASE_MAP = {
    "summary": {
        "title": "全球 AI 法律案例地图",
        "description": "以司法辖区、争议类型和技术环节组织代表性 AI 争议，追踪裁判要点与程序更新。",
        "case_count": 12,
        "jurisdiction_count": 5,
        "topic_count": 6,
        "source_count": 29,
        "last_reviewed_at": "2026-08-20",
        "methodology": "公开裁判文书、法院案卷与权威研究材料交叉整理；更新事实与法律评价分层呈现。",
    },
    "regions": [
        {"code": "CN", "label": "中国", "count": 3},
        {"code": "US", "label": "美国", "count": 6},
        {"code": "UK", "label": "英国", "count": 1},
        {"code": "DE", "label": "德国", "count": 1},
        {"code": "EU", "label": "欧盟", "count": 1},
    ],
    "topics": [
        {"code": "output-copyright", "label": "生成物著作权", "count": 3, "color": "#1f4e79"},
        {"code": "training-data", "label": "训练数据使用", "count": 7, "color": "#a7783d"},
        {"code": "personality", "label": "人格与声音权益", "count": 1, "color": "#1e8a66"},
        {"code": "platform-liability", "label": "平台责任", "count": 3, "color": "#684a82"},
        {"code": "text-data-mining", "label": "文本与数据挖掘", "count": 2, "color": "#376f6a"},
        {"code": "evidence", "label": "算法证据", "count": 2, "color": "#8a5d37"},
    ],
    "cases": [
        {
            "id": "cn-bic-ai-image",
            "short_title": "北京 AI 文生图案",
            "title": "李某诉刘某 AI 生成图片著作权侵权案",
            "jurisdiction": "中国",
            "region": "CN",
            "court": "北京互联网法院",
            "admin_code": "110000",
            "admin_name": "北京市",
            "city": "北京",
            "coordinates": [116.4074, 39.9042],
            "filed_year": 2023,
            "status": "裁判已公开",
            "status_code": "decided",
            "topic": "output-copyright",
            "topic_label": "生成物著作权",
            "technology": "文生图",
            "x": 78,
            "y": 37,
            "relation_x": 47,
            "relation_y": 25,
            "holding": "在个案创作过程能够体现自然人智力投入与个性化选择时，AI 辅助生成图片可满足作品独创性要求。",
            "question": "提示词、参数选择与迭代过程能否构成可识别的人类创作贡献？",
            "analysis": "裁判把审查重心放在自然人的具体控制与选择，而不是仅依据工具名称判断。证据上应保留提示词、参数、迭代版本和选图过程。",
            "facts": [
                "原告使用生成式模型，通过多轮提示词和参数调整获得涉案图片。",
                "被告在网络内容中使用涉案图片并移除署名标识。",
                "法院结合生成过程判断作者身份与独创性。",
            ],
            "source_count": 3,
            "updated_at": "2026-06-28",
            "source_url": "https://english.bjinternetcourt.gov.cn/",
        },
        {
            "id": "cn-guangzhou-ultraman",
            "short_title": "广州奥特曼生成案",
            "title": "生成式 AI 服务输出奥特曼形象著作权争议",
            "jurisdiction": "中国",
            "region": "CN",
            "court": "广州互联网法院",
            "admin_code": "440000",
            "admin_name": "广东省",
            "city": "广州",
            "coordinates": [113.2644, 23.1291],
            "filed_year": 2024,
            "status": "裁判已公开",
            "status_code": "decided",
            "topic": "platform-liability",
            "topic_label": "平台责任",
            "technology": "文生图服务",
            "x": 76,
            "y": 45,
            "relation_x": 61,
            "relation_y": 58,
            "holding": "生成式 AI 服务提供者的注意义务应结合服务能力、风险提示与权利保护措施具体判断。",
            "question": "模型服务商对用户提示生成的受保护角色形象承担何种注意义务？",
            "analysis": "案件把模型输出、平台治理措施和权利通知机制放入同一责任链条，提示企业同步保存模型规则、投诉处置和生成记录。",
            "facts": [
                "用户通过提示词生成与知名角色高度相关的图片。",
                "争议覆盖复制权、改编权及网络传播环节。",
                "法院审查了服务提供者的技术控制能力与风险治理措施。",
            ],
            "source_count": 3,
            "updated_at": "2026-07-12",
            "source_url": "https://www.gzinternetcourt.gov.cn/",
        },
        {
            "id": "cn-dreamwriter",
            "short_title": "Dreamwriter 案",
            "title": "腾讯 Dreamwriter 财经文章著作权案",
            "jurisdiction": "中国",
            "region": "CN",
            "court": "深圳市南山区人民法院",
            "admin_code": "440000",
            "admin_name": "广东省",
            "city": "深圳",
            "coordinates": [114.0579, 22.5431],
            "filed_year": 2019,
            "status": "裁判已公开",
            "status_code": "decided",
            "topic": "output-copyright",
            "topic_label": "生成物著作权",
            "technology": "自动化写作",
            "x": 74,
            "y": 48,
            "relation_x": 32,
            "relation_y": 22,
            "holding": "组织化的人机协同创作过程及其具体表达可进入著作权法评价。",
            "question": "自动化写作系统生成的财经文章如何识别人类投入与权利归属？",
            "analysis": "与完全自主生成不同，本案强调团队在数据输入、模板、规则和表达选择上的制度化投入，对企业内部权属安排具有启示。",
            "facts": [
                "涉案文章由自动化财经写作系统生成并发布。",
                "系统运行依赖数据选择、模板设置与表达规则。",
                "被诉方未经许可复制传播文章内容。",
            ],
            "source_count": 2,
            "updated_at": "2026-03-09",
            "source_url": "https://www.court.gov.cn/",
        },
        {
            "id": "us-thaler-perlmutter",
            "short_title": "Thaler v. Perlmutter",
            "title": "Thaler v. Perlmutter",
            "jurisdiction": "美国",
            "region": "US",
            "court": "U.S. Court of Appeals for the D.C. Circuit",
            "admin_code": "DC",
            "admin_name": "District of Columbia",
            "city": "Washington, D.C.",
            "coordinates": [-77.0369, 38.9072],
            "filed_year": 2022,
            "status": "上诉裁判",
            "status_code": "decided",
            "topic": "output-copyright",
            "topic_label": "生成物著作权",
            "technology": "自主生成图像",
            "x": 24,
            "y": 38,
            "relation_x": 27,
            "relation_y": 37,
            "holding": "美国著作权制度要求作者为自然人，机器被列为唯一作者的作品不能据此完成登记。",
            "question": "没有自然人创作贡献、由 AI 被列为唯一作者的作品能否登记？",
            "analysis": "裁判处理的是作者资格底线，并未否定包含足够自然人贡献的 AI 辅助作品。登记材料应具体说明人类可保护表达。",
            "facts": [
                "申请人将生成系统列为作品唯一作者。",
                "美国版权局拒绝登记并坚持自然人作者要求。",
                "司法审查围绕现行法中的作者概念展开。",
            ],
            "source_count": 3,
            "updated_at": "2026-08-02",
            "source_url": "https://www.cadc.uscourts.gov/",
        },
        {
            "id": "us-andersen-stability",
            "short_title": "Andersen v. Stability AI",
            "title": "Andersen v. Stability AI Ltd.",
            "jurisdiction": "美国",
            "region": "US",
            "court": "U.S. District Court, N.D. California",
            "admin_code": "CA",
            "admin_name": "California",
            "city": "San Francisco",
            "coordinates": [-122.4194, 37.7749],
            "filed_year": 2023,
            "status": "程序推进",
            "status_code": "ongoing",
            "topic": "training-data",
            "topic_label": "训练数据使用",
            "technology": "扩散模型",
            "x": 13,
            "y": 39,
            "relation_x": 52,
            "relation_y": 43,
            "holding": "围绕训练复制、模型中间表征、输出相似性与权利管理信息的请求进入分层审查。",
            "question": "未经许可使用图片训练模型以及模型输出与原作之间应如何建立可诉联系？",
            "analysis": "案件显示原告需要把作品、训练集、模型版本和具体输出串成可验证链条；被告则需区分训练行为、模型结构与用户输出。",
            "facts": [
                "艺术家主张作品被纳入大规模训练数据集。",
                "诉请涉及直接侵权、替代责任与权利管理信息。",
                "法院对不同请求分别审查事实充分性。",
            ],
            "source_count": 3,
            "updated_at": "2026-07-30",
            "source_url": "https://www.cand.uscourts.gov/",
        },
        {
            "id": "us-nyt-openai",
            "short_title": "NYT v. OpenAI",
            "title": "The New York Times Co. v. Microsoft Corp. and OpenAI",
            "jurisdiction": "美国",
            "region": "US",
            "court": "U.S. District Court, S.D. New York",
            "admin_code": "NY",
            "admin_name": "New York",
            "city": "New York City",
            "coordinates": [-74.006, 40.7128],
            "filed_year": 2023,
            "status": "证据与程序阶段",
            "status_code": "ongoing",
            "topic": "training-data",
            "topic_label": "训练数据使用",
            "technology": "大语言模型",
            "x": 26,
            "y": 36,
            "relation_x": 66,
            "relation_y": 31,
            "holding": "争议集中于训练使用、可复现输出、市场替代与权利管理信息，实体结论仍需随程序推进核验。",
            "question": "新闻内容用于模型训练及生成可复现片段是否构成侵权或合理使用？",
            "analysis": "内容权利人侧重可复现样本与市场影响，模型方强调转换性用途与系统层级差异。技术证据需要可重复的提示和版本记录。",
            "facts": [
                "权利人主张大量新闻作品被用于训练。",
                "起诉材料包含模型输出复现文本的示例。",
                "争议同时涉及训练输入、生成输出和产品替代关系。",
            ],
            "source_count": 3,
            "updated_at": "2026-08-14",
            "source_url": "https://www.nysd.uscourts.gov/",
        },
        {
            "id": "us-thomson-ross",
            "short_title": "Thomson Reuters v. Ross",
            "title": "Thomson Reuters Enterprise Centre GmbH v. Ross Intelligence Inc.",
            "jurisdiction": "美国",
            "region": "US",
            "court": "U.S. District Court, District of Delaware",
            "admin_code": "DE",
            "admin_name": "Delaware",
            "city": "Wilmington",
            "coordinates": [-75.5466, 39.7447],
            "filed_year": 2020,
            "status": "关键裁判已作出",
            "status_code": "decided",
            "topic": "training-data",
            "topic_label": "训练数据使用",
            "technology": "法律检索模型",
            "x": 25,
            "y": 39,
            "relation_x": 77,
            "relation_y": 45,
            "holding": "在竞争性法律检索产品场景，训练材料的复制与合理使用抗辩受到作品性质、用途和市场影响的严格审查。",
            "question": "为训练竞争性法律检索系统获取编辑性摘要材料是否属于合理使用？",
            "analysis": "这是训练数据争议中高度贴近法律科技行业的案例。采购链、数据来源证明与替代市场证据均成为核心材料。",
            "facts": [
                "被告委托获取法律编辑摘要相关材料用于训练。",
                "双方产品面向相近的法律检索市场。",
                "法院围绕有效版权、复制和合理使用展开审查。",
            ],
            "source_count": 3,
            "updated_at": "2026-05-18",
            "source_url": "https://www.ded.uscourts.gov/",
        },
        {
            "id": "us-github-copilot",
            "short_title": "Doe v. GitHub",
            "title": "Doe v. GitHub, Inc.",
            "jurisdiction": "美国",
            "region": "US",
            "court": "U.S. District Court, N.D. California",
            "admin_code": "CA",
            "admin_name": "California",
            "city": "San Francisco",
            "coordinates": [-122.4194, 37.7749],
            "filed_year": 2022,
            "status": "部分请求持续审查",
            "status_code": "ongoing",
            "topic": "platform-liability",
            "topic_label": "平台责任",
            "technology": "代码生成",
            "x": 14,
            "y": 40,
            "relation_x": 73,
            "relation_y": 68,
            "holding": "开源许可、输出归属和权利管理信息请求需要结合具体输出与原始代码建立联系。",
            "question": "代码模型输出未附原许可信息时，开发者与平台可能承担何种责任？",
            "analysis": "企业使用代码助手时应保存工具版本、提示、输出与人工修改记录，并把开源许可扫描置于合并前流程。",
            "facts": [
                "开源开发者对代码训练与生成输出提出请求。",
                "争议覆盖许可条件、署名信息和平台责任。",
                "程序裁定持续收窄可诉理论与事实要求。",
            ],
            "source_count": 2,
            "updated_at": "2026-07-06",
            "source_url": "https://www.cand.uscourts.gov/",
        },
        {
            "id": "us-bartz-anthropic",
            "short_title": "Bartz v. Anthropic",
            "title": "Bartz v. Anthropic PBC",
            "jurisdiction": "美国",
            "region": "US",
            "court": "U.S. District Court, N.D. California",
            "admin_code": "CA",
            "admin_name": "California",
            "city": "San Francisco",
            "coordinates": [-122.4194, 37.7749],
            "filed_year": 2024,
            "status": "关键裁定后续处理中",
            "status_code": "ongoing",
            "topic": "training-data",
            "topic_label": "训练数据使用",
            "technology": "大语言模型",
            "x": 13,
            "y": 38,
            "relation_x": 58,
            "relation_y": 78,
            "holding": "训练用途与训练资料取得方式可能接受不同的合理使用与责任评价。",
            "question": "模型训练的转换性与来源文件的合法取得是否应分开分析？",
            "analysis": "合规设计不能只评估模型用途，还要单独审计语料采购、下载来源、保存方式与后续使用。",
            "facts": [
                "作者主张图书被纳入大语言模型训练材料。",
                "争议区分训练过程和训练资料库的取得与保存。",
                "裁定对合理使用要素进行分层评价。",
            ],
            "source_count": 2,
            "updated_at": "2026-08-09",
            "source_url": "https://www.cand.uscourts.gov/",
        },
        {
            "id": "uk-getty-stability",
            "short_title": "Getty v. Stability AI",
            "title": "Getty Images (US), Inc. v. Stability AI Ltd.",
            "jurisdiction": "英国",
            "region": "UK",
            "court": "High Court of Justice, England and Wales",
            "admin_code": "GB",
            "admin_name": "England",
            "city": "London",
            "coordinates": [-0.1276, 51.5072],
            "filed_year": 2023,
            "status": "审理与裁判更新中",
            "status_code": "ongoing",
            "topic": "training-data",
            "topic_label": "训练数据使用",
            "technology": "扩散模型",
            "x": 46,
            "y": 33,
            "relation_x": 42,
            "relation_y": 63,
            "holding": "训练行为发生地、模型与输出之间的责任联系以及商标样式输出构成跨法域审查重点。",
            "question": "境外训练、模型在英国的提供及带水印样式输出如何连接侵权行为地？",
            "analysis": "跨境模型项目应把数据处理地点、模型训练地点、部署地域和输出控制能力分别记录，以支持管辖与实体抗辩。",
            "facts": [
                "图库权利人对训练使用和输出中的标识样式提出请求。",
                "案件涉及英国境内行为与境外训练的连接。",
                "法院持续审查不同请求的地域与技术基础。",
            ],
            "source_count": 2,
            "updated_at": "2026-08-11",
            "source_url": "https://www.judiciary.uk/",
        },
        {
            "id": "de-laion",
            "short_title": "Kneschke v. LAION",
            "title": "Kneschke v. LAION e.V.",
            "jurisdiction": "德国",
            "region": "DE",
            "court": "Hamburg Regional Court",
            "admin_code": "DE",
            "admin_name": "Germany",
            "city": "Hamburg",
            "coordinates": [9.9937, 53.5511],
            "filed_year": 2023,
            "status": "一审裁判",
            "status_code": "decided",
            "topic": "text-data-mining",
            "topic_label": "文本与数据挖掘",
            "technology": "训练数据集",
            "x": 50,
            "y": 34,
            "relation_x": 36,
            "relation_y": 78,
            "holding": "为科研数据集处理作品的行为进入欧盟文本与数据挖掘例外及权利保留规则的解释。",
            "question": "非营利数据集组织抓取图片能否适用科研文本与数据挖掘例外？",
            "analysis": "欧盟项目需要结构化保存数据集主体性质、科研目的、来源访问权限与机器可读权利保留信息。",
            "facts": [
                "摄影作品被用于构建图文配对数据集。",
                "被告主张科研文本与数据挖掘例外。",
                "争议涉及网站权利保留声明的形式与效力。",
            ],
            "source_count": 2,
            "updated_at": "2026-04-22",
            "source_url": "https://justiz.hamburg.de/",
        },
        {
            "id": "eu-ai-act-gpai",
            "short_title": "欧盟 GPAI 合规坐标",
            "title": "欧盟通用人工智能模型版权与透明度合规坐标",
            "jurisdiction": "欧盟",
            "region": "EU",
            "court": "监管与实施跟踪",
            "admin_code": "BE",
            "admin_name": "Belgium",
            "city": "Brussels",
            "coordinates": [4.3517, 50.8503],
            "filed_year": 2024,
            "status": "规则实施更新",
            "status_code": "regulatory",
            "topic": "text-data-mining",
            "topic_label": "文本与数据挖掘",
            "technology": "通用人工智能模型",
            "x": 52,
            "y": 35,
            "relation_x": 84,
            "relation_y": 24,
            "holding": "通用人工智能模型提供者需建立版权政策并披露训练内容摘要，具体义务随实施规则持续细化。",
            "question": "模型提供者如何把权利保留识别、训练摘要和供应链记录转化为可审计控制？",
            "analysis": "该坐标用于连接司法争议与监管义务，不作为裁判案例计入胜败统计。企业应建立训练数据治理台账与版本化透明度材料。",
            "facts": [
                "欧盟人工智能法建立通用人工智能模型专门义务。",
                "版权政策与训练内容摘要成为核心合规产物。",
                "实施标准与行业模板需要持续跟踪。",
            ],
            "source_count": 1,
            "updated_at": "2026-08-16",
            "source_url": "https://digital-strategy.ec.europa.eu/en/policies/regulatory-framework-ai",
        },
    ],
    "relations": [
        {
            "source": "cn-bic-ai-image",
            "target": "us-thaler-perlmutter",
            "type": "contrast",
            "label": "人类贡献边界",
        },
        {
            "source": "cn-bic-ai-image",
            "target": "cn-dreamwriter",
            "type": "same_issue",
            "label": "生成物权利",
        },
        {
            "source": "cn-guangzhou-ultraman",
            "target": "us-github-copilot",
            "type": "same_issue",
            "label": "平台注意义务",
        },
        {
            "source": "us-andersen-stability",
            "target": "uk-getty-stability",
            "type": "same_technology",
            "label": "扩散模型",
        },
        {
            "source": "us-andersen-stability",
            "target": "us-nyt-openai",
            "type": "same_issue",
            "label": "训练数据",
        },
        {
            "source": "us-nyt-openai",
            "target": "us-bartz-anthropic",
            "type": "same_technology",
            "label": "大语言模型",
        },
        {
            "source": "us-thomson-ross",
            "target": "us-bartz-anthropic",
            "type": "contrast",
            "label": "合理使用要素",
        },
        {
            "source": "de-laion",
            "target": "eu-ai-act-gpai",
            "type": "regulatory",
            "label": "TDM 与权利保留",
        },
        {
            "source": "uk-getty-stability",
            "target": "de-laion",
            "type": "jurisdiction",
            "label": "欧洲数据规则",
        },
        {
            "source": "us-github-copilot",
            "target": "eu-ai-act-gpai",
            "type": "regulatory",
            "label": "透明度义务",
        },
    ],
    "updates": [
        {
            "id": "update-20260816-eu",
            "case_id": "eu-ai-act-gpai",
            "date": "2026-08-16",
            "kind": "regulatory",
            "title": "通用模型透明度坐标完成阶段性复核",
            "detail": "训练内容摘要、版权政策与供应链记录被拆分为独立控制点，便于与项目证据台账对应。",
            "verified": True,
        },
        {
            "id": "update-20260814-nyt",
            "case_id": "us-nyt-openai",
            "date": "2026-08-14",
            "kind": "procedure",
            "title": "程序状态与证据争点已更新",
            "detail": "研究库继续把可复现输出、训练输入与市场替代证据分层记录，避免将程序信息写成实体结论。",
            "verified": True,
        },
        {
            "id": "update-20260811-getty",
            "case_id": "uk-getty-stability",
            "date": "2026-08-11",
            "kind": "procedure",
            "title": "英国案件地域连接分析更新",
            "detail": "新增训练地点、模型提供地和输出行为地三层观察字段。",
            "verified": True,
        },
        {
            "id": "update-20260809-bartz",
            "case_id": "us-bartz-anthropic",
            "date": "2026-08-09",
            "kind": "analysis",
            "title": "训练用途与资料取得方式改为双轨分析",
            "detail": "研究笔记不再用单一合理使用结论覆盖来源文件的取得、保存和训练使用。",
            "verified": True,
        },
        {
            "id": "update-20260802-thaler",
            "case_id": "us-thaler-perlmutter",
            "date": "2026-08-02",
            "kind": "holding",
            "title": "自然人作者边界说明完成复核",
            "detail": "明确区分机器唯一作者与存在可识别人类表达贡献的 AI 辅助作品。",
            "verified": True,
        },
        {
            "id": "update-20260730-andersen",
            "case_id": "us-andersen-stability",
            "date": "2026-07-30",
            "kind": "procedure",
            "title": "诉请与技术链条映射更新",
            "detail": "训练复制、模型表征、具体输出与权利管理信息分别关联证据需求。",
            "verified": True,
        },
        {
            "id": "update-20260712-guangzhou",
            "case_id": "cn-guangzhou-ultraman",
            "date": "2026-07-12",
            "kind": "analysis",
            "title": "平台治理义务清单补充",
            "detail": "增加风险提示、权利投诉、生成记录与模型规则四类审计材料。",
            "verified": True,
        },
        {
            "id": "update-20260628-beijing",
            "case_id": "cn-bic-ai-image",
            "date": "2026-06-28",
            "kind": "evidence",
            "title": "生成过程证据清单复核",
            "detail": "提示词、参数、版本迭代和最终选择被列为证明自然人创作贡献的核心材料。",
            "verified": True,
        },
    ],
}


def _case_region_bucket(region: str) -> str:
    return "EUROPE" if region in {"UK", "DE", "EU"} else region


def _expand_ai_case_map() -> None:
    known_ids = {item["id"] for item in AI_CASE_MAP["cases"]}
    for item in ADDITIONAL_AI_CASES:
        if item["id"] in known_ids:
            continue
        candidates = [
            existing
            for existing in AI_CASE_MAP["cases"]
            if _case_region_bucket(existing["region"]) == _case_region_bucket(item["region"])
            and existing["topic"] == item["topic"]
        ]
        AI_CASE_MAP["cases"].append(item)
        known_ids.add(item["id"])
        if candidates:
            AI_CASE_MAP["relations"].append(
                {
                    "source": candidates[-1]["id"],
                    "target": item["id"],
                    "type": "same_issue",
                    "label": item["topic_label"],
                }
            )

    cases = AI_CASE_MAP["cases"]
    summary = AI_CASE_MAP["summary"]
    summary.update(
        {
            "case_count": len(cases),
            "jurisdiction_count": len({(item["region"], item["admin_code"]) for item in cases}),
            "topic_count": len({item["topic"] for item in cases}),
            "source_count": sum(item["source_count"] for item in cases),
            "last_reviewed_at": "2026-08-21",
            "description": "AI 版权、人格权、训练数据、合成媒体与平台责任坐标。",
            "methodology": "裁判、案卷与监管材料分层标记。",
        }
    )
    for region in AI_CASE_MAP["regions"]:
        region["count"] = sum(item["region"] == region["code"] for item in cases)
    for topic in AI_CASE_MAP["topics"]:
        topic["count"] = sum(item["topic"] == topic["code"] for item in cases)


_expand_ai_case_map()


def get_ai_case_map() -> dict:
    """Return an isolated catalog so request handlers cannot mutate module data."""
    from .ai_legal_workbench import catalog
    from .flagship_case_expansion import case as map_case

    result = deepcopy(AI_CASE_MAP)
    for item in result["cases"]:
        item["source_count"] = 1 if item.get("source_url") else 0
    legal = catalog()
    by_id = {item["id"]: item for item in result["cases"]}
    reference = next(
        item for item in legal["cases"] if item["id"] == "cn-shanghai-ai-face-copyright"
    )
    if reference["id"] not in by_id:
        addition = map_case(
            reference["id"],
            "AI 换脸短视频案",
            reference["title"],
            "中国",
            "CN",
            reference["court"],
            "310000",
            "上海市",
            "上海",
            (121.4737, 31.2304),
            2024,
            "裁判已公开",
            "decided",
            "output-copyright",
            "AI换脸短视频",
            reference["holding"],
            reference["issues"][0],
            reference["sources"][0]["url"],
        )
        result["cases"].append(addition)
        by_id[addition["id"]] = addition
        result["relations"].append(
            {
                "source": "cn-bic-ai-image",
                "target": addition["id"],
                "type": "same_issue",
                "label": "生成与使用作品的权利边界",
            }
        )
    refreshed = []
    for reference in legal["cases"]:
        item = by_id.get(reference["id"])
        if not item:
            continue
        item.update(
            title=reference["title"],
            holding=reference["holding"],
            facts=reference["facts"],
            analysis=reference["applicability"],
            question="；".join(reference["issues"]),
            source_url=reference["sources"][0]["url"],
            source_count=len(reference["sources"]),
            case_number=reference["case_number"],
            legal_reference_id=reference["id"],
            sources=reference["sources"],
            evidence=reference["evidence"],
            updated_at=reference["reviewed_at"],
        )
        if reference["case_number"]:
            item["court"] = reference["court"]
        refreshed.append(
            {
                "id": "source-review-" + reference["id"],
                "case_id": reference["id"],
                "date": reference["reviewed_at"],
                "kind": "evidence",
                "title": reference["title"] + " · 来源与取证要点入库",
                "detail": reference["holding"],
                "verified": True,
                "source_url": reference["sources"][0]["url"],
            }
        )
    # Historic catalog notes are research entries, not verified procedural news.
    result["updates"] = refreshed + [
        {
            **update,
            "verified": False,
            "kind": "analysis",
            "source_url": by_id[update["case_id"]]["source_url"],
        }
        for update in result["updates"]
    ]
    result["summary"].update(
        case_count=len(result["cases"]),
        jurisdiction_count=len({(item["region"], item["admin_code"]) for item in result["cases"]}),
        source_count=sum(item["source_count"] for item in result["cases"]),
        last_reviewed_at=legal["reviewed_at"],
    )
    for region in result["regions"]:
        region["count"] = sum(item["region"] == region["code"] for item in result["cases"])
    for topic in result["topics"]:
        topic["count"] = sum(item["topic"] == topic["code"] for item in result["cases"])
    return result
