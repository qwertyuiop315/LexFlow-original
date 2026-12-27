from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from .base import ClaimFrameworkDefinition, ElementFrameworkDefinition, LegalFrameworkDefinition

if TYPE_CHECKING:
    from ..providers.base import ReasoningProvider, ReasoningProviderResponse
    from ..schemas import ContractReasoningCandidate, ReasoningInputContext


FRAMEWORK_CODE = "contract.breach_liability.v1"
METHODOLOGY_VERSION = "contract-breach-v1"
CLASSIFICATION_CODE = "CONTRACT_BREACH_DISPUTE"
TEMPLATE_VERSION = "contract-elements-v1"


def _element(
    key: str,
    element_type: str,
    name: str,
    legal_question: str,
    burden_party: str | None = None,
) -> ElementFrameworkDefinition:
    return ElementFrameworkDefinition(
        key=key,
        element_type=element_type,
        name=name,
        legal_question=legal_question,
        burden_party=burden_party,
    )


_CLAIMS = {
    "PAYMENT_OBLIGATION": ClaimFrameworkDefinition(
        code="PAYMENT_OBLIGATION",
        label="支付合同价款",
        elements=(
            _element(
                "contract_binding",
                "right_creation",
                "合同拘束力",
                "当事人之间是否存在有效且具有拘束力的合同关系？",
                "claimant",
            ),
            _element(
                "payment_obligation",
                "right_creation",
                "付款义务",
                "被请求方是否负有明确的付款义务？",
                "claimant",
            ),
            _element(
                "payment_due",
                "right_creation",
                "付款期限届满",
                "付款义务是否已经届期且具备履行条件？",
                "claimant",
            ),
            _element(
                "payment_outstanding",
                "right_obstruction",
                "未足额付款",
                "被请求方是否仍有到期款项未支付？",
                "claimant",
            ),
        ),
    ),
    "SPECIFIC_PERFORMANCE": ClaimFrameworkDefinition(
        code="SPECIFIC_PERFORMANCE",
        label="继续履行",
        elements=(
            _element(
                "contract_binding",
                "right_creation",
                "合同拘束力",
                "当事人之间是否存在有效且具有拘束力的合同关系？",
                "claimant",
            ),
            _element(
                "performance_obligation",
                "right_creation",
                "履行义务",
                "被请求方是否负有明确的合同履行义务？",
                "claimant",
            ),
            _element(
                "performance_due",
                "right_creation",
                "履行期限届满",
                "该履行义务是否已经届期？",
                "claimant",
            ),
            _element(
                "nonperformance",
                "right_obstruction",
                "未履行",
                "被请求方是否未按约履行？",
                "claimant",
            ),
            _element(
                "performance_possible",
                "remedy",
                "继续履行可行性",
                "该义务在法律和事实上是否仍可继续履行？",
                "claimant",
            ),
        ),
    ),
    "BREACH_DAMAGES": ClaimFrameworkDefinition(
        code="BREACH_DAMAGES",
        label="违约损害赔偿",
        elements=(
            _element(
                "contract_binding",
                "right_creation",
                "合同拘束力",
                "当事人之间是否存在有效且具有拘束力的合同关系？",
                "claimant",
            ),
            _element(
                "contractual_obligation",
                "right_creation",
                "合同义务",
                "被请求方承担的合同义务内容是否明确？",
                "claimant",
            ),
            _element(
                "breach",
                "right_obstruction",
                "违约行为",
                "被请求方是否实施了不履行或不符合约定的行为？",
                "claimant",
            ),
            _element("loss", "remedy", "损失", "请求方是否发生可证明的损失？", "claimant"),
            _element(
                "causation",
                "remedy",
                "因果关系",
                "违约行为与所主张损失之间是否存在因果关系？",
                "claimant",
            ),
            _element(
                "foreseeability",
                "remedy",
                "可预见范围",
                "损失是否处于订约时可预见或应当预见的范围？",
                "claimant",
            ),
        ),
    ),
    "LIQUIDATED_DAMAGES": ClaimFrameworkDefinition(
        code="LIQUIDATED_DAMAGES",
        label="违约金",
        elements=(
            _element(
                "contract_binding",
                "right_creation",
                "合同拘束力",
                "当事人之间是否存在有效且具有拘束力的合同关系？",
                "claimant",
            ),
            _element(
                "liquidated_clause",
                "right_creation",
                "违约金约定",
                "合同是否存在明确的违约金条款？",
                "claimant",
            ),
            _element(
                "triggering_breach",
                "right_obstruction",
                "约定违约情形",
                "被请求方的行为是否构成条款约定的违约情形？",
                "claimant",
            ),
            _element(
                "liquidated_amount",
                "remedy",
                "违约金计算",
                "主张的违约金是否按约定方式计算？",
                "claimant",
            ),
            _element(
                "adjustment",
                "defense",
                "违约金调整",
                "是否存在请求调高或调低违约金的事实基础？",
                "party_asserting_adjustment",
            ),
        ),
    ),
    "TERMINATION_FOR_BREACH": ClaimFrameworkDefinition(
        code="TERMINATION_FOR_BREACH",
        label="因违约解除合同",
        elements=(
            _element(
                "contract_binding",
                "right_creation",
                "合同拘束力",
                "当事人之间是否存在有效且具有拘束力的合同关系？",
                "claimant",
            ),
            _element(
                "termination_ground",
                "right_obstruction",
                "解除事由",
                "是否发生约定或法定的合同解除事由？",
                "claimant",
            ),
            _element(
                "material_breach",
                "right_obstruction",
                "根本违约程度",
                "违约是否足以影响合同目的实现？",
                "claimant",
            ),
            _element(
                "termination_notice",
                "procedure",
                "解除通知",
                "解除权是否以可证明的方式向对方行使？",
                "claimant",
            ),
            _element(
                "termination_effective",
                "right_extinction",
                "解除生效",
                "解除是否已经生效且未受除斥期间等障碍影响？",
                "claimant",
            ),
        ),
    ),
    "RESTITUTION_AFTER_TERMINATION": ClaimFrameworkDefinition(
        code="RESTITUTION_AFTER_TERMINATION",
        label="解除后的返还与清算",
        elements=(
            _element(
                "termination_effective",
                "right_extinction",
                "合同已经解除",
                "合同是否已经合法解除并发生效力？",
                "claimant",
            ),
            _element(
                "performance_received",
                "right_creation",
                "已受领履行",
                "被请求方是否受领了需要返还或折价补偿的履行？",
                "claimant",
            ),
            _element(
                "restitution_scope",
                "remedy",
                "返还范围",
                "返还、恢复原状或折价补偿的范围是否明确？",
                "claimant",
            ),
            _element(
                "settlement_offsets",
                "defense",
                "清算与抵扣",
                "是否存在应在合同清算中抵扣的利益、费用或损失？",
                "party_asserting_offset",
            ),
        ),
    ),
}

