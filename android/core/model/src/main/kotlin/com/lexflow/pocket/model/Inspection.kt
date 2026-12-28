package com.lexflow.pocket.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** 送检的内容是哪一种。[unit] 是量词，用来说「这张图片」「一段视频」。 */
@Serializable
enum class Media(val label: String, val unit: String) {
    @SerialName("image") IMAGE("图片", "张"),

    @SerialName("video") VIDEO("视频", "段"),

    @SerialName("audio") AUDIO("语音", "段"),

    @SerialName("text") TEXT("文字", "段"),
}

/**
 * 内容是怎么到手的。
 *
 * [original] 为假时拿到的不是原文件：截图和录屏会丢掉文件里的全部标识，这时没找到标识说明不了什么。
 */
@Serializable
enum class Arrival(val label: String, val original: Boolean) {
    @SerialName("shared") SHARED("从别的应用分享来的", true),

    @SerialName("picked") PICKED("从手机里选的", true),

    @SerialName("screenshot") SCREENSHOT("屏幕截图", false),

    @SerialName("screen") SCREEN("从屏幕上取的样", false),

    @SerialName("typed") TYPED("复制来的文字", false),
}

/** 鉴别结论。只说依据到了什么程度，没有「这是真的」这一档。 */
@Serializable
enum class Verdict(val label: String, val meaning: String) {
    /** 文件标识、签名凭证或画面上的字写明了是 AI 生成。 */
    @SerialName("declared") DECLARED("写明是 AI 生成", "有能当场核对的依据，写明了是 AI 生成的。"),

    /** 没有写明，但模型或文件里的痕迹指向 AI。 */
    @SerialName("clues") CLUES("有 AI 线索", "有些地方指向 AI，但还不能下定论。"),

    /** 带着相机签过名的拍摄凭证，签名以后没有改过。 */
    @SerialName("captured") CAPTURED("有拍摄凭证", "相机给这个文件签过名，签名以后没有改过。"),

    @SerialName("nothing") NOTHING("没看出 AI 痕迹", "这不等于是真的，也可能是手机看不出来。"),

    @SerialName("unclear") UNCLEAR("没法判断", "能看的都看了，依据还不够下结论。"),
}

/** 一条依据是从哪里来的。模型估计的只能当线索，其余的可以当场核对。 */
@Serializable
enum class Basis(val label: String, val checkable: Boolean) {
    @SerialName("credential") CREDENTIAL("签名凭证", true),

    @SerialName("mark") MARK("文件标识", true),

    @SerialName("trace") TRACE("文件痕迹", true),

    @SerialName("visible") VISIBLE("文字提示", true),

    @SerialName("model") MODEL("模型估计", false),

    @SerialName("quality") QUALITY("材料情况", true),
}

/**
 * 一张证据卡：看到了什么、能支持什么、不能判断什么。
 *
 * 和工作台用同一种格式，移交过去可以直接接着复核。
 */
@Serializable
data class EvidenceCard(
    val id: String,
    val basis: Basis,
    val observation: String,
    val support: String,
    val limit: String,
    /** 展开后能逐条核对的细节，如字段原文、每一段的分数。 */
    val details: List<String> = emptyList(),
) {
    companion object {
        /** 这张卡里写着录音的原话。用户没选带文字时，不能跟着别的卡一起发出去。 */
        const val SPOKEN = "spoken"
    }
}

/** 话里值得警惕的地方。和内容是不是 AI 做的无关，所以单独提醒，不受鉴别结论影响。 */
@Serializable
enum class Ploy(val label: String) {
    @SerialName("money") MONEY("要你转钱"),

    @SerialName("secret") SECRET("要验证码、密码或共享屏幕"),

    @SerialName("hurry") HURRY("催你马上办"),

    @SerialName("hush") HUSH("不让你告诉别人"),

    @SerialName("new-contact") NEW_CONTACT("换了号码或账号来找你"),

    @SerialName("lead-away") LEAD_AWAY("引你去别的地方"),

    @SerialName("proxy") PROXY("说自己办不了，让你代付代买"),

    @SerialName("profit") PROFIT("许诺稳赚或返利"),

    @SerialName("authority") AUTHORITY("自称熟人、领导、客服或公检法"),

    @SerialName("endorsement") ENDORSEMENT("搬出名人、专家或神效"),
}

/** 在哪句话里看到了哪种套路。[quote] 是原文。 */
@Serializable
data class PloySign(val ploy: Ploy, val quote: String)

/** 提醒到哪一步：不提醒，先核实，先停手。 */
enum class Alarm { NONE, CHECK, STOP }

/** 张口就要验证码、支付密码，或者让人把钱转到「安全账户」。光这一句就该停手，不用等别的套路。 */
private val PLAIN_THEFT =
    "(?:验证码|校验码|动态码|支付密码|取款密码|银行卡密码)".let { code ->
        Regex("""$code[^，。,]{0,8}(?:告诉|发给|发我|发过来|给我|念给|报给|报一下)|(?:(?:告诉|发给|念给|报给)(?:我|他|她|客服)|提供|报出|念出)[^，。,]{0,6}$code|安全账户""")
    }

private val BADGE = Regex("公安|警|检察|法院|派出所|刑侦|经侦|反诈|通缉|传票")

/** 亲友之间也常这样说，凑在一起只提醒核实，不拦。 */
private val EVERYDAY = setOf(Ploy.MONEY, Ploy.HURRY, Ploy.PROXY)

/** 有这几样才值得提醒。「赶快点链接」这类推销话，光催人、引流，不打扰用户。 */
private val WEIGHTY = setOf(Ploy.MONEY, Ploy.SECRET, Ploy.AUTHORITY, Ploy.PROXY)

/** 自称公安、检察院、法院。真的公检法不会在微信、QQ 上办案，也不会叫人别挂电话、去没人的地方。 */
fun claimsBadge(signs: Collection<PloySign>): Boolean = signs.any { it.ploy == Ploy.AUTHORITY && BADGE.containsMatchIn(it.quote) }

/** 单独一种套路大多是平常话，两种以上凑在一起才提醒。涉及钱和密码，或者冒充公检法引人私下联系，就要停手。 */
fun alarm(signs: Collection<PloySign>): Alarm {
    val ploys = signs.map { it.ploy }.toSet()
    return when {
        signs.any { PLAIN_THEFT.containsMatchIn(it.quote) } -> Alarm.STOP
        ploys.size < 2 -> Alarm.NONE
        Ploy.SECRET in ploys || (Ploy.MONEY in ploys && !EVERYDAY.containsAll(ploys)) -> Alarm.STOP
        claimsBadge(signs) && (Ploy.LEAD_AWAY in ploys || Ploy.HUSH in ploys) -> Alarm.STOP
        ploys.any { it in WEIGHTY } -> Alarm.CHECK
        else -> Alarm.NONE
    }
}

fun isRisky(signs: Collection<PloySign>): Boolean = alarm(signs) == Alarm.STOP

/** 一次鉴别的完整结果。 */
@Serializable
data class Inspection(
    val media: Media,
    val arrival: Arrival,
    val verdict: Verdict,
    val cards: List<EvidenceCard>,
    val signs: List<PloySign> = emptyList(),
    /** 用到的规则和模型，连同版本，以后可以照着重做一遍。 */
    val engine: List<String>,
    val at: Timestamp,
    val millis: Long,
) {
    val ploys: Set<Ploy> get() = signs.map { it.ploy }.toSet()

    /** 和鉴别结论无关：真人发来的也可能是骗局。 */
    val risky: Boolean get() = isRisky(signs)
}
