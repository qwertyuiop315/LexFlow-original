package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.ByteSource
import com.lexflow.pocket.inspect.Reading
import com.lexflow.pocket.inspect.file.c2pa.Credential
import com.lexflow.pocket.inspect.file.c2pa.CredentialReader
import com.lexflow.pocket.inspect.file.c2pa.TrustLists
import com.lexflow.pocket.inspect.file.container.Bmff
import com.lexflow.pocket.inspect.file.container.Flac
import com.lexflow.pocket.inspect.file.container.Gif
import com.lexflow.pocket.inspect.file.container.Id3
import com.lexflow.pocket.inspect.file.container.Jpeg
import com.lexflow.pocket.inspect.file.container.Png
import com.lexflow.pocket.inspect.file.container.Riff
import com.lexflow.pocket.model.EvidenceCard
import com.lexflow.pocket.model.Verdict
import java.io.IOException
import java.time.Instant

/** 从文件里读到的东西。[format] 为空表示不认识这种格式；宽高为 0、时长为空表示没读到。 */
data class FileReading(
    val format: FileFormat?,
    val width: Int,
    val height: Int,
    val seconds: Double?,
    override val verdict: Verdict?,
    override val cards: List<EvidenceCard>,
) : Reading

/**
 * 读出文件里和「怎么来的」有关的全部记载：国家标准的标识、内容凭证、IPTC 来源类型、
 * 生成工具和相机留下的痕迹。
 *
 * 只读文件本身，不联网，也不看画面。没有内容凭证的文件只读开头和说明部分；
 * 有凭证的要把整个文件过一遍，核对内容有没有改过。
 */
object FileMarks {
    /** 用到的规则和版本，写进鉴别记录，以后可以照着重做一遍。 */
    val ENGINE = listOf("GB 45438-2025 附录 E", "IPTC 数字来源类型 2025.1", "C2PA 2.5，官方信任名单 2026-12-21")

    /** 什么文件都能给，坏的、改过的也只会读不出来，不会抛异常。[original] 表示拿到的是不是原文件。 */
    fun read(source: ByteSource, original: Boolean): FileReading =
        try {
            read(source, original, TrustLists.OFFICIAL, Instant.now())
        } catch (_: RuntimeException) {
            // 送来的文件什么写法都有。万一漏了一种，就说读不通，不能闪退。测试走下面那个，漏了会报出来。
            result(null, Contents().apply { markDamaged() }, null, original)
        }

    internal fun read(source: ByteSource, original: Boolean, trust: TrustLists, now: Instant): FileReading {
        val contents = Contents()
        val metered = Metered(source)
        var format: FileFormat? = null
        contents.attempt {
            format = FileFormat.of(metered.read(0, minOf(FileFormat.HEAD.toLong(), metered.size).toInt()))
            format = format?.let { walk(metered, it, contents) }
        }
        val credential =
            try {
                format?.let { CredentialReader(metered, it, contents, trust, now).read() }
            } catch (_: IOException) {
                contents.markDamaged()
                null
            }
        return result(format, contents, credential, original)
    }

    private fun result(format: FileFormat?, contents: Contents, credential: Credential?, original: Boolean): FileReading {
        val findings = Findings(contents, credential)
        return FileReading(format, contents.width, contents.height, contents.seconds, findings.verdict, FileCards(findings, format, original).all())
    }

    /** 返回真正的格式：FLAC 带内容凭证时前面会多一个 ID3 标签，看开头像 MP3，跳过标签才知道。 */
    private fun walk(source: ByteSource, format: FileFormat, into: Contents): FileFormat {
        when (format) {
            FileFormat.JPEG -> Jpeg.read(source, into)
            FileFormat.PNG -> Png.read(source, into)
            FileFormat.GIF -> Gif.read(source, into)
            FileFormat.WEBP, FileFormat.WAV, FileFormat.AVI -> Riff(source, into).read()
            FileFormat.HEIF, FileFormat.AVIF, FileFormat.MP4, FileFormat.MOV, FileFormat.M4A -> Bmff(source, into).read()
            FileFormat.FLAC -> Flac.read(source, 0, into)
            FileFormat.MP3 -> {
                val audio = Id3.read(source, 0, into)
                if (audio + 4 <= source.size && FileFormat.of(source.read(audio, 4)) == FileFormat.FLAC) {
                    Flac.read(source, audio, into)
                    return FileFormat.FLAC
                }
            }
        }
        return format
    }
}
