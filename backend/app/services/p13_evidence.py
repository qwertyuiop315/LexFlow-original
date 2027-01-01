"""Conservative Chinese evidence checks for a single, cited short answer.

No scoring keys or model calls. Returning a quote authorizes human review only.
"""

import re
from dataclasses import dataclass

# Match whole values, preserving both magnitude and unit. Never search for a bare
# digit substring: 3万元 is not 13万元 and a date is not a payment deadline.
_DIGITS = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[零〇一二两三四五六七八九十百千万亿]{1,16}"
_VALUE = re.compile(
    rf"\d{{4}}年\d{{1,2}}月\d{{1,2}}日|\d{{4}}[-/]\d{{1,2}}[-/]\d{{1,2}}|"
    rf"(?:{_DIGITS})(?:[亿万千百]?元|%|％|个?月|年|工作日|日|天|小时|台|件|册|份|套|个|次|人|名|张|页|行|项|家|部|本|股|笔|块|批|箱|辆|吨)"
)
_SENTENCE = re.compile(r"[^。；;！？!?\r\n]+")
_STAGE = re.compile(r"再审|二审|终审|一审|初审")
_SUBJECT = re.compile(
    r"【(?:自然人|企业|机构)_\d+】|[甲乙丙丁A-Z](?:方|公司|企业|厂|银行|平台|单位)|"
    r"[\u4e00-\u9fff]某(?:某|[\u4e00-\u9fff](?=判处|另案|被判|[的在已于，。]))?|"
    r"[甲乙丙丁戊己庚辛壬癸]|开发方|出资方|被上诉人|上诉人|被告人?|原告|被申请人|申请人|被诉方|权利人|债务人|债权人|买方|卖方|承包方|发包方|委托方|受托方"
)
_NEGATED = re.compile(
    r"未|欠付|拒绝|没有|并非|并无|毫无|无证据|无从|无事实|不能|不予|不应|不曾|[无不]须|无需|否认|否定|尚欠|不成立|无法|不足以|不属|不含|不包括|不认可|不支持|不再|不实|不构成|不承担|不具备|不支付"
)
_MODAL = re.compile(
    r"如果|假设|拟|预计|尚待|若|设想|意向|是否|有待|可能|据称|假如|一旦|或将|待核实|争议中|无法确定|主张|诉称|辩称|声称|自称|诉状|请求判令|要求判令|抗辩|指控|建议|争取|计划"
)
_ORDER = r"判令|判赔|判决|判处|法院认定|改判|改为|裁定|判给|判付|判罚|法院支持|判定"
_PAID = r"实付|实缴|已缴|已付|付清|付讫|缴清|结清|支付完毕|(?:已经|实际|已|完成|确已)(?:于\d{4}年\d{1,2}月\d{1,2}日)?(?:向.{1,15}?)?(?:支付|赔付|赔偿|付款|缴纳|交纳|缴付|转账|汇款|偿还|清偿|履行)|(?:支付|缴纳|交纳|汇出|转账|偿还)了|(?:支付|转账|付款|缴款|缴纳)凭证|银行流水(?:显示|证实)"
_RECEIVED = r"银行流水.{0,15}汇入|到账|入账|收讫|实收|已收|收到|收取了|收款凭证"
_CLAIM = r"主张|诉称|请求(?:判令|支付|赔偿)|诉状|起诉要求|索赔|诉请|要求赔偿"
_DECISION = re.compile(
    r"驳回|撤销|撤消|维持|改判|发回|准许|准予|核准|宣告|不予注册|裁定终结|裁定中止|确认无效|认定构成|判决解除"
)

