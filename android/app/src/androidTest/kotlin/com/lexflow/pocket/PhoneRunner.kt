package com.lexflow.pocket

import android.app.Application
import android.content.Context
import androidx.test.runner.AndroidJUnitRunner
import java.time.LocalDateTime

/** 手机上的测试只换掉时钟，其余全是真的：数据库落盘，钥匙进系统密钥库，识别用手机的处理器。 */
class PhoneApp : PocketApp() {
    val clock = AdjustableClock(LocalDateTime.of(2026, 12, 1, 20, 15))

    override val graph: Graph by lazy { Graph(this, clock, keys = keys) }
}

class PhoneRunner : AndroidJUnitRunner() {
    override fun newApplication(loader: ClassLoader, name: String, context: Context): Application = super.newApplication(loader, PhoneApp::class.java.name, context)
}
