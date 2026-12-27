package com.lexflow.pocket.platform

import android.content.Context
import com.lexflow.pocket.matter.LogChain
import com.lexflow.pocket.matter.MatterEvent
import com.lexflow.pocket.matter.Promise
import com.lexflow.pocket.model.Money
import com.lexflow.pocket.model.Speaker
import com.lexflow.pocket.platform.storage.EvidenceFiles
import com.lexflow.pocket.platform.storage.MatterStore
import com.lexflow.pocket.platform.storage.NoteStore
import com.lexflow.pocket.platform.storage.RemindedRow
import com.lexflow.pocket.platform.storage.SecretBox
import com.lexflow.pocket.platform.storage.SettingsStore
import com.lexflow.pocket.platform.storage.PocketDatabase
import java.time.Instant
import java.time.LocalDate
import javax.crypto.AEADBadTagException
import javax.crypto.spec.SecretKeySpec
import kotlinx.coroutines.test.runTest
import org.junit.After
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
    private var now = Instant.ofEpochMilli(1_800_000_000_000)
    private val store = MatterStore(database.records(), box) { now.also { now = now.plusSeconds(1) } }

    private val opened = MatterEvent.Opened("押金", "房东李姐", "rent-deposit")
    private val promised =
        MatterEvent.PromiseRecorded(Promise("p1", Speaker.OTHER, "退押金", Money.yuan(2800), LocalDate.of(2026, 12, 4), quote = "周五前把2800押金退你"))

    @After
    fun close() = database.close()

    @Test
    fun `写进去的事能还原，数据库里看不到明文`() =
        runTest {
            val id = store.create(opened, promised)
            store.append(id, MatterEvent.PursuitStarted)
            val matter = store.all().single()
            assertEquals("房东李姐", matter.counterpart)
            assertTrue(matter.pursuing)
            assertEquals(listOf(1, 2, 3), store.history(id).map { it.sequence })
            assertNull(store.firstBroken(id))
            val raw = database.records().of(id).joinToString { String(it.payload) }
            assertFalse("数据库里不应出现原文", "押金" in raw || "李姐" in raw)
            store.delete(id)
            assertTrue(store.all().isEmpty())
        }

    @Test
    fun `记录被替换后打不开`() =
        runTest {
            val id = store.create(opened, promised)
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
        val shared = files.expose("证据/1:原图.png", byteArrayOf(1, 2))
        assertEquals("证据_1_原图.png", shared.name)
        files.clearExposed()
        assertFalse(shared.exists())
    }

    @Test
    fun `会主动运行和联网的功能默认都关着`() =
        runTest {
            val settings = SettingsStore(NoteStore(database.notes(), box))
            val initial = settings.current()
            assertFalse(initial.watchScreenshots || initial.watchNotifications || initial.cloudAssist)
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
            assertTrue(database.notes().markReminded(RemindedRow("m1/DUE/2026-12-04", 1)) >= 0)
            assertEquals(-1L, database.notes().markReminded(RemindedRow("m1/DUE/2026-12-04", 2)))
        }
}
