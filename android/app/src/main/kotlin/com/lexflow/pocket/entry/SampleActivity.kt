package com.lexflow.pocket.entry

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.activity.result.contract.ActivityResultContracts.StartActivityForResult
import androidx.core.content.ContextCompat

/**
 * 请用户同意看一眼屏幕，自己没有界面。
 *
 * 每次都要用户在系统的窗口里点同意，应用不能记住这个许可。同意后它马上退出，让原来的视频接着播。
 */
class SampleActivity : ComponentActivity() {
    private val screen =
        registerForActivityResult(StartActivityForResult()) { result ->
            val data = result.data
            if (result.resultCode == RESULT_OK && data != null) ContextCompat.startForegroundService(this, SampleService.intent(this, result.resultCode, data))
            finish()
        }

    /** 不给录音权限也行，那就只看画面、不听声音。 */
    private val sound = registerForActivityResult(RequestPermission()) { askForScreen() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (savedInstanceState != null) return
        val canHear = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
        if (canHear && ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            sound.launch(Manifest.permission.RECORD_AUDIO)
        } else {
            askForScreen()
        }
    }

    private fun askForScreen() = screen.launch((getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager).createScreenCaptureIntent())
}