# Independent axes. For example, a fine is the object, and imposition or
# payment is the event. Presence of a fine cannot prove the payment event.
# A text slot captures the requested argument of the relation, not every noun
# that happens to occur in the encompassing sentence.
_SLOTS = {
    "同日事件": (r"事件.{0,6}当天", r"([^，,、]{2,20}当天)(?=.{0,8}(?:付清|支付|签订|交付|履行))"),
    "缺失要件": (r"缺乏|缺少|不具备", r"(?:不具备|缺少|缺乏)([^，,、]{2,12})"),
    "安装设备": (
        r"内置|安装在|安装于|安装到|嵌入",
        r"(?:内置于?|安装[于在到]|嵌入到?)([^，,、]{2,20})",
    ),
    "版本标称": (r"版本|自称.{0,5}版", r"(?:自称|标称|号称|标为|版本[为是号：]+)([^，,、]{2,24})"),
    "人员变更": (r"更换.{0,6}人员|人员变更", r"([^，,、]{2,12})(?:更换|调换).{0,6}人员"),
    "反诉给付": (r"反诉.{0,10}支付", r"反诉.{0,10}支付([^，,、]{2,12})"),
    "管辖法院": (r"管辖", r"(?:由|选择|指定)([^，,、]{2,32}法院)管辖"),
    "住所地": (r"住所地|注册地址", r"(?:住所地|注册地址)(?:位于|为|在|是)([^，,、]{2,24})"),
    "封存介质": (
        r"(?:保全|封存).{0,16}介质",
        r"(?:封存介质|存储介质|封存的介质)(?:为|是|：)([^，,、]{2,24})",
    ),
}
_EVENTS = (
    *((name, ask, predicate) for name, (ask, predicate) in _SLOTS.items()),
    ("开发完成", r"开发完成|完成开发", r"开发完成|完成开发"),
    ("登记时间", r"登记(?:日|时间)|何时登记", r"登记时间|登记日|登记于|完成登记"),
    ("合同签署", r"签订(?:日|时间)|签署(?:日|时间)|何时签订", r"签订|签署"),
    ("交付日期", r"交付日|交付时间", r"交付日|交付时间"),
    ("期限起算", r"起算|开始生效", r"起算|开始生效"),
    ("标示价格", r"标价|挂牌价|报价", r"标价|挂牌价|报价"),
    ("成交价格", r"成交价|成交金额", r"成交价|成交金额"),
    ("实际转款", r"实际转款|已转款", r"转款|已转账|汇款凭证"),
    (
        "凭证记载",
        r"(?:收条|收据|付款凭证|发票)(?:上|中|载明|记载|显示|注明|的)",
        r"收条|收据|付款凭证|发票",
    ),
    ("合同许可期限", r"许可期限|授权期限", r"有效期|授权期|许可期"),
    ("函数比对", r"相同.{0,6}函数|相似函数", r"相同.{0,6}函数|相似函数"),
    ("项目贡献者", r"贡献者", r"贡献者"),
    ("裁判日期", r"驳回.{0,8}日期|宣判日", r"驳回|宣判"),
    ("缓刑期限", r"缓刑", r"缓刑"),
    (
        "实际收款",
        r"(?:实际|已|实收|何时|是否).{0,7}(?:收取|到账|入账|收到|收款)|实收|到账|收讫",
        _RECEIVED,
    ),
    (
        "实际支付",
        r"实缴|实付|已缴|已付|付清|缴清|(?:实际|已|何时|是否).{0,10}(?:缴纳|交纳|支付|赔付|赔偿|履行|(?<!交)付[了款]|转账|缴付|还款|偿还)|(?:支付|付款|缴款|缴纳)(?:日|时间|了)",
        _PAID,
    ),
    ("实际销售", r"售出|卖出|销量|销售数量|实际销售", r"售出|卖出|销量|实际销售|销售数量|销售了"),
    (
        "实际交付",
        r"(?:已|实际|是否|何时).{0,5}(?:交付|交货|移交|提交|发货)|交付了",
        r"已(?:经)?(?:交付|交货|移交|提交|发货)|实际交付|交付了|交接单|签收|收货单",
    ),
    (
        "验收结果",
        r"验收(?:通过|合格|结果|完成)|是否.{0,4}验收",
        r"通过验收|验收(?:通过|合格|完成)|验收单.{0,10}确认",
    ),
    (
        "权利归属",
        r"(?:著作权|版权|所有权|权利).{0,5}(?:归|由谁|属于|享有|权利人)|谁.{0,5}(?:享有|拥有|持有)",
        r"归属?于?|属于|享有|拥有|持有|权利人为",
    ),
    ("签收记录", r"签收|签收单|收货记录", r"签收|收货记录"),
    (
        "约定内容",
        r"约定|合同(?:要求|规定|价款|总价|金额|载明)|合同中|协议中",
        r"约定|合同|协议|条款|订单",
    ),
    ("诉讼请求", r"诉请|索赔|诉状|主张|起诉要求|起诉时要求|请求(?:判令|赔偿|支付|金额)", _CLAIM),
    (
        "裁判给付",
        r"判赔|判付|判令|改判|判罚|判处|判决.{0,8}(?:支付|赔偿|金额|支持)|法院.{0,8}(?:支持|确定|认定|判给|判决)",
        _ORDER + r"|被判|处罚金|法院判|判给",
    ),
    (
        "履行期限",
        r"期限|多少(?:个工作日|日|天|工作日)内|几(?:日|天)内|限期",
        r"日内|天内|期限|限期|届满|截止|截至",
    ),
    (
        "裁判结果",
        r"裁定|处理|判决|判定|再审|判了|裁判|判处|认定|判决结果|准许|驳回|维持|撤销|宣告|改判",
        _DECISION.pattern,
    ),
)
_OBJECTS = (
    ("维护费", r"维护费|维护款"),
    ("付款期限", r"付款期限|支付期限|付款期|支付期"),
    ("交付期限", r"交付期限|交货期限|交付期|交货期"),
    ("净利润", r"净利(?:润)?|税后利润"),
    ("毛利润", r"毛利(?:润)?"),
    ("销售额", r"销售(?:额|金额|收入|总额)|营业(?:收入|额)|营收"),
    ("刑期", r"刑期|有期徒刑|拘役|管制期限"),
    ("缓刑", r"缓刑"),
    ("禁入期", r"禁入"),
    ("罚金", r"罚金"),
    ("罚款", r"罚款"),
    ("通知费", r"通知费"),
    ("律师费", r"律师费|代理费|律师服务费"),
    ("诉讼费", r"诉讼费|案件受理费"),
    ("违约金", r"违约金"),
    ("保证金", r"保证金"),
    ("定金", r"定金"),
    ("预付款", r"预付款|预付金"),
    ("利息", r"利息"),
    ("本金", r"本金"),
    ("尾款", r"尾款"),
    ("薪酬", r"薪酬|报酬|工资"),
    ("合理开支", r"合理(?:开支|费用|支出)"),
    ("经济损失", r"经济损失"),
    ("赔偿", r"赔偿|判赔|赔付|赔款|获赔|赔偿金|支付损失"),
    ("许可费", r"许可(?:使用)?费|授权费"),
    ("开发费", r"开发(?:服务)?费|开发款"),
    ("源代码", r"源代码|源码|源程序"),
    ("目标代码", r"目标代码|可执行文件"),
    ("合同价款", r"合同(?:价款|金额|总价)|合同款"),
    ("货款", r"货款"),
    ("所有权", r"所有权"),
    ("著作权", r"著作权|版权"),
    ("许可范围", r"授权范围|许可范围|授权地域|许可地域"),
)


