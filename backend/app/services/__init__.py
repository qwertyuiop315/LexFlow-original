"""业务服务层：不处理路由和请求解析，也不依赖 app.api 与 app.main。

按职责查找：

- 案件与流程：cases/ 案件本身，work_units/ 工作单元的建立、状态与复核，
  work_unit_runner 执行入口，workflow/ 由数据推算出的流程状态，versioning/ 各类版本号的推进，
  legacy_labor_templates 旧劳动争议模板。
- 分析主线：facts/ 事实，issues/ 争点，analyses/ 逐项法律分析，reports/ 法律意见书，
  output_review 人工复核 AI 产出，current_versions 当前有效的版本与过期检查。
- 材料与证据：document_intake 入库，documents 取回与删除，storage 存储后端，
  case_evidence 证据表与证明链。
- 脱敏：redaction 敏感项识别规则，redaction_records / redaction_items / redaction_review
  脱敏版本的生成、调整与确认，redaction_gateway 只向外部模型放行已确认的脱敏材料，
  outbound_guard 在检索外发前再查一遍漏网的号码。
- 法律依据：legal_research/ 法规检索，case_retrieval/ 与 case_comparison/ 类案，
  legal_reasoning/ 受控推理。
- 本机识别：local_ocr 文字，local_audio 音频，local_vision 与 aigc_* 图像，
  video_comparison 视频比对，forensic_runs 检测记录。
- LexFlow 手机端：pocket/ 移交、云端润色、法规库下发。
- 共用：lookup 按编号取对象，decision_traces 人工决策留痕，memory 知识沉淀，llm/ 模型调用，
  access_control 访问口令，startup_checks 启动检查，demo_data 演示数据。

服务函数直接抛出 HTTPException 表示业务上的拒绝，状态码和文案与对应接口一致。
"""
