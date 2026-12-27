package com.lexflow.pocket.model

import java.math.BigDecimal
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import kotlinx.serialization.KSerializer
import kotlinx.serialization.Serializable
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.PrimitiveSerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder

/** 金额，内部按分保存，避免小数误差。 */
@Serializable
@JvmInline
value class Money(val cents: Long) : Comparable<Money> {
    override fun compareTo(other: Money): Int = cents.compareTo(other.cents)

    operator fun minus(other: Money): Money = Money(cents - other.cents)

    operator fun plus(other: Money): Money = Money(cents + other.cents)

    /** 给人看的写法：整数不带小数，如「2800 元」「99.5 元」。 */
    override fun toString(): String =
        BigDecimal.valueOf(cents, 2).stripTrailingZeros().toPlainString() + " 元"

    companion object {
        val ZERO = Money(0)

        fun yuan(value: Long): Money = Money(value * 100)

        fun yuan(value: BigDecimal): Money = Money(value.movePointRight(2).longValueExact())
    }
}

/** 一段文字的位置，左闭右开。 */
@Serializable
data class TextSpan(val start: Int, val end: Int) {
    init {
        require(start in 0..end) { "文字位置无效：$start..$end" }
    }

    fun overlaps(other: TextSpan): Boolean = start < other.end && other.start < end
}

/** 图片上的矩形区域，单位是原图像素。 */
@Serializable
data class Box(val left: Int, val top: Int, val right: Int, val bottom: Int) {
    val width: Int get() = right - left
    val height: Int get() = bottom - top
    val centerX: Int get() = (left + right) / 2
    val centerY: Int get() = (top + bottom) / 2

    fun union(other: Box): Box =
        Box(
            minOf(left, other.left),
            minOf(top, other.top),
            maxOf(right, other.right),
            maxOf(bottom, other.bottom),
        )

    companion object {
        fun around(boxes: Iterable<Box>): Box = boxes.reduce(Box::union)
    }
}

object LocalDateSerializer : KSerializer<LocalDate> {
    override val descriptor = PrimitiveSerialDescriptor("LocalDate", PrimitiveKind.STRING)

    override fun serialize(encoder: Encoder, value: LocalDate) = encoder.encodeString(value.toString())

    override fun deserialize(decoder: Decoder): LocalDate = LocalDate.parse(decoder.decodeString())
}

object LocalDateTimeSerializer : KSerializer<LocalDateTime> {
    override val descriptor = PrimitiveSerialDescriptor("LocalDateTime", PrimitiveKind.STRING)

    override fun serialize(encoder: Encoder, value: LocalDateTime) = encoder.encodeString(value.toString())

    override fun deserialize(decoder: Decoder): LocalDateTime = LocalDateTime.parse(decoder.decodeString())
}

object InstantSerializer : KSerializer<Instant> {
    override val descriptor = PrimitiveSerialDescriptor("Instant", PrimitiveKind.LONG)

    override fun serialize(encoder: Encoder, value: Instant) = encoder.encodeLong(value.toEpochMilli())

    override fun deserialize(decoder: Decoder): Instant = Instant.ofEpochMilli(decoder.decodeLong())
}

typealias Day = @Serializable(LocalDateSerializer::class) LocalDate
typealias Moment = @Serializable(LocalDateTimeSerializer::class) LocalDateTime
typealias Timestamp = @Serializable(InstantSerializer::class) Instant