@dataclass(frozen=True)
class _Query:
    event: str
    predicate: str
    objects: tuple[str, ...]
    stage: str
    subjects: tuple[str, ...]
    total: bool
    numeric: bool
    unit: str
    anchors: tuple[str, ...]
    bound: str

    @property
    def relation(self):
        return " · ".join(filter(None, (self.stage, self.event, *self.objects))) or "未识别关系"


def _stage(text):
    match = _STAGE.search(text)
    return {"终审": "二审", "初审": "一审"}.get(match[0], match[0]) if match else ""


def _query(text):
    focus = re.split("[？?。]|不含|不计", text, maxsplit=1)[0]
    numeric = bool(
        re.search(
            r"多少|几[个日月年天万元份台件]|哪天|数量|金额|数额|日期|何时|多久|多长|哪一年|哪一日|哪一天",
            focus,
        )
    )
    event, predicate = next(
        ((name, proof) for name, ask, proof in _EVENTS if re.search(ask, focus)), ("", "")
    )
    if event == "裁判结果" and numeric:
        event, predicate = "裁判给付", _ORDER
    total = bool(re.search(r"合计|共多少|总计|总额|总共", focus))
    target = re.split("案中|纠纷中|案(?=一审|二审|再审|被告|原告)", focus)[-1]
    objects = tuple(name for name, pattern in _OBJECTS if re.search(pattern, target))
    if len(objects) > 1 and "赔偿" in objects:
        objects = tuple(x for x in objects if x != "赔偿")
    if event == "裁判结果" or event in _SLOTS:
        objects = ()
    if event == "合同许可期限":
        objects = ()
    stage = _stage(focus)
    if re.search(r"再审(?:后|之后)|重作", focus):
        stage = ""
    unit = ""
    if re.search("日期|哪天|哪一[天日]|何时|什么时间|几月几日", focus):
        unit = "日期"
    elif match := re.search(
        r"(?:多少|几)(?:个)?(工作日|天|日|台|件|份|册|套|小时|页|年|月|万元|亿元|元|行|次|个|项|张)",
        target,
    ):
        unit = _unit(match[1])
    elif re.search("刑期|期限|多久|多长时间|缓刑期", target):
        unit = "期限"
    elif re.search(
        "金额|价款|数额|罚金|赔偿金|赔款|判赔|净利润|销售额|违约金|本金|利息|款项|总价", target
    ):
        unit = "金额"
    if not unit and numeric and event in {"实际支付", "实际收款"}:
        unit = "金额"
    anchors = tuple(
        re.findall(
            r"初版|终版|首笔|[一二三四五六七八九十]期|第[一二三四五六七八九十0-9]份|开发完成|临时许可|补充协议|备忘录|显名|前端|后端|客户端|服务端|研究|个人账户|银行流水|调解书|付款凭证|收条|标准库|自研|相似|相同|承诺书|(?:19|20)\d{2}年(?:\d{1,2}月)?|第[一二三四五六七八九十0-9]+(?:期|笔|批)|首期|末期|[A-Z]版|独占|排他|法定代表人|最终用户|交付日|验收日|签订日|签署日|收款日|付款日|送达后|生效后",
            target,
        )
    )
    return _Query(
        event,
        predicate,
        objects,
        stage,
        tuple(_SUBJECT.findall(focus)),
        total,
        numeric,
        unit,
        anchors,
        next(
            (term for term in ("不超过", "超过", "高于", "低于", "至少", "至多") if term in target),
            "",
        ),
    )


