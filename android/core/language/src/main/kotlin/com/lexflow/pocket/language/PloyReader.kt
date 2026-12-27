package com.lexflow.pocket.language

import com.lexflow.pocket.model.Ploy
import com.lexflow.pocket.model.PloySign

/**
 * 从话里找常见的骗术套路，并指出是哪一句。
 *
 * 画面、声音可以做得很真，但骗子最后总要你转钱、给验证码、别告诉别人。
 * 所以这一步不看内容是不是 AI 做的，单独提醒。
 */
object PloyReader {
    private const val QUOTE_LENGTH = 48
    private val SENTENCE = Regex("""[^。！？!?；;\n]+""")

    /** 反诈宣传、好心提醒里也有「转账」「验证码」，不能当成套路。「别告诉你妈」不是提醒，所以要看劝的是什么。 */
    private val WARNING =
        Regex(
            """(?:不要|别|切勿|请勿|勿)(?:再|轻易|随意|随便|盲目|向|给|对|陌生人|他人|任何人|对方)*(?:转|汇|打款|点|扫|信|相信|轻信|透露|泄露|提供|下载|共享|添加|加|刷单)""" +
                """|谨防|警惕|小心|防止|防范|绝?不会(?:要求|让|向|索要)|如遇|举报|诈骗分子|骗子|反诈""",
        )

    private val CUES: Map<Ploy, Regex> =
        mapOf(
            Ploy.MONEY to
                """(?:转|打|汇|垫|借|凑)(?:给|到|过来|一下|点|我|个|付|上|些)?[^，。,]{0,6}(?:\d|钱|款|元|块|万|千|账)|转账|汇款|刷单|保证金|解冻费|手续费|安全账户|代付|红包给我""",
            Ploy.SECRET to
                """验证码|动态码|校验码|支付密码|取款密码|银行卡(?:号|密码)|(?:共享|分享)屏幕|屏幕共享|远程(?:协助|控制)|身份证(?:号|照|正反面)|刷(?:一?下)?脸""",
            Ploy.HURRY to """马上|立刻|立即|赶紧|赶快|来不及|快点|急用|急需|抓紧|晚了就|最后[一二三\d]|(?:今天|今晚|[\d一二三半]+\s*个?(?:分钟|小时))[^，。,]{0,3}(?:之?前|以?内)""",
            Ploy.HUSH to """(?:别|不要|先别|不能|千万别)(?:跟|和|对|告诉|让|声张|打给|给[^，。,]{1,6}打|打电话|问[^，。,]{0,4}(?:爸|妈|别人|同事))|保密|不方便(?:接|说|视频|讲)|(?:听筒|话筒|手机|摄像头)(?:坏|摔|不好使)""",
            Ploy.NEW_CONTACT to """(?:新(?:的)?|换了?(?:个|了)?)(?:手机)?(?:号码?|微信|账号)|(?:原来|以前|之前)的?(?:号码?|微信|手机)[^，。,]{0,6}(?:不用|丢|被盗|登不上|停)|用(?:别人|同事|朋友|同学)的?(?:手机|微信)""",
            Ploy.LEAD_AWAY to """https?://|(?:点|打开)[^，。,]{0,6}链接|扫[^，。,]{0,4}(?:码|二维码)|加(?:我|一?下|个)?[^，。,]{0,3}(?:微信|QQ|群)|进群|下载[^，。,]{0,10}(?:APP|软件|会议|客户端)|会议号""",
            Ploy.PROFIT to """稳赚|保本|包赚|躺赚|日(?:入|赚)|月入[^，。,]{0,4}万|返利|返现|高收益|零风险|内幕|翻(?:倍|番)|带(?:你|大家)(?:赚|炒|投)""",
            Ploy.AUTHORITY to
                """(?:我是|这里是|这边是)[^，。,]{0,12}(?:客服|公安|警察|民警|警官|检察|法院|银行|社保|医保|领导|经理|主任|老师|平台)|我是你[^，。,]{0,4}(?:儿子|女儿|孙|外甥|侄|领导|老板|同学|战友)|涉嫌[^，。,]{0,6}(?:洗钱|犯罪|违法|诈骗)|通缉|传票|(?:账户|账号|银行卡|包裹|快递|社保卡)[^，。,]{0,8}(?:异常|冻结|违规|丢失|涉案)|征信""",
            Ploy.ENDORSEMENT to
                """(?:专家|教授|院士|名医|主任医师|明星|航天员)[^，。,]{0,10}(?:推荐|代言|亲测|都在(?:用|吃)|研发)|根治|治愈|神效|特效药|祖传|百分之?百有效|药到病除|包(?:治|好)""",
        ).mapValues { (_, pattern) -> Regex(pattern, RegexOption.IGNORE_CASE) }

    /** 每种套路只留最先出现的一句。 */
    fun read(text: String): List<PloySign> {
        val sentences = SENTENCE.findAll(text).map { it.value.trim() }.filter { it.isNotEmpty() && !WARNING.containsMatchIn(it) }.toList()
        return CUES.mapNotNull { (ploy, cue) -> sentences.firstNotNullOfOrNull { sentence -> cue.find(sentence)?.let { PloySign(ploy, excerpt(sentence, it.range)) } } }
    }

    /** 句子太长时，截取命中位置前后的一段。 */
    private fun excerpt(sentence: String, hit: IntRange): String {
        if (sentence.length <= QUOTE_LENGTH) return sentence
        val start = (hit.first - QUOTE_LENGTH / 3).coerceIn(0, sentence.length - QUOTE_LENGTH)
        return "${if (start > 0) "…" else ""}${sentence.substring(start, start + QUOTE_LENGTH)}${if (start + QUOTE_LENGTH < sentence.length) "…" else ""}"
    }
}
