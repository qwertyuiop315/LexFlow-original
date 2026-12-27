package com.lexflow.pocket.platform.reading

import android.content.Context
import android.media.AudioFormat
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import com.lexflow.pocket.inspect.model.Recorder
import com.lexflow.pocket.inspect.model.Recording
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.sqrt

/** 把录音或视频里的声音解出来，用系统自带的解码器。 */
object Sounds {
    /** 每次等解码器多久，单位微秒。 */
    private const val WAIT = 10_000L

    /** 等这么多次还没有动静，就当它卡住了，大约 10 秒。 */
    private const val PATIENCE = 1000
    private const val UNREADABLE = "手机读不了这种声音格式。聊天软件的语音常是专门的格式，可以放出来再录一遍"

    /** 解成 16 kHz 单声道，太长的只取前面几分钟。视频里没有声音轨返回空。 */
    fun decode(context: Context, uri: Uri): Recording? =
        openFile(context.contentResolver, uri).use { file ->
            val tracks = MediaExtractor()
            try {
                tracks.setDataSource(file.fileDescriptor, file.startOffset, file.length)
                val formats = (0 until tracks.trackCount).map(tracks::getTrackFormat)
                val sound = formats.indexOfFirst { it.getString(MediaFormat.KEY_MIME).orEmpty().startsWith("audio/") }
                if (sound < 0) return null
                tracks.selectTrack(sound)
                decode(tracks, formats[sound])
            } catch (e: IOException) {
                throw UnreadableMedia(UNREADABLE, e)
            } catch (e: RuntimeException) {
                // 文件坏了时，解码器抛的异常种类很多，都是 RuntimeException。
                throw UnreadableMedia(UNREADABLE, e)
            } finally {
                tracks.release()
            }
        }

    private fun decode(track: MediaExtractor, format: MediaFormat): Recording {
        val decoder = MediaCodec.createDecoderByType(checkNotNull(format.getString(MediaFormat.KEY_MIME)))
        try {
            decoder.configure(format, null, null, 0)
            decoder.start()
            return listen(track, decoder)
        } finally {
            decoder.release()
        }
    }

    private fun listen(track: MediaExtractor, decoder: MediaCodec): Recording {
        val info = MediaCodec.BufferInfo()
        var recorder: Recorder? = null
        var fed = false
        var idle = 0
        while (idle < PATIENCE) {
            fed = fed || feed(track, decoder)
            val at = decoder.dequeueOutputBuffer(info, WAIT)
            if (at < 0) {
                idle++
                continue
            }
            idle = 0
            // 采样率以解出来的为准：有的 AAC 文件头里写的只有实际的一半。
            val format = decoder.getOutputFormat(at)
            val current = recorder ?: Recorder(format.getInteger(MediaFormat.KEY_SAMPLE_RATE)).also { recorder = it }
            mix(checkNotNull(decoder.getOutputBuffer(at)), format, current)
            decoder.releaseOutputBuffer(at, false)
            if (current.full) return current.finish(whole = false)
            if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) return current.finish(whole = true)
        }
        error("解码器没有动静")
    }

    /** 喂给解码器一小段，返回是不是已经喂完。 */
    private fun feed(track: MediaExtractor, decoder: MediaCodec): Boolean {
        val at = decoder.dequeueInputBuffer(WAIT)
        if (at < 0) return false
        val size = track.readSampleData(checkNotNull(decoder.getInputBuffer(at)), 0)
        if (size < 0) {
            decoder.queueInputBuffer(at, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
            return true
        }
        decoder.queueInputBuffer(at, 0, size, track.sampleTime, 0)
        track.advance()
        return false
    }

    /** 几个声道合成一个。除以根号声道数，和电脑端用的 ffmpeg 一样响。 */
    private fun mix(sound: ByteBuffer, format: MediaFormat, recorder: Recorder) {
        val levels = levels(sound.order(ByteOrder.nativeOrder()), format)
        val channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
        val scale = 1 / sqrt(channels.toFloat())
        for (start in 0..levels.size - channels step channels) {
            var sum = 0f
            for (channel in 0 until channels) sum += levels[start + channel]
            recorder.add(sum * scale)
        }
    }

    private fun levels(sound: ByteBuffer, format: MediaFormat): FloatArray {
        val encoding = if (format.containsKey(MediaFormat.KEY_PCM_ENCODING)) format.getInteger(MediaFormat.KEY_PCM_ENCODING) else AudioFormat.ENCODING_PCM_16BIT
        return when (encoding) {
            AudioFormat.ENCODING_PCM_16BIT -> sound.asShortBuffer().let { pcm -> FloatArray(pcm.remaining()) { pcm.get() / 32_768f } }
            AudioFormat.ENCODING_PCM_FLOAT -> sound.asFloatBuffer().let { pcm -> FloatArray(pcm.remaining()).also(pcm::get) }
            else -> error("没见过的采样格式 $encoding")
        }
    }
}