def _unit(value):
    if re.fullmatch(r"\d{4}(?:年\d{1,2}月\d{1,2}日|[-/]\d{1,2}[-/]\d{1,2})", value):
        return "日期"
    if value.endswith("元"):
        return "金额"
    if value.endswith(("年", "月", "日", "天", "小时")):
        return "期限"
    return value[-1]


def _key(text):
    return (
        re.sub(r"[\s，,。；;：:、的了该并]", "", text)
        .replace("终审", "二审")
        .replace("撤消", "撤销")
        .replace("人民法院", "法院")
        .replace("法院", "")
        .replace("二审判决驳回", "二审驳回")
        .replace("裁定准许", "准许")
    )


def _subjects_match(names, context):
    return all(
        name in context and not (name == "上诉人" and name not in context.replace("被上诉人", ""))
        for name in names
    )


def _matches(query, sentence, local):
    if query.stage and query.stage != (_stage(local) or _stage(sentence)):
        return False
    if not _subjects_match(query.subjects, sentence) or any(
        x not in sentence for x in query.anchors
    ):
        return False
    if _NEGATED.search(local) and query.event != "缺失要件":
        return False
    if query.event not in {"诉讼请求", "版本标称"} and _MODAL.search(sentence):
        return False
    if query.event in {"实际支付", "实际交付", "实际收款"}:
        # A payee or delivery recipient is not the payer or shipper.
        if query.subjects and re.search(r"(?:向|给|至|汇入)" + re.escape(query.subjects[0]), local):
            return False
        if query.subjects and not _subjects_match(query.subjects, local):
            return False
    if (
        query.event == "裁判给付"
        and "判决生效" in local
        and not re.search(r"判令|判处|改判|判赔", local)
    ):
        return False
    if query.event in {"合同许可期限", "诉讼请求"}:
        return (
            bool(re.search(query.predicate, sentence))
            and all(
                re.search(pattern, local) for name, pattern in _OBJECTS if name in query.objects
            )
            and (not query.total or bool(re.search("共|合计|总计", local)))
        )
    if query.event and not re.search(query.predicate, local):
        return False
    if (
        "经济损失" in query.objects
        and "合理开支" not in query.objects
        and re.search("合理(?:费用|开支|支出)", local)
    ):
        return False
    if query.total and not re.search(r"共|合计|总计|总额|总共|总价|总计|总数|一共", local):
        return False
    return all(re.search(pattern, local) for name, pattern in _OBJECTS if name in query.objects)


