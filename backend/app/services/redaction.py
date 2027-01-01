"""Deterministic, reviewable pure-text redaction helpers.

The service returns structured candidates rather than rewritten text.  The
caller persists the candidate metadata in the existing redaction record and
the replacement step only substitutes selected, non-overlapping spans.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
ID_CHECK_CODES = "10X98765432"
USCC_CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
USCC_WEIGHTS = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)


# Only exempt an entire monetary clause. Explicit number labels, bare codes,
# mixed identifiers and ambiguous suffixes still use the original detector.
_CONTRACT_MONEY_CLAUSE = re.compile(
    r"合同[ \t]*(?:约定的?)?(?:违约金|金额|总金额|价款|总价款?|价金|定金|保证金|赔偿金)"
    r"(?:为|是|共计|合计)?[：: \t]*(?:人民币)?[ \t]*"
    r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,6})?[ \t]*[万亿]?元整?"
    r"(?=[ \t]*(?:[，,。；;！？!?\r\n]|$))"
)


@dataclass(frozen=True)
class EntityPolicy:
    risk_level: str
    default_action: str = "consistent_alias"
    detection_method: str = "REGEX"
    requires_confirmation: bool = True
    alias_prefix: str = "敏感信息"


ENTITY_POLICIES: dict[str, EntityPolicy] = {
    "身份证": EntityPolicy("CRITICAL", alias_prefix="身份证号"),
    "护照号码": EntityPolicy("CRITICAL", alias_prefix="护照号码"),
    "银行卡": EntityPolicy("CRITICAL", alias_prefix="银行卡"),
    "银行账户": EntityPolicy("CRITICAL", alias_prefix="银行账户"),
    "手机号": EntityPolicy("HIGH", alias_prefix="手机号"),
    "邮箱": EntityPolicy("HIGH", alias_prefix="邮箱"),
    "微信号": EntityPolicy("HIGH", alias_prefix="微信号"),
    "详细地址": EntityPolicy("HIGH", alias_prefix="地址"),
    "统一社会信用代码": EntityPolicy("HIGH", alias_prefix="统一社会信用代码"),
    "自然人姓名": EntityPolicy("MEDIUM", detection_method="USER", alias_prefix="自然人"),
    "企业名称": EntityPolicy("MEDIUM", detection_method="USER", alias_prefix="企业"),
    "案号": EntityPolicy("MEDIUM", alias_prefix="案号"),
    "合同编号": EntityPolicy("MEDIUM", alias_prefix="合同编号"),
    "项目名称": EntityPolicy("MEDIUM", detection_method="USER", alias_prefix="项目名称"),
    # Existing data and UI may still contain these labels.  Keep them readable
    # and safe while new detections use the more explicit names above.
    "固定电话": EntityPolicy("HIGH", alias_prefix="固定电话"),
    "IP地址": EntityPolicy("HIGH", alias_prefix="IP地址"),
    "地址": EntityPolicy("HIGH", alias_prefix="地址"),
    "自定义敏感信息": EntityPolicy("MEDIUM", alias_prefix="敏感信息"),
}

RISK_ORDER = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
DETECTOR_ORDER = {"USER": 3, "REGEX": 2, "LLM": 1}

ORGANIZATION_SUFFIXES = (
    "有限责任公司",
    "股份有限公司",
    "集团有限公司",
    "集团公司",
    "律师事务所",
    "会计师事务所",
    "合伙企业",
    "有限公司",
    "研究院",
    "委员会",
    "事务所",
    "集团",
    "公司",
    "企业",
    "商行",
    "工厂",
)
ORGANIZATION_SUFFIX_PATTERN = "|".join(
    re.escape(item) for item in sorted(ORGANIZATION_SUFFIXES, key=len, reverse=True)
)
LEGAL_ROLE_PATTERN = (
    r"原告|被告|申请人|被申请人|上诉人|被上诉人|再审申请人|"
    r"法定代表人|负责人|委托代理人|诉讼代理人|代理人|联系人|证人|劳动者|员工|"
    r"发包人|承包人|出租人|承租人|甲方|乙方|丙方"
)
ROLE_PERSON_PATTERN = re.compile(
    rf"(?:{LEGAL_ROLE_PATTERN})(?:姓名)?\s*(?:为|是|系|：|:|、|，|,)?\s*"
    r"(?P<value>[\u4e00-\u9fff]{2,4}?)"
    r"(?=与|向|在|于|提交|主张|起诉|诉称|联系|出庭|发表|陈述|作证|，|。|；|、|\s|$)"
)
ROLE_ORGANIZATION_PATTERN = re.compile(
    rf"(?:{LEGAL_ROLE_PATTERN})(?:名称)?\s*(?:为|是|系|：|:|、|，|,)?\s*"
    rf"(?P<value>(?:(?!与|向|由|和|及|同)[\u4e00-\u9fffA-Za-z0-9（）()·&]){{2,60}}?"
    rf"(?:{ORGANIZATION_SUFFIX_PATTERN}))"
)
LABELED_PERSON_PATTERN = re.compile(
    r"(?:姓名|自然人|收件人|经办人)\s*(?:为|是|系|：|:)?\s*(?P<value>[\u4e00-\u9fff]{2,4})"
)
ORGANIZATION_PATTERN = re.compile(
    rf"(?:^|[，。；：、\s（(]|与|向|由|和|及|同|系|为|是|称)"
    rf"(?P<value>(?:(?!与|向|由|和|及|同)[\u4e00-\u9fffA-Za-z0-9（）()·&]){{2,60}}?"
    rf"(?:{ORGANIZATION_SUFFIX_PATTERN}))"
)
ORGANIZATION_LEADING_LABELS = tuple(
    sorted(
        {
            "再审申请人",
            "被申请人",
            "被上诉人",
            "委托代理人",
            "诉讼代理人",
            "法定代表人",
            "申请人",
            "上诉人",
            "原告",
            "被告",
            "用人单位",
            "雇主",
            "但是",
            "但",
            "该",
            "本",
            "甲方",
            "乙方",
            "丙方",
        },
        key=len,
        reverse=True,
    )
)


@dataclass(frozen=True)
class RedactionCandidate:
    entity_type: str
    start_offset: int
    end_offset: int
    replacement: str
    action: str
    confidence: float
    rule_code: str
    original_fingerprint: str
    canonical_entity_id: str | None = None
    risk_level: str = "MEDIUM"
    detection_method: str = "REGEX"
    requires_confirmation: bool = True


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def entity_policy(entity_type: str) -> EntityPolicy:
    return ENTITY_POLICIES.get(entity_type, ENTITY_POLICIES["自定义敏感信息"])


def _semantic_alias(entity_type: str, index: int) -> str:
    return f"【{entity_policy(entity_type).alias_prefix}_{index:03d}】"


class RedactionService:
    """Checksum-aware recognizer with stable, case-scoped semantic aliases."""

    priority = {
        entity_type: RISK_ORDER[policy.risk_level] * 100 + index
        for index, (entity_type, policy) in enumerate(ENTITY_POLICIES.items())
    }

    @staticmethod
    def validate_id_card(value: str) -> bool:
        if not re.fullmatch(r"\d{17}[\dXx]", value):
            return False
        try:
            datetime.strptime(value[6:14], "%Y%m%d")
        except ValueError:
            return False
        total = sum(
            int(number) * weight for number, weight in zip(value[:17], ID_WEIGHTS, strict=False)
        )
        return ID_CHECK_CODES[total % 11] == value[-1].upper()

    @staticmethod
    def validate_bank_card(value: str) -> bool:
        digits = re.sub(r"[ -]", "", value)
        if not digits.isdigit() or not 13 <= len(digits) <= 19:
            return False
        total = 0
        for position, char in enumerate(reversed(digits)):
            number = int(char)
            if position % 2:
                number *= 2
                if number > 9:
                    number -= 9
            total += number
        return total % 10 == 0

    @staticmethod
    def validate_uscc(value: str) -> bool:
        value = value.upper()
        if len(value) != 18 or any(char not in USCC_CHARS for char in value):
            return False
        total = sum(
            USCC_CHARS.index(char) * weight
            for char, weight in zip(value[:17], USCC_WEIGHTS, strict=False)
        )
        expected = USCC_CHARS[(31 - total % 31) % 31]
        return value[-1] == expected

    @staticmethod
    def validate_ip(value: str) -> bool:
        parts = value.split(".")
        return len(parts) == 4 and all(part.isdigit() and 0 <= int(part) <= 255 for part in parts)

    def create_alias(self, entity_type: str, used_aliases: Iterable[str]) -> str:
        used = set(used_aliases)
        for index in range(1, 10000):
            candidate = _semantic_alias(entity_type, index)
            if candidate not in used:
                return candidate
        raise ValueError("案件内脱敏占位符数量超过上限")

    def _candidate(
        self,
        value: str,
        start: int,
        end: int,
        entity_type: str,
        replacement: str,
        action: str,
        confidence: float,
        rule_code: str,
        *,
        detection_method: str | None = None,
        canonical_entity_id: str | None = None,
    ) -> RedactionCandidate:
        policy = entity_policy(entity_type)
        canonical = canonical_entity_id or fingerprint(value)
        return RedactionCandidate(
            entity_type=entity_type,
            start_offset=start,
            end_offset=end,
            replacement=replacement,
            action=action,
            confidence=confidence,
            rule_code=rule_code,
            original_fingerprint=fingerprint(value),
            canonical_entity_id=canonical,
            risk_level=policy.risk_level,
            detection_method=detection_method or policy.detection_method,
            requires_confirmation=policy.requires_confirmation,
        )

    def _replacement(
        self,
        entity_type: str,
        value: str,
        aliases: Mapping[str, str],
        used_aliases: set[str],
    ) -> str:
        canonical = fingerprint(value)
        existing = aliases.get(canonical)
        if existing:
            if existing == value:
                raise ValueError("替换占位符不得与原文相同")
            used_aliases.add(existing)
            return existing
        replacement = self.create_alias(entity_type, used_aliases)
        used_aliases.add(replacement)
        alias_map = aliases if isinstance(aliases, dict) else None
        if alias_map is not None:
            alias_map[canonical] = replacement
        return replacement

    def detect(
        self,
        source_text: str,
        *,
        subject_names: Sequence[str] = (),
        aliases: Mapping[str, str] | None = None,
    ) -> list[RedactionCandidate]:
        alias_map = dict(aliases or {})
        used_aliases = set(alias_map.values())
        candidates: list[RedactionCandidate] = []

        def add(
            value: str,
            start: int,
            end: int,
            entity_type: str,
            confidence: float,
            rule: str,
            method: str | None = None,
        ) -> None:
            replacement = self._replacement(entity_type, value, alias_map, used_aliases)
            candidates.append(
                self._candidate(
                    value,
                    start,
                    end,
                    entity_type,
                    replacement,
                    entity_policy(entity_type).default_action,
                    confidence,
                    rule,
                    detection_method=method,
                )
            )

        for match in re.finditer(r"(?<![0-9Xx])\d{17}[\dXx](?![0-9])", source_text):
            if self.validate_id_card(match.group(0)):
                add(match.group(0), match.start(), match.end(), "身份证", 0.99, "cn_id_card")
        for match in re.finditer(
            r"(?<![0-9A-Z])[0-9A-HJ-NPQRTUWXY]{18}(?![0-9A-Z])", source_text, flags=re.IGNORECASE
        ):
            if self.validate_uscc(match.group(0)):
                add(match.group(0), match.start(), match.end(), "统一社会信用代码", 0.99, "cn_uscc")
        for match in re.finditer(
            r"(?<![A-Z0-9])[EGDSP]\d{8}(?![A-Z0-9])", source_text, flags=re.IGNORECASE
        ):
            add(match.group(0), match.start(), match.end(), "护照号码", 0.95, "passport_basic")
        for match in re.finditer(r"(?<!\d)1[3-9]\d{9}(?!\d)", source_text):
            add(match.group(0), match.start(), match.end(), "手机号", 0.98, "cn_mobile")
        for match in re.finditer(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", source_text):
            add(match.group(0), match.start(), match.end(), "邮箱", 0.96, "email")
        for match in re.finditer(r"(?<![\dXx])(?:\d[ -]?){12,18}\d(?![\dXx])", source_text):
            if self.validate_bank_card(match.group(0)):
                add(match.group(0), match.start(), match.end(), "银行卡", 0.98, "bank_luhn")
        for match in re.finditer(
            r"(?:(?:银行)?(?:账户|账号|帐户)[：:\s]*)(\d{12,30})", source_text, flags=re.IGNORECASE
        ):
            value = match.group(1)
            add(value, match.start(1), match.end(1), "银行账户", 0.92, "bank_account_context")
        for match in re.finditer(
            r"(?<!\d)(?:0\d{2,3}[- ]?)?\d{7,8}(?:[-转xX]\d{1,6})?(?!\d)", source_text
        ):
            value = match.group(0)
            if not re.fullmatch(r"\d{11}", value):
                add(value, match.start(), match.end(), "固定电话", 0.88, "landline")
        for match in re.finditer(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", source_text):
            if self.validate_ip(match.group(0)):
                add(match.group(0), match.start(), match.end(), "IP地址", 0.95, "ipv4")
        for match in re.finditer(
            r"(?:微信(?:号|ID)?)[：:\s]*([A-Za-z][-_A-Za-z0-9]{5,19})",
            source_text,
            flags=re.IGNORECASE,
        ):
            value = match.group(1)
            add(value, match.start(1), match.end(1), "微信号", 0.90, "wechat_context")
        for match in re.finditer(
            r"(?:（|\()\d{4}(?:）|\))[\u4e00-\u9fffA-Za-z0-9]{2,24}\d{1,8}号", source_text
        ):
            add(match.group(0), match.start(), match.end(), "案号", 0.94, "cn_case_number")
        for match in re.finditer(
            r"(?:合同(?:编号|号)?)(?:为|是)?[：:\s]*([A-Za-z0-9\u4e00-\u9fff_-]{3,50})", source_text
        ):
            if _CONTRACT_MONEY_CLAUSE.match(source_text, match.start()):
                continue
            value = match.group(1).rstrip("，。；、")
            if re.search(r"\d|[-_/]", value):
                add(
                    value,
                    match.start(1),
                    match.start(1) + len(value),
                    "合同编号",
                    0.88,
                    "contract_number_context",
                )
        for match in re.finditer(
            r"(?:项目(?:名称|名)?)(?:为|是)?[：:\s]*([A-Za-z0-9\u4e00-\u9fff_-]{2,50}(?:项目|工程)?)",
            source_text,
        ):
            value = match.group(1).rstrip("，。；、")
            add(
                value,
                match.start(1),
                match.start(1) + len(value),
                "项目名称",
                0.82,
                "project_name_context",
            )
        address_pattern = r"(?:[\u4e00-\u9fff]{2,12}(?:省|自治区|市))?[\u4e00-\u9fff]{2,12}(?:市|区|县)[\u4e00-\u9fff0-9一二三四五六七八九十-]{0,32}(?:路|街|道|巷|号|栋|室)"
        for match in re.finditer(address_pattern, source_text):
            add(match.group(0), match.start(), match.end(), "详细地址", 0.70, "address_pattern")

        # High-precision local NER for legal documents.  Names are only
        # accepted when a legal role/field provides context; organizations
        # additionally require a common legal-entity suffix.  This keeps the
        # fast path useful without sending plaintext to an external model.
        contextual_entities: dict[tuple[str, str], tuple[float, str]] = {}
        for match in ROLE_PERSON_PATTERN.finditer(source_text):
            contextual_entities[("自然人姓名", match.group("value").strip())] = (
                0.94,
                "legal_role_context",
            )
        for match in ROLE_ORGANIZATION_PATTERN.finditer(source_text):
            contextual_entities[("企业名称", match.group("value").strip())] = (
                0.95,
                "legal_role_context",
            )
        for match in LABELED_PERSON_PATTERN.finditer(source_text):
            contextual_entities[("自然人姓名", match.group("value").strip())] = (
                0.92,
                "person_label_context",
            )
        for match in ORGANIZATION_PATTERN.finditer(source_text):
            value = match.group("value").strip()
            for label in ORGANIZATION_LEADING_LABELS:
                if value.startswith(label) and len(value) > len(label):
                    value = value[len(label) :]
                    break
            contextual_entities[("企业名称", value)] = (
                0.91,
                "organization_suffix_context",
            )

        # Every occurrence receives the same case-scoped alias.  Expanding an
        # entity after contextual discovery avoids leaving later mentions in
        # plaintext while preventing context-free guesses of ordinary words.
        for (entity_type, value), (confidence, rule_code) in sorted(
            contextual_entities.items(), key=lambda item: len(item[0][1]), reverse=True
        ):
            for match in re.finditer(re.escape(value), source_text):
                add(
                    match.group(0),
                    match.start(),
                    match.end(),
                    entity_type,
                    confidence,
                    rule_code,
                )
        for name in sorted(
            {
                name.strip()
                for name in subject_names
                if name and name.strip() and name.strip() not in {"待识别", "未知"}
            },
            key=len,
            reverse=True,
        ):
            entity_type = (
                "企业名称"
                if re.search(r"公司|企业|集团|商行|工厂|事务所|中心|研究院|委员会", name)
                else "自然人姓名"
            )
            for match in re.finditer(re.escape(name), source_text):
                add(
                    match.group(0),
                    match.start(),
                    match.end(),
                    entity_type,
                    0.90,
                    "case_subject",
                    "USER",
                )
        # Merge repeated detections of the same entity without guessing that
        # substring-related names belong to the same person or company.
        candidates = self._merge_candidates_by_entity(
            candidates, source_text, alias_map, used_aliases
        )
        return self.resolve_overlaps(candidates)

    def detect_with_llm(
        self,
        source_text: str,
        llm_response: dict | None = None,
        *,
        subject_names: Sequence[str] = (),
        aliases: Mapping[str, str] | None = None,
    ) -> list[RedactionCandidate]:
        """Merge regex detection with LLM semantic candidates."""
        regex_candidates = self.detect(source_text, subject_names=subject_names, aliases=aliases)
        if llm_response is None:
            return regex_candidates
        try:
            llm_items = validate_llm_candidates(source_text, llm_response)
        except ValueError:
            return regex_candidates
        alias_map = dict(aliases or {})
        for candidate in regex_candidates:
            if candidate.canonical_entity_id:
                alias_map[candidate.canonical_entity_id] = candidate.replacement
        used_aliases = set(alias_map.values())
        llm_candidates: list[RedactionCandidate] = []
        for item in llm_items:
            value = str(item["text"])
            entity_type = str(item["type"])
            confidence = float(item["confidence"])
            start = 0
            while True:
                pos = source_text.find(value, start)
                if pos == -1:
                    break
                replacement = self._replacement(entity_type, value, alias_map, used_aliases)
                policy = entity_policy(entity_type)
                llm_candidates.append(
                    RedactionCandidate(
                        entity_type=entity_type,
                        start_offset=pos,
                        end_offset=pos + len(value),
                        replacement=replacement,
                        action=policy.default_action,
                        confidence=confidence,
                        rule_code="llm_semantic",
                        original_fingerprint=fingerprint(value),
                        canonical_entity_id=fingerprint(value),
                        risk_level=policy.risk_level,
                        detection_method="LLM",
                        requires_confirmation=policy.requires_confirmation,
                    )
                )
                start = pos + 1
        return self.resolve_overlaps(list(regex_candidates) + llm_candidates)

    def _merge_candidates_by_entity(
        self,
        candidates: list[RedactionCandidate],
        source_text: str,
        aliases: dict[str, str],
        used_aliases: set[str],
    ) -> list[RedactionCandidate]:
        """Merge candidates that refer to the same real-world entity.

        Only candidates with the same canonical identity are merged.  A prior
        substring rule incorrectly conflated distinct names such as "张三" and
        "张三丰", which is unacceptable for legal-document redaction.
        """
        if len(candidates) <= 1:
            return candidates

        # Build groups: entities with overlapping/substring text are merged
        groups: list[list[RedactionCandidate]] = []
        processed: set[int] = set()

        for i, c1 in enumerate(candidates):
            if i in processed:
                continue
            group = [c1]
            processed.add(i)

            for j in range(i + 1, len(candidates)):
                if j in processed:
                    continue
                c2 = candidates[j]

                if (
                    c1.entity_type == c2.entity_type
                    and c1.canonical_entity_id
                    and c1.canonical_entity_id == c2.canonical_entity_id
                ):
                    group.append(c2)
                    processed.add(j)

            groups.append(group)

        # For each group, pick the longest text as the "canonical" value
        # and assign the same replacement to all
        merged: list[RedactionCandidate] = []
        for group in groups:
            if len(group) == 1:
                merged.append(group[0])
                continue

            # Find the canonical (longest/most specific) text
            canonical = max(group, key=lambda c: c.end_offset - c.start_offset)
            replacement = canonical.replacement

            for c in group:
                if c is canonical:
                    merged.append(c)
                else:
                    merged.append(
                        RedactionCandidate(
                            entity_type=c.entity_type,
                            start_offset=c.start_offset,
                            end_offset=c.end_offset,
                            replacement=replacement,  # Use the same alias
                            action=c.action,
                            confidence=max(c.confidence, 0.85),
                            rule_code=f"{c.rule_code}+merged",
                            original_fingerprint=c.original_fingerprint,
                            canonical_entity_id=canonical.canonical_entity_id
                            or c.canonical_entity_id,
                            risk_level=canonical.risk_level,
                            detection_method=c.detection_method,
                            requires_confirmation=canonical.requires_confirmation,
                        )
                    )

        return sorted(merged, key=lambda c: (c.start_offset, c.end_offset))

    def resolve_overlaps(
        self, candidates: Sequence[RedactionCandidate]
    ) -> list[RedactionCandidate]:

        selected: list[RedactionCandidate] = []
        for candidate in sorted(
            candidates,
            key=lambda item: (
                -int(item.detection_method == "USER"),
                -RISK_ORDER.get(item.risk_level, 0),
                -DETECTOR_ORDER.get(item.detection_method, 0),
                -(item.end_offset - item.start_offset),
                item.start_offset,
            ),
        ):
            if candidate.start_offset >= candidate.end_offset:
                continue
            if any(
                candidate.start_offset < current.end_offset
                and candidate.end_offset > current.start_offset
                for current in selected
            ):
                continue
            selected.append(candidate)
        return sorted(selected, key=lambda item: (item.start_offset, item.end_offset))

    def validate(self, source_text: str, candidates: Sequence[RedactionCandidate]) -> None:
        previous_end = -1
        for item in sorted(candidates, key=lambda current: current.start_offset):
            if not 0 <= item.start_offset < item.end_offset <= len(source_text):
                raise ValueError("敏感项位置超出原文范围")
            if item.start_offset < previous_end:
                raise ValueError("敏感项存在重叠，请先调整位置")
            if (
                not item.replacement
                or item.replacement == source_text[item.start_offset : item.end_offset]
            ):
                raise ValueError("替换占位符不得为空或与原文相同")
            if "*" in item.replacement:
                raise ValueError("外部模型输入不得使用星号掩码，请改用语义占位符")
            previous_end = item.end_offset

    def apply(self, source_text: str, candidates: Sequence[RedactionCandidate]) -> str:
        active = [
            item
            for item in candidates
            if getattr(item, "action", "full_replace") != "keep"
            and getattr(item, "review_status", "待确认") not in {"已驳回", "已移除", "已保留"}
        ]
        normalized = [
            RedactionCandidate(
                entity_type=item.entity_type,
                start_offset=item.start_offset,
                end_offset=item.end_offset,
                replacement=item.replacement,
                action=item.action,
                confidence=float(getattr(item, "confidence", 1.0)),
                rule_code=item.rule_code,
                original_fingerprint=item.original_fingerprint,
                canonical_entity_id=getattr(item, "canonical_entity_id", None),
                risk_level=getattr(item, "risk_level", entity_policy(item.entity_type).risk_level),
                detection_method=getattr(item, "detection_method", "REGEX"),
                requires_confirmation=bool(getattr(item, "requires_confirmation", True)),
            )
            for item in active
        ]
        self.validate(source_text, normalized)
        result = source_text
        for item in reversed(normalized):
            result = f"{result[: item.start_offset]}{item.replacement}{result[item.end_offset :]}"
        return result

    build_preview = apply

    def manual_item(
        self,
        source_text: str,
        *,
        start_offset: int,
        end_offset: int,
        entity_type: str,
        replacement: str,
        action: str,
        confidence: float = 1.0,
        rule_code: str = "manual",
        canonical_entity_id: str | None = None,
    ) -> RedactionCandidate:
        if not 0 <= start_offset < end_offset <= len(source_text):
            raise ValueError("人工标记的位置无效")
        original = source_text[start_offset:end_offset]
        if not replacement:
            replacement = self.create_alias(entity_type, ())
            action = "consistent_alias"
        return self._candidate(
            original,
            start_offset,
            end_offset,
            entity_type,
            replacement,
            action,
            confidence,
            rule_code,
            detection_method="USER",
            canonical_entity_id=canonical_entity_id,
        )


def validate_llm_candidates(
    source_text: str, payload: object, *, max_entities: int = 100, max_text_length: int = 120
) -> list[dict[str, object]]:
    """Validate structured semantic candidates without calling an external model."""
    allowed = {"自然人姓名", "企业名称", "详细地址", "微信号", "合同编号", "项目名称", "案号"}
    if not isinstance(payload, dict) or not isinstance(payload.get("entities"), list):
        raise ValueError("脱敏语义识别结果必须是包含 entities 数组的对象")
    if len(payload["entities"]) > max_entities:
        raise ValueError("脱敏语义识别结果数量超过上限")
    valid: list[dict[str, object]] = []
    seen: set[tuple[str, int]] = set()
    for item in payload["entities"]:
        if not isinstance(item, dict):
            continue
        value = item.get("text")
        entity_type = item.get("type")
        confidence = item.get("confidence")
        if (
            not isinstance(value, str)
            or not value
            or len(value) > max_text_length
            or value not in source_text
        ):
            continue
        if (
            entity_type not in allowed
            or not isinstance(confidence, (int, float))
            or not 0 <= confidence <= 1
        ):
            continue
        start = source_text.find(value)
        key = (entity_type, start)
        if key in seen:
            continue
        seen.add(key)
        valid.append(
            {
                "text": value,
                "type": entity_type,
                "reason": item.get("reason"),
                "confidence": float(confidence),
            }
        )
    return valid
