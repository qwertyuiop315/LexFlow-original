package com.lexflow.pocket.inspect.file.c2pa

import java.security.MessageDigest

/** 核对的结果。做不了的核对要如实说没做，不能算对，也不能算错。 */
internal enum class State(val label: String) { MATCH("对得上"), MISMATCH("对不上"), UNCHECKED("没有核对") }

/** 一项核对。[note] 说明对不上或没核对的原因。 */
internal data class Check(val state: State, val note: String = "") {
    companion object {
        val MATCH = Check(State.MATCH)

        fun mismatch(note: String) = Check(State.MISMATCH, note)

        fun unchecked(note: String) = Check(State.UNCHECKED, note)

        fun unknownHash(name: String?) = unchecked(if (name == null) "没有写明用的哪种哈希算法" else "用的是不认识的哈希算法 $name")

        fun of(expected: ByteArray?, actual: ByteArray, note: String): Check = if (expected != null && expected.contentEquals(actual)) MATCH else mismatch(note)
    }
}

/** 规范 13.1 只允许这三种哈希算法。 */
internal fun digestOf(name: String?): MessageDigest? =
    when (name) {
        "sha256" -> MessageDigest.getInstance("SHA-256")
        "sha384" -> MessageDigest.getInstance("SHA-384")
        "sha512" -> MessageDigest.getInstance("SHA-512")
        else -> null
    }
