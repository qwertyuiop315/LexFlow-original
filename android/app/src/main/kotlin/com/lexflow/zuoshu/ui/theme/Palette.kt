package com.lexflow.zuoshu.ui.theme

import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

/** 一种状态的三个颜色：醒目色、浅底色、浅底上的文字色。 */
@Immutable
data class Tone(val strong: Color, val soft: Color, val text: Color)

/**
 * 全部颜色。
 *
 * 颜色只用来表示状态：蓝是已经确认，黄是等你确认，红是需要处理，灰是没有内容。
 * 和电脑端用的是同一套。
 */
@Immutable
data class Palette(
    val background: Color,
    val card: Color,
    val sunk: Color,
    val line: Color,
    val ink: Color,
    val inkSoft: Color,
    val inkFaint: Color,
    val note: Color,
    val onNote: Color,
    val confirmed: Tone,
    val pending: Tone,
    val urgent: Tone,
    val idle: Tone,
    val dark: Boolean,
)

internal val LightPalette =
    Palette(
        background = Color(0xFFF8F9FB),
        card = Color(0xFFFFFFFF),
        sunk = Color(0xFFF3F4F7),
        line = Color(0xFFE6E8EE),
        ink = Color(0xFF0F1014),
        inkSoft = Color(0xFF555A66),
        inkFaint = Color(0xFF6B707C),
        note = Color(0xFFFFE27A),
        onNote = Color(0xFF2B2100),
        confirmed = Tone(Color(0xFF2140FF), Color(0xFFEBEFFF), Color(0xFF1A33CC)),
        pending = Tone(Color(0xFFFFCE3A), Color(0xFFFFF5D8), Color(0xFF7A5200)),
        urgent = Tone(Color(0xFFFF4A1C), Color(0xFFFFECE7), Color(0xFFB92B06)),
        idle = Tone(Color(0xFFC4C9D3), Color(0xFFF3F4F7), Color(0xFF555A66)),
        dark = false,
    )

internal val DarkPalette =
    Palette(
        background = Color(0xFF101116),
        card = Color(0xFF1A1C23),
        sunk = Color(0xFF23262F),
        line = Color(0xFF2D313C),
        ink = Color(0xFFF1F2F6),
        inkSoft = Color(0xFFB4B9C6),
        inkFaint = Color(0xFF9399A7),
        note = Color(0xFFE9C95B),
        onNote = Color(0xFF2B2100),
        confirmed = Tone(Color(0xFF8C9DFF), Color(0xFF232A4D), Color(0xFFB9C4FF)),
        pending = Tone(Color(0xFFFFCE3A), Color(0xFF3A3115), Color(0xFFFFDF85)),
        urgent = Tone(Color(0xFFFF7A57), Color(0xFF43231A), Color(0xFFFFB39E)),
        idle = Tone(Color(0xFF565C6B), Color(0xFF23262F), Color(0xFFB4B9C6)),
        dark = true,
    )

internal val LocalPalette = staticCompositionLocalOf { LightPalette }
