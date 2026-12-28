package com.lexflow.pocket.platform

import android.content.Context
import com.lexflow.pocket.matter.LogChain
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.platform.storage.EvidenceFiles
import com.lexflow.pocket.platform.storage.MatterStore
import com.lexflow.pocket.platform.storage.NoteStore
import com.lexflow.pocket.platform.storage.PocketDatabase
import com.lexflow.pocket.platform.storage.RemindedRow
import com.lexflow.pocket.platform.storage.SecretBox
import com.lexflow.pocket.platform.storage.SettingsStore
import java.time.Instant
import javax.crypto.AEADBadTagException
import javax.crypto.spec.SecretKeySpec
import kotlin.random.Random
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment

@RunWith(RobolectricTestRunner::class)
class StorageTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val context: Context = RuntimeEnvironment.getApplication()
    private val box = SecretBox(SecretKeySpec(ByteArray(32) { it.toByte() }, "AES"))
    private val database = PocketDatabase.inMemory(context)
    private var now = Instant.ofEpochSecond(1_800_000_000, 123_456_789)
    private val store = MatterStore(database.records(), box) { now.also { now = now.plusSeconds(1) } }

    private val opened = MatterEvent.Opened("脸被人拿去卖货", counterpart = "示例鲜果旗舰店")
    private val chosen = MatterEvent.SituationChosen("likeness", "脸被人拿去卖货")

    @After
    fun close() = database.close()

    @Test
    fun `写进去的事能还原，数据库里看不到明文`() =
        runTest {
            val id = store.create(opened, chosen)
            store.append(id, MatterEvent.FactNoted("platform", "示例视频平台"))
            val matter = store.all().single()
            assertEquals(listOf("示例鲜果旗舰店", "示例视频平台"), listOf(matter.counterpart, matter.facts["platform"]))
            assertEquals(listOf(1, 2, 3), store.history(id).map { it.sequence })
            assertNull(store.firstBroken(id))
            val raw = database.records().of(id).joinToString { String(it.payload) }
            assertFalse("数据库里不应出现原文", "卖货" in raw || "鲜果" in raw)
            store.delete(id)
            assertTrue(store.all().isEmpty())
        }

    @Test
    fun `记录被替换后打不开`() =
        runTest {
            val id = store.create(opened, chosen)
            val rows = database.records().of(id)
            assertThrows(AEADBadTagException::class.java) { box.open(rows[0].payload, "另一件事") }
            assertThrows(AEADBadTagException::class.java) { box.open(rows[0].payload.also { it[20] = (it[20] + 1).toByte() }, id) }
            assertEquals("只删掉第一条也能发现", 1, LogChain.firstBroken(store.history(id).drop(1)))
        }

    @Test
    fun `材料按指纹存放，内容变了能发现`() {
        val files = EvidenceFiles(folder.root.resolve("evidence"), folder.root.resolve("shared"), box)
        val digest = files.save("一张截图".toByteArray())
        assertEquals(digest, files.save("一张截图".toByteArray()))
        assertEquals("一张截图", String(files.read(digest)))
        val stored = folder.root.resolve("evidence").listFiles()!!.single()
        assertFalse("截图" in String(stored.readBytes()))
        assertTrue(files.intact(digest))
        stored.writeBytes(stored.readBytes().also { it[15] = (it[15] + 1).toByte() })
        assertFalse(files.intact(digest))
        assertThrows(IllegalArgumentException::class.java) { files.read("../../databases/lexflow.db") }
        val shared = files.expose("证据/1:原图.png") { it.write(byteArrayOf(1, 2)) }
        assertEquals("证据_1_原图.png", shared.name)
        files.clearExposed()
        assertFalse(shared.exists())
    }

    @Test
    fun `几兆的视频分段加密，少一段、换个次序都打不开`() {
        val files = EvidenceFiles(folder.root.resolve("evidence"), folder.root.resolve("shared"), box)
        for (size in listOf(0, 1, 1 shl 20, (5 shl 19) + 7)) {
            val video = Random(size).nextBytes(size)
            val digest = files.save(video)
            assertArrayEquals(video, files.read(digest))
            assertEquals("不用解密就知道有多大", size.toLong(), files.size(digest))
            assertArrayEquals("只解开头一段", video.copyOf(16), files.head(digest, 16))
        }
        val digest = files.save(Random(1).nextBytes(3 shl 20))
        val stored = folder.root.resolve("evidence/$digest.bin")
        val sealed = stored.readBytes()
        val piece = sealed.size / 3
        val pieces = List(3) { sealed.copyOfRange(it * piece, (it + 1) * piece) }
        for (broken in listOf(pieces.take(2), listOf(pieces[1], pieces[0], pieces[2]))) {
            stored.writeBytes(broken.reduce(ByteArray::plus))
            assertFalse(files.intact(digest))
        }
    }

    @Test
    fun `会主动运行和联网的功能默认都关着`() =
        runTest {
            val settings = SettingsStore(NoteStore(database.notes(), box))
            val initial = settings.current()
            assertFalse(initial.watchScreenshots || initial.cloudAssist)
            settings.update { it.copy(watchScreenshots = true, name = "小陈") }
            assertEquals("小陈", settings.current().author.name)
            assertFalse("小陈" in String(database.notes().get("settings")!!.content))
        }

    @Test
    fun `换了钥匙，之前的设置当作没有，新写的照常`() =
        runTest {
            val box = SecretBox(SecretKeySpec(ByteArray(32) { 1 }, "AES"))
            val settings = SettingsStore(NoteStore(database.notes(), box))
            settings.update { it.copy(name = "小陈") }
            box.rekey(SecretKeySpec(ByteArray(32) { 2 }, "AES"))
            assertEquals(null, settings.current().name)
            settings.update { it.copy(name = "小周") }
            assertEquals("小周", settings.current().name)
        }

    @Test
    fun `同一条提醒只弹一次`() =
        runTest {
            assertTrue(database.notes().markReminded(RemindedRow("m1/CHECK/2026-12-04", 1)) >= 0)
            assertEquals(-1L, database.notes().markReminded(RemindedRow("m1/CHECK/2026-12-04", 2)))
        }
}
