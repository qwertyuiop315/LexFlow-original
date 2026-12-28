package com.lexflow.pocket.platform.storage

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/** 用 AES-256-GCM 加密内容。[purpose] 一起参与校验，密文挪到别的地方就打不开。 */
class SecretBox(@Volatile private var key: SecretKey) {
    /** 换一把钥匙，之前加密的内容都打不开了。 */
    fun rekey(fresh: SecretKey) {
        key = fresh
    }

    fun seal(plain: ByteArray, purpose: String): ByteArray {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, key)
        cipher.updateAAD(purpose.toByteArray())
        return cipher.iv + cipher.doFinal(plain)
    }

    fun open(sealed: ByteArray, purpose: String): ByteArray {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(TAG_BITS, sealed, 0, NONCE_BYTES))
        cipher.updateAAD(purpose.toByteArray())
        return cipher.doFinal(sealed, NONCE_BYTES, sealed.size - NONCE_BYTES)
    }

    private companion object {
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val TAG_BITS = 128
        const val NONCE_BYTES = 12
    }
}

/** 数据钥匙从哪里来。测试时换成写死的。 */
interface KeySource {
    fun load(): SecretKey

    /** 旧钥匙作废，换一把新的。 */
    fun renew(): SecretKey
}

/**
 * 本机的数据钥匙。
 *
 * 数据用一把随机钥匙加密，这把钥匙再由系统密钥库里的主钥匙加密后存盘。
 * 主钥匙只在安全硬件里使用，应用也读不出来，所以拷走文件没有用。
 */
class DeviceKey(context: Context) : KeySource {
    private val file = File(context.noBackupFilesDir, "data.key")

    override fun load(): SecretKey {
        val master = SecretBox(master())
        if (file.exists()) return SecretKeySpec(master.open(file.readBytes(), PURPOSE), "AES")
        val fresh = ByteArray(KEY_BYTES).also(SecureRandom()::nextBytes)
        file.writeBytes(master.seal(fresh, PURPOSE))
        return SecretKeySpec(fresh, "AES")
    }

    /** 主钥匙也一起换掉。闪存里删过的旧文件就算被恢复出来，也再没有钥匙能打开。 */
    override fun renew(): SecretKey {
        file.delete()
        KeyStore.getInstance(STORE).apply { load(null) }.deleteEntry(ALIAS)
        return load()
    }

    private fun master(): SecretKey {
        val store = KeyStore.getInstance(STORE).apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val spec =
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(KEY_BYTES * Byte.SIZE_BITS)
                .build()
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE).run {
            init(spec)
            generateKey()
        }
    }

    private companion object {
        const val STORE = "AndroidKeyStore"
        const val ALIAS = "lexflow-master"
        const val PURPOSE = "data-key"
        const val KEY_BYTES = 32
    }
}
