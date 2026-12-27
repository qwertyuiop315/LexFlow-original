package com.lexflow.zuoshu

import androidx.work.testing.WorkManagerTestInitHelper
import com.lexflow.zuoshu.platform.storage.ZuoShuDatabase
import java.time.LocalDateTime
import javax.crypto.spec.SecretKeySpec

/** 测试用的应用：真模型、真法规库，只把数据库放在内存里、钥匙写死、时间可以拨。 */
class TestApp : ZuoShuApp() {
    val clock = AdjustableClock(LocalDateTime.of(2026, 12, 1, 20, 15))

    override fun onCreate() {
        WorkManagerTestInitHelper.initializeTestWorkManager(this)
        super.onCreate()
    }

    override val graph: Graph by lazy { Graph(this, clock, ZuoShuDatabase.inMemory(this), SecretKeySpec(ByteArray(32) { 3 }, "AES")) }
}
