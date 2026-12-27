package com.lexflow.pocket.check

import android.content.Context
import android.net.Uri
import com.lexflow.pocket.model.Arrival
import com.lexflow.pocket.platform.inspect.Specimen

/** 随安装包带的样例，第一次用的人可以先试一遍，性能自检也用它们。来历见 android/README.md。 */
enum class Samples(val title: String, val file: String) {
    PICTURE("带 AI 标识的图片", "picture.jpg"),
    VOICE("一段合成语音", "voice.wav"),
    WORDS("一条催转账的消息", "words.txt"),
    ;

    /** 解到缓存里再当普通文件看，和用户自己选的文件走同一条路。 */
    fun open(context: Context): Specimen {
        val asset = "sample/$file"
        if (this == WORDS) return Specimen.words(context.assets.open(asset).use { it.readBytes().decodeToString().trim() })
        val copy = context.cacheDir.resolve(asset).apply { parentFile?.mkdirs() }
        context.assets.open(asset).use { from -> copy.outputStream().use(from::copyTo) }
        return Specimen.file(context.contentResolver, Uri.fromFile(copy), Arrival.PICKED)
    }
}
