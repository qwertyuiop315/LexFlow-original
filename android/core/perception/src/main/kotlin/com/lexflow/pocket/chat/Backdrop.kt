package com.lexflow.pocket.chat

import com.lexflow.pocket.image.ColorVotes
import com.lexflow.pocket.image.RgbImage
import com.lexflow.pocket.image.colorDistance
import com.lexflow.pocket.model.Box

/** 从像素里看底色：页面是什么颜色，一行字落在什么颜色上，这块颜色延伸到哪里。 */
internal class Backdrop(private val image: RgbImage) {
    private val margin = maxOf(1, image.width / 100)

    /** 页面底色：聊天区左右两条边几乎总是空着的，取那里出现最多的颜色。 */
    val page: Int =
        ColorVotes().run {
            edges().forEach { (left, right) ->
                add(left)
                add(right)
            }
            winner()
        }

    /** 两条边是不是大半都露着底色。聊天截图是，照片和海报的边上什么颜色都有。 */
    val plainEdges: Boolean get() = edges().count { (left, right) -> isPage(left) && isPage(right) } * 2 >= edges().count()

    private fun edges(): Sequence<Pair<Int, Int>> = (0 until image.height step 4).asSequence().map { y -> image[margin, y] to image[image.width - 1 - margin, y] }

    /** 一行字的底色。先看文字框外圈，再到文字左侧的空白处取一次：压缩过的图里，紧挨着字的颜色是花的。 */
    fun around(box: Box): Int {
        val rough = ringColor(box)
        val votes = ColorVotes()
        for (x in box.left - box.height / 2..box.left - box.height / 4) {
            for (y in box.top..box.bottom step 2) votes.add(image[x.coerceIn(0, image.width - 1), y.coerceIn(0, image.height - 1)])
        }
        val clean = votes.winner()
        return if (colorDistance(clean, rough) <= SAME && isPage(clean) == isPage(rough)) clean else rough
    }

    private fun ringColor(box: Box): Int {
        val votes = ColorVotes()
        val gap = maxOf(2, box.height / 8)
        val top = (box.top - gap).coerceIn(0, image.height - 1)
        val bottom = (box.bottom + gap).coerceIn(0, image.height - 1)
        val left = (box.left - gap).coerceIn(0, image.width - 1)
        val right = (box.right + gap).coerceIn(0, image.width - 1)
        for (x in left..right step 2) {
            votes.add(image[x, box.top.coerceIn(0, image.height - 1)])
            votes.add(image[x, box.bottom.coerceIn(0, image.height - 1)])
        }
        for (y in top..bottom) {
            votes.add(image[left, y])
            votes.add(image[right, y])
        }
        return votes.winner()
    }

    fun isPage(color: Int): Boolean = colorDistance(color, page) <= FLAT

    /** 白气泡和浅灰页面可能只差十来级，所以容差取两者差距的一半，保证边界停在气泡边上。 */
    private fun tolerance(color: Int): Int = (colorDistance(color, page) / 2).coerceIn(FLAT / 2, SAME)

    /** 从文字左右两侧向外走，直到底色变了，得到气泡的左右边界。 */
    fun horizontalExtent(box: Box, color: Int): IntRange {
        val y = box.centerY.toInt().coerceIn(0, image.height - 1)
        // 离开文字一点再走，免得一开始就撞上笔画。
        val gap = box.height / 4
        val left = walk(box.left - gap, -1, 0, color) { image[it, y] }
        val right = walk(box.right + gap, 1, image.width - 1, color) { image[it, y] }
        return minOf(left, box.left)..maxOf(right, box.right)
    }

    /** 竖着看 [x] 这一列从 [from] 到 [to] 是不是一直是同一种底色。 */
    fun continuous(x: Int, from: Int, to: Int, color: Int): Boolean {
        val column = x.coerceIn(0, image.width - 1)
        val limit = tolerance(color)
        var different = 0
        for (y in from.coerceAtLeast(0)..to.coerceAtMost(image.height - 1)) {
            different = if (colorDistance(image[column, y], color) > limit) different + 1 else 0
            if (different >= RUN) return false
        }
        return true
    }

    /** 顶栏、输入栏与聊天区底色不同时，返回聊天区的上下范围；看不出来就是整张图。 */
    fun conversationRows(): IntRange {
        fun differs(y: Int) =
            colorDistance(image[margin, y], page) > FLAT && colorDistance(image[image.width - 1 - margin, y], page) > FLAT
        var top = 0
        while (top < image.height / 4 && differs(top)) top++
        var bottom = image.height - 1
        while (bottom > image.height * 3 / 4 && differs(bottom)) bottom--
        return (if (top == image.height / 4) 0 else top)..(if (bottom == image.height * 3 / 4) image.height - 1 else bottom)
    }

    private inline fun walk(start: Int, step: Int, end: Int, color: Int, pixel: (Int) -> Int): Int {
        var at = if (step < 0) maxOf(start, end) else minOf(start, end)
        var edge = at
        var different = 0
        val limit = tolerance(color)
        while (at != end) {
            at += step
            if (colorDistance(pixel(at), color) <= limit) {
                different = 0
                edge = at
            } else if (++different >= RUN) {
                return edge
            }
        }
        return end
    }

    private companion object {
        /** 平整底色之间的容差。微信聊天区和输入栏只差 10，不能再大。 */
        const val FLAT = 6

        /** 底色反差大时可以放宽一些，压缩过的图里文字边上会有杂色。 */
        const val SAME = 28
        const val RUN = 3
    }
}
