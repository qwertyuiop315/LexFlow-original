package com.lexflow.pocket

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 「由用户决定」这件事写成规则，每次构建都检查。
 *
 * 能让内容离开手机的写法只准出现在指定的文件里，别处一出现就不通过，不用靠人记得。
 */
class RulesTest {
    private val sources =
        listOf("../core", "../platform", ".").flatMap { root ->
            File(root).walk().filter { it.extension == "kt" && "/src/main/" in it.invariantSeparatorsPath }.map { it.name to it.readText() }.toList()
        }

    private fun filesWith(pattern: String): Set<String> = sources.filter { (_, text) -> Regex(pattern).containsMatchIn(text) }.map { it.first }.toSet()

    @Test
    fun `对外动作只能由动作执行器发起，联网只有一个出口`() {
        assertTrue("没有读到源码", sources.size > 60)
        assertEquals(setOf("ActionRunner.kt"), filesWith("""ACTION_DIAL|ACTION_INSERT|createChooser|FileProvider"""))
        assertEquals(setOf("MeteredHttp.kt"), filesWith("""OkHttpClient|HttpURLConnection|java\.net\.Socket"""))
    }

    @Test
    fun `不替用户点、不在背后读屏、不把内容写进系统日志`() {
        assertEquals(emptySet<String>(), filesWith("""AccessibilityService|ACTION_CALL\b|SmsManager"""))
        assertEquals("看屏幕只能从系统的同意窗口开始", setOf("SampleActivity.kt", "SampleService.kt", "ScreenSampler.kt"), filesWith("MediaProjection"))
        assertEquals(emptySet<String>(), filesWith("""android\.util\.Log|printStackTrace|println\("""))
    }

    @Test
    fun `清单里只有用得到的权限`() {
        val asked = Regex("""uses-permission android:name="android\.permission\.(\w+)""").findAll(File("src/main/AndroidManifest.xml").readText()).map { it.groupValues[1] }.toSet()
        assertEquals(
            setOf(
                "INTERNET",
                "POST_NOTIFICATIONS",
                "READ_MEDIA_IMAGES",
                "READ_MEDIA_VISUAL_USER_SELECTED",
                "READ_EXTERNAL_STORAGE",
                "CAMERA",
                "RECORD_AUDIO",
                "FOREGROUND_SERVICE",
                "FOREGROUND_SERVICE_MEDIA_PROJECTION",
            ),
            asked,
        )
    }
}