def incomplete_quantity(before, after):
    """Exclude a detached sign, approximation, or either end of a range."""
    return bool(
        re.search(r"(?:负|[-－−﹣]|约为|约计|大约|接近|将近|估计为|预计为)\s*$", before)
        or re.search(r"\d[千万亿]?元?\s*(?:至|到|[-－−—~～])\s*$", before)
        or re.match(r"\s*(?:至|到|[-－−—~～])\s*\d", after)
    )


def _numeric_facts(query, sentence):
    # Limit scope to a single clause and its predicate. Do not merge distinct
    # sums in the same clause, even when only one of the amounts was cited.
    if not re.search(r"[0-9零〇一二两三四五六七八九十百千万亿]", sentence):
        return
    for clause in re.finditer(r"(?:[^，,]|(?<=\d),(?=\d))+", sentence):
        local = clause[0]
        if not _matches(query, sentence, local):
            continue
        if query.subjects:
            # If the clause omits its subject, inherit only the preceding actor,
            # never a party mentioned later or elsewhere in this sentence.
            actors = _SUBJECT.findall(local) or _SUBJECT.findall(sentence[: clause.start()])[-1:]
            if not _subjects_match(query.subjects, " ".join(actors)):
                continue
            if len(set(actors)) > 1 and any(x in "甲乙丙丁戊己庚辛壬癸" for x in query.subjects):
                continue
        if not all(x in local for x in query.anchors if re.search("期$|年|第|首笔|交付日", x)):
            continue
        if query.event in {"实际支付", "实际收款"} and _NEGATED.search(sentence[: clause.start()]):
            continue
        numbers = list(_VALUE.finditer(local))
        for token in numbers:
            value = token[0]
            if query.unit and _unit(value) != query.unit:
                continue
            if any(x != token and _unit(x[0]) == _unit(value) for x in numbers):
                continue
            if _unit(value) != "日期" and incomplete_quantity(
                local[: token.start()], local[token.end() :]
            ):
                continue
            bound = re.search(
                r"(?:不超过|超过|不足|低于|高于|约|至少|至多|最多|不满|不低于|[-~]|(?<!顺延)至)\s*$",
                local[: token.start()],
            )
            if (bound[0].strip() if bound else "") != query.bound or re.match(
                r"以上|以下|左右|至(?=[\d一二三四五六七八九十])|余", local[token.end() :]
            ):
                continue
            if query.event in {
                "实际支付",
                "实际收款",
                "实际销售",
                "实际交付",
                "实际转款",
            } and re.search(
                r"应当|应于|应在|将于|应付|应到账|应收|应交付|应由|须|应缴|有义务|不得|待支付|需支付",
                local,
            ):
                continue
            if query.event == "实际销售" and re.search(
                "许诺销售|拟售|计划|待售|库存|在售|准备售出", local
            ):
                continue
            if query.event == "实际转款" and re.search(r"约定|应|需|拟|待|要求|通知", local):
                continue
            if query.event == "裁判给付" and re.search(
                r"诉请|要求赔偿|请求赔偿|索赔|已付|实付|实缴|已缴|实际支付", local
            ):
                continue
            if query.event == "实际支付" and re.search(
                r"合同约定|判令|判决.{0,6}支付|要求支付|应.{0,4}支付", local
            ):
                continue
            yield value


