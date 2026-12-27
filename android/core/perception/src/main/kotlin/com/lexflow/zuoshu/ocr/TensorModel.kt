package com.lexflow.zuoshu.ocr

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer

/** 一次推理的输出。 */
class Tensor(val shape: LongArray, val data: FloatArray)

/** 单输入单输出的模型。测试里可以换成假的实现。 */
interface TensorModel : AutoCloseable {
    fun run(input: FloatBuffer, shape: LongArray): Tensor

    fun metadata(key: String): String?
}

/** 用 ONNX Runtime 在本机 CPU 上推理。模型从内存加载，不访问网络。 */
class OnnxModel(bytes: ByteArray, threads: Int) : TensorModel {
    private val environment = OrtEnvironment.getEnvironment()
    private val session =
        OrtSession.SessionOptions().use { options ->
            options.setIntraOpNumThreads(threads)
            options.setInterOpNumThreads(1)
            environment.createSession(bytes, options)
        }
    /** 读一张截图的中间结果有几百 MB，每次用完就还给系统，不一直占着。 */
    private val returnMemory = OrtSession.RunOptions().apply { addRunConfigEntry("memory.enable_memory_arena_shrinkage", "cpu:0") }
    private val inputName = session.inputNames.single()
    private val metadata = session.metadata.customMetadata

    override fun run(input: FloatBuffer, shape: LongArray): Tensor =
        OnnxTensor.createTensor(environment, input, shape).use { tensor ->
            session.run(mapOf(inputName to tensor), returnMemory).use { result ->
                val output = result[0] as OnnxTensor
                val buffer = output.floatBuffer
                Tensor(output.info.shape, FloatArray(buffer.remaining()).also(buffer::get))
            }
        }

    override fun metadata(key: String): String? = metadata[key]

    override fun close() {
        session.close()
        returnMemory.close()
    }
}

internal fun directFloats(size: Int): FloatBuffer =
    ByteBuffer.allocateDirect(size * Float.SIZE_BYTES).order(ByteOrder.nativeOrder()).asFloatBuffer()