SUPPORTED_DEFENSES = frozenset(
    {
        "CONTRACT_NOT_FORMED",
        "CONTRACT_INVALID",
        "OBLIGATION_NOT_DUE",
        "PERFORMANCE_COMPLETED",
        "CREDITOR_NONPERFORMANCE",
        "CONCURRENT_PERFORMANCE_DEFENSE",
        "PRIOR_PERFORMANCE_DEFENSE",
        "INSECURITY_DEFENSE",
        "FORCE_MAJEURE",
        "EXEMPTION_OR_LIMITATION_CLAUSE",
        "NO_DAMAGE",
        "NO_CAUSATION",
        "UNFORESEEABLE_DAMAGE",
        "FAILURE_TO_MITIGATE",
        "LIQUIDATED_DAMAGE_ADJUSTMENT",
    }
)

CONTRACT_BREACH_FRAMEWORK_V1 = LegalFrameworkDefinition(
    code=FRAMEWORK_CODE,
    methodology_version=METHODOLOGY_VERSION,
    classification_code=CLASSIFICATION_CODE,
    element_template_version=TEMPLATE_VERSION,
    claim_definitions=MappingProxyType(_CLAIMS),
    supported_defenses=SUPPORTED_DEFENSES,
)


class ContractBreachFrameworkV1:
    definition = CONTRACT_BREACH_FRAMEWORK_V1

    def __init__(self, *, provider: ReasoningProvider | None = None) -> None:
        if provider is None:
            from ..providers.fake_reasoning import FakeReasoningProvider

            provider = FakeReasoningProvider()
        self.provider = provider
        self.last_response: ReasoningProviderResponse | None = None

    def analyze(self, context: ReasoningInputContext) -> ContractReasoningCandidate:
        from ..errors import CANDIDATE_INVALID, LegalReasoningRuntimeError
        from ..providers.base import ReasoningProviderResponse, build_provider_request

        request = build_provider_request(
            context,
            self.definition,
            privacy_mode=self.provider.privacy_mode,
        )
        response = ReasoningProviderResponse.model_validate(self.provider.generate(request))
        if response.request_hash != request.request_hash:
            raise LegalReasoningRuntimeError(
                CANDIDATE_INVALID,
                "Reasoning provider response is bound to a different request.",
            )
        self.last_response = response
        return response.candidate
