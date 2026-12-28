package com.lexflow.pocket.inspect.file

import java.io.IOException

/** 文件里的一条文字记载。名字和内容照原样留着，好让人自己去核对。 */
internal data class Field(val place: String, val name: String, val value: String)

/** 文件里的一段：叫什么、从哪里开始、占多少字节。 */
internal data class Block(val name: String, val start: Long, val size: Long) {
    val end: Long get() = start + size
}

/** 从容器里读出来的东西。一边读一边记，读到一半断了，前面记下的仍然有效。 */
internal class Contents {
    val fields = mutableListOf<Field>()

    /** 内容凭证的清单库，和它在文件里占的位置。 */
    val stores = mutableListOf<ByteArray>()
    val storeBlocks = mutableListOf<Block>()

    var width = 0
        private set
    var height = 0
        private set
    var seconds: Double? = null

    /** 有的地方读不通，没读到不等于没有。 */
    var damaged = false
        private set

    private var room = 8 shl 20

    fun add(place: String, name: String, value: String) {
        val clean = value.trim { it <= ' ' }
        if (clean.isEmpty()) return
        if (name.startsWith("exif:GPS") || name in COORDINATES) return addLocation(place)
        val kept = clean.take(LONGEST)
        room -= kept.length + name.length + 64
        if (room > 0) fields += Field(place, name, kept) else damaged = true
    }

    /** 只记「带着拍摄地点」。坐标在这里就丢掉，不会进到证据卡和案件里。 */
    fun addLocation(place: String) {
        fields += Field(place, LOCATION, "有")
    }

    fun addStore(bytes: ByteArray, blocks: List<Block>) {
        // 开头是 `jumb` 盒，里面第一个是写着类型的 `jumd` 盒。别的用途的 JUMBF 不算。
        if (bytes.size < 20 || String(bytes, 4, 16, Charsets.ISO_8859_1).let { it.take(4) != "jumb" || it.takeLast(4) != "c2pa" }) return
        stores += bytes
        storeBlocks += blocks
    }

    /** 一个文件里常有好几个尺寸（缩略图、封面），取最大的。 */
    fun size(width: Int, height: Int) {
        if (width in 1..MOST_PIXELS && height in 1..MOST_PIXELS && width.toLong() * height > this.width.toLong() * this.height) {
            this.width = width
            this.height = height
        }
    }

    /** 读一段。这一段坏了就记下来，接着读别的。 */
    inline fun attempt(read: () -> Unit) {
        try {
            read()
        } catch (_: IOException) {
            markDamaged()
        }
    }

    fun markDamaged() {
        damaged = true
    }

    companion object {
        const val LOCATION = "拍摄地点"

        /** 视频里写坐标的两个字段：安卓和早期 QuickTime 用前一个，苹果相机用后一个。 */
        private val COORDINATES = setOf("©xyz", "com.apple.quicktime.location.ISO6709")

        /** 工作流这样的长文本只留开头，判断来源够用。 */
        private const val LONGEST = 64 shl 10
        private const val MOST_PIXELS = 1_000_000
    }
}
