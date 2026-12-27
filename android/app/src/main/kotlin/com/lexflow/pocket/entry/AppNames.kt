package com.lexflow.pocket.entry

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentSender
import android.os.Build
import androidx.core.content.IntentCompat
import com.lexflow.pocket.graph

/** 常见应用的名字。认不出的写「其他应用」，不去查询手机上装了什么。 */
object AppNames {
    const val UNKNOWN = "其他应用"

    private val KNOWN =
        mapOf(
            "com.tencent.mm" to "微信",
            "com.tencent.mobileqq" to "QQ",
            "com.tencent.wework" to "企业微信",
            "com.alibaba.android.rimet" to "钉钉",
            "com.ss.android.lark" to "飞书",
            "com.taobao.taobao" to "淘宝",
            "com.xunmeng.pinduoduo" to "拼多多",
            "com.jingdong.app.mall" to "京东",
            "com.xingin.xhs" to "小红书",
            "com.ss.android.ugc.aweme" to "抖音",
            "com.smile.gifmaker" to "快手",
            "tv.danmaku.bili" to "哔哩哔哩",
            "com.sina.weibo" to "微博",
            "com.zhihu.android" to "知乎",
            "com.taobao.idlefish" to "闲鱼",
            "com.eg.android.AlipayGphone" to "支付宝",
            "com.android.mms" to "短信",
            "com.google.android.apps.messaging" to "短信",
        )

    fun of(packageName: String?): String? = KNOWN[packageName]
}

/** 用户在分享面板里选了哪个应用，由系统告诉我们，记「怎么发的」时不用再问。 */
class ShareChosen : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val chosen = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_CHOSEN_COMPONENT, ComponentName::class.java)
        context.graph.sharedTo.value = AppNames.of(chosen?.packageName) ?: AppNames.UNKNOWN
    }

    companion object {
        fun sender(context: Context): IntentSender {
            // 系统要往里面填选中的应用，所以必须可变；意图写明了接收者，别的应用拿不走。
            val mutable = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
            return PendingIntent.getBroadcast(context, 0, Intent(context, ShareChosen::class.java), mutable or PendingIntent.FLAG_UPDATE_CURRENT).intentSender
        }
    }
}
