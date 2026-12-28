package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.model.Media

/** 认得出的格式。只看文件开头，不信扩展名：改个后缀不该让标识读不出来。 */
enum class FileFormat(val label: String, val media: Media, val mime: String) {
    JPEG("JPEG", Media.IMAGE, "image/jpeg"),
    PNG("PNG", Media.IMAGE, "image/png"),
    GIF("GIF", Media.IMAGE, "image/gif"),
    WEBP("WebP", Media.IMAGE, "image/webp"),
    HEIF("HEIF", Media.IMAGE, "image/heif"),
    AVIF("AVIF", Media.IMAGE, "image/avif"),
    MP4("MP4", Media.VIDEO, "video/mp4"),
    MOV("MOV", Media.VIDEO, "video/quicktime"),
    AVI("AVI", Media.VIDEO, "video/x-msvideo"),
    M4A("M4A", Media.AUDIO, "audio/mp4"),
    MP3("MP3", Media.AUDIO, "audio/mpeg"),
    WAV("WAV", Media.AUDIO, "audio/wav"),
    FLAC("FLAC", Media.AUDIO, "audio/flac"),
    ;

    companion object {
        /** 认格式要看的字节数。 */
        const val HEAD = 16

        private val HEIF_BRANDS = setOf("heic", "heix", "heim", "heis", "hevc", "hevx", "mif1", "msf1")

        fun of(head: ByteArray): FileFormat? {
            val text = String(head, Charsets.ISO_8859_1).padEnd(HEAD, '\u0000')
            return when {
                text.startsWith("\u00FF\u00D8\u00FF") -> JPEG
                text.startsWith("\u0089PNG\r\n\u001A\n") -> PNG
                text.startsWith("GIF8") -> GIF
                text.startsWith("RIFF") -> riff(text.substring(8, 12))
                text.startsWith("fLaC") -> FLAC
                text.startsWith("ID3") || mpegAudio(text) -> MP3
                text.substring(4, 8) == "ftyp" -> bmff(text.substring(8, 12))
                // 老的 QuickTime 文件没有 ftyp，直接从这几种盒子开始。
                text.substring(4, 8) in setOf("moov", "mdat", "wide") -> MOV
                else -> null
            }
        }

        private fun riff(kind: String): FileFormat? =
            when (kind) {
                "WEBP" -> WEBP
                "WAVE" -> WAV
                "AVI " -> AVI
                else -> null
            }

        private fun bmff(brand: String): FileFormat =
            when (brand) {
                in HEIF_BRANDS -> HEIF
                "avif", "avis" -> AVIF
                "qt  " -> MOV
                "M4A ", "M4B " -> M4A
                else -> MP4
            }

        /** 没有标签的 MP3 直接从音频帧开始：11 位全 1，接着的层号不为 0（为 0 的是 AAC）。 */
        private fun mpegAudio(text: String): Boolean = text[0].code == 0xFF && text[1].code and 0xE0 == 0xE0 && text[1].code and 0x06 != 0
    }
}
