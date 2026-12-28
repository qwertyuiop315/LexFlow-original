package com.lexflow.pocket

import androidx.work.testing.WorkManagerTestInitHelper
import com.lexflow.pocket.platform.storage.KeyLostException
import com.lexflow.pocket.platform.storage.KeySource
import com.lexflow.pocket.platform.storage.PocketDatabase
import java.time.LocalDateTime
import javax.crypto.SecretKey
import javax.crypto.spec.SecretKeySpec

/** 测试用的应用：真模型、真法规库，只把数据库放在内存里、钥匙写死、时间可以拨。 */
open class TestApp : PocketApp() {
    val clock = AdjustableClock(LocalDateTime.of(2026, 12, 1, 20, 15))

    override fun onCreate() {
        WorkManagerTestInitHelper.initializeTestWorkManager(this)
        super.onCreate()
    }

    override val graph: Graph by lazy { Graph(this, clock, PocketDatabase.inMemory(this), keys) }

    public override val keys = CountedKeys()

    /** 系统密钥库在电脑上用不了，换成写死的钥匙，并记下换过几次。 */
    class CountedKeys : KeySource {
        var renewed = 0
            private set

        var broken = false

        override fun load(): SecretKey {
            if (broken) throw KeyLostException(IllegalStateException("测试"))
            return SecretKeySpec(ByteArray(32) { renewed.toByte() }, "AES")
        }

        override fun renew(): SecretKey {
            broken = false
            renewed++
            return load()
        }
    }
}
