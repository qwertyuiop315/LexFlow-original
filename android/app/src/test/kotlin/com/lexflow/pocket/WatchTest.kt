package com.lexflow.pocket

import android.Manifest
import android.app.Activity
import android.app.Notification
import android.app.NotificationManager
import android.content.ContentProvider
import android.content.ContentValues
import android.content.Intent
import android.content.pm.PackageManager
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.provider.MediaStore
import android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions.Companion.EXTRA_PERMISSIONS
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions.Companion.EXTRA_PERMISSION_GRANT_RESULTS
import androidx.test.core.app.ActivityScenario
import androidx.work.testing.TestListenableWorkerBuilder
import com.lexflow.pocket.entry.ScreenshotWatch
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.robolectric.Robolectric
import org.robolectric.Shadows.shadowOf

/** 「替我留意新截图」：只看打开以后新截的图，权限没给全就说清楚，不假装能用。 */
class WatchTest : ScreenTest() {
    private val notifications get() = shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications
    private val settings get() = runBlocking { app.graph.settings.current() }

    @Before
    fun album() {
        Album.screenshots.clear()
        Robolectric.buildContentProvider(Album::class.java).create("media")
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
    }

    @Test
    fun `打开以后截的第一张就会看，之前的不翻`() {
        shadowOf(app).grantPermissions(Manifest.permission.READ_MEDIA_IMAGES)
        take(7, "uncle-new-number")
        ActivityScenario.launch(MainActivity::class.java).use {
            press("隐私与授权")
            tap("替我留意新截图")
            waitFor("开关打开") { settings.watchScreenshots }
        }
        look()
        assertTrue("以前的截图不看", notifications.isEmpty())

        take(8, "friend-saw")
        look()
        assertTrue("普通聊天不打扰", notifications.isEmpty())

        take(9, "uncle-new-number")
        look()
        val notice = notifications.single()
        val title = notice.extras.getCharSequence(Notification.EXTRA_TITLE).toString()
        assertEquals("这段对话像是骗局的套路", title)

        look()
        assertEquals("同一张不看第二遍", 1, notifications.size)
    }

    @Test
    fun `只允许部分照片时不打开，说明原因，再点一次去系统设置`() {
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            press("隐私与授权")
            tap("替我留意新截图")
            shadowOf(app).grantPermissions(Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED)
            scenario.onActivity { page ->
                val asked = shadowOf(page).lastRequestedPermission
                val answers = asked.requestedPermissions.map { if (it == Manifest.permission.READ_MEDIA_IMAGES) PackageManager.PERMISSION_DENIED else PackageManager.PERMISSION_GRANTED }
                val reply = Intent().putExtra(EXTRA_PERMISSIONS, asked.requestedPermissions).putExtra(EXTRA_PERMISSION_GRANT_RESULTS, answers.toIntArray())
                page.activityResultRegistry.dispatchResult(asked.requestCode, Activity.RESULT_OK, reply)
            }
            see("只允许了部分照片")
            assertFalse(settings.watchScreenshots)
            tap("替我留意新截图")
            assertEquals(ACTION_APPLICATION_DETAILS_SETTINGS, shadowOf(app).nextStartedActivity.action)
        }
    }

    private fun take(id: Long, picture: String) {
        Album.screenshots += id
        val uri = Uri.withAppendedPath(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, "$id")
        shadowOf(app.contentResolver).registerInputStreamSupplier(uri) { checkNotNull(javaClass.getResourceAsStream("/journey/$picture.png")) }
    }

    private fun look() = runBlocking { TestListenableWorkerBuilder<ScreenshotWatch>(app).build().doWork() }

    /** 只有截图编号的相册。 */
    class Album : ContentProvider() {
        override fun onCreate() = true

        override fun query(uri: Uri, columns: Array<String>?, where: String?, values: Array<String>?, order: String?): Cursor =
            MatrixCursor(arrayOf(MediaStore.Images.Media._ID)).also { rows ->
                screenshots.filter { it > values!!.first().toLong() }.sortedDescending().forEach { rows.addRow(arrayOf(it)) }
            }

        override fun getType(uri: Uri) = "image/png"

        override fun insert(uri: Uri, values: ContentValues?): Uri? = null

        override fun update(uri: Uri, values: ContentValues?, where: String?, arguments: Array<String>?) = 0

        override fun delete(uri: Uri, where: String?, arguments: Array<String>?) = 0

        companion object {
            val screenshots = mutableListOf<Long>()
        }
    }
}