def _supported_body(body, sentence, value):
    if _stage(body) and _stage(body) != _stage(sentence):
        return False
    normalized = _key(body)
    if normalized and normalized in _key(sentence):
        return True
    if value:
        # A compressed award summary must keep every stated qualifier.
        if body.startswith(value):
            return False
        phrase = body.replace(value, "", 1)
        for label, proof in [
            ("实际判赔|判赔", _ORDER),
            ("合计|共", r"共|合计|总计"),
            ("应在|内支付", r"判令.{0,30}日内.{0,5}赔偿"),
        ]:
            if re.search(proof, sentence):
                phrase = re.sub(label, "", phrase)
        phrase = re.sub(r"^[一二]审|^再审", "", phrase)
        return not phrase or _key(phrase) in _key(sentence)
    return False


def verify(question: str, evidence: dict[str, str], answer: str) -> dict:
    """Validate one answer against all provided evidence, never against an answer key."""
    query = _query(question) if isinstance(question, str) and 0 < len(question) <= 4096 else None

    def reject(reason, status="withheld"):
        return {
            "status": status,
            "answer": "材料不足",
            "reason": reason,
            "relation": query.relation if query else "未识别关系",
            "spans": [],
        }

    if (
        not query
        or not question.strip()
        or not isinstance(answer, str)
        or not 0 < len(answer) <= 1024
    ):
        return reject("问题或回答缺失或过长。")
    if answer.strip().rstrip("。.") == "材料不足":
        return reject("生成方未提供有依据的答案。", "abstained")
    if (
        not isinstance(evidence, dict)
        or not 1 <= len(evidence) <= 128
        or any(
            not isinstance(k, str)
            or not re.fullmatch(r"E[1-9]\d{0,3}", k)
            or not isinstance(v, str)
            or not v.strip()
            for k, v in evidence.items()
        )
        or sum(map(len, evidence.values())) > 2_000_000
    ):
        return reject("材料编号、内容或长度不符合要求。")
    match = re.fullmatch(r"([^\[\]\r\n]+?)\s*\[(E[1-9]\d{0,3})\][。.]?", answer.strip())
    if not match or match[2] not in evidence:
        return reject("需要一个有效的句末材料编号，多材料推断请人工核对。")
    body, key = match[1].strip().rstrip("。"), match[2]
    if (
        len(body) < 2
        or re.search(r"材料不足|[。！？；《]|第[零一二三四五六七八九十百千万\d]+条", body)
        or (_NEGATED.search(body) and query.event != "缺失要件")
    ):
        return reject("回答含不受支持的否定、法条或复合结论。")
    if re.search(
        r"未确认|未认定|未获确认|未履行|未交付|未支付|未到账|未收款|未缴纳|未判处", question
    ):
        return reject("问题要求确认未发生或未获认定的事实，需人工判断。")
    if not query.event and not query.objects:
        return reject("无法识别问题中的事实关系。")
    numbers = _VALUE.findall(body)
    if (
        len(numbers) > 1
        or (query.numeric and not numbers)
        or (not numbers and re.search(r"\d", body))
    ):
        return reject("需提供单个完整数值及单位或日期。")
    expected = numbers[0] if numbers else ""
    if query.bound and query.bound not in body:
        return reject("须保留原有金额或数量的上下界。")
    candidates = set()
    contrary = False
    outcomes = set()
    if expected and query.unit and _unit(expected) != query.unit:
        return reject("回答的时间、金额或计量单位与问题不符。")
    if not expected and query.event == "裁判结果" and not _DECISION.search(body):
        return reject("未给出能够复核的裁判动作。")
    if (
        not expected
        and query.event not in {"裁判结果", "权利归属"}
        and query.event not in _SLOTS
        and (not query.predicate or not re.search(query.predicate, body))
    ):
        return reject("文本答案须保留完整的事实动作。")
    span = None
    for label, text in evidence.items():
        for item in _SENTENCE.finditer(text):
            sentence = item[0]
            if len(sentence) > 1024:
                if expected in sentence and (
                    not query.event or re.search(query.predicate, sentence)
                ):
                    return reject("相关材料缺少明确断句，需分段后核对。")
                continue
            if (
                query.event in {"实际支付", "实际收款", "实际交付", "实际销售"}
                and _subjects_match(query.subjects, sentence)
                and re.search(
                    r"(?:尚未|并未|从未|未曾|未|没有|否认|并无).{0,6}(?:支付|付清|缴纳|交纳|收到|到账|交付|售出|销售|实付|实缴)",
                    sentence,
                )
                and all(
                    re.search(pattern, sentence)
                    for name, pattern in _OBJECTS
                    if name in query.objects
                )
            ):
                contrary = True
            if expected:
                values = set(_numeric_facts(query, sentence))
                candidates.update(v for v in values if _unit(v) == _unit(expected))
                if expected not in values:
                    continue
            elif not _matches(query, sentence, sentence):
                continue
            if query.event in _SLOTS:
                slots = re.findall(query.predicate, sentence)
                outcomes.update(slots)
                if (
                    query.event == "缺失要件"
                    and re.sub(r"^(?:不具备|缺少|缺乏)", "", body) in slots
                    and label == key
                ):
                    span = {"key": key, "start": item.start(), "end": item.end(), "text": sentence}
                    continue
                if not any(body in (slot, sentence) for slot in slots):
                    continue
            if query.event == "权利归属":
                # A licensee may be mentioned next to the owner, including in the same sentence.
                owners = re.findall(
                    r"(?:归(?:属于?)?|属于|权利人为|由)([^，,、]{2,16}?)(?=享有|拥有|持有|所有|除外|[，,]|$)",
                    sentence,
                )
                if not owners:
                    continue
                outcomes.add(tuple(owners))
                if not any(owner in body for owner in owners):
                    continue
            if not expected and query.event == "裁判结果" and query.stage:
                outcomes.add(tuple(_DECISION.findall(sentence)))
            if label == key and _supported_body(body, sentence, expected):
                span = {"key": key, "start": item.start(), "end": item.end(), "text": sentence}
    if contrary or len(outcomes) > 1:
        return reject("相关材料有否定陈述或不同结论，请人工排查冲突。")
    if len(candidates) > 1:
        return reject("同一事实存在多个数值，需核对主体、时间及材料版本。")
    if not span:
        if query.event in {"实际支付", "实际收款"}:
            return reject("缺少同一主体、款项和数值的实际收付依据，约定或裁判金额不能证明已履行。")
        if query.event == "裁判结果":
            return reject("未能在同一原句确认审级、裁判动作和对应对象。")
        return reject("引用原句未能同时支持问题的主体、动作、审级及回答内容。")
    return {
        "status": "review_required",
        "answer": answer.strip(),
        "reason": "找到与问题关系匹配的原句，请人工核对上下文。",
        "relation": query.relation,
        "spans": [span],
    }
