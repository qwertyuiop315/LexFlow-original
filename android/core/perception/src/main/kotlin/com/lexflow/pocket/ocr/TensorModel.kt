package com.lexflow.pocket.ocr

import ai.onnxruntime.OnnxJavaType
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.nio.LongBuffer

/** 一次推理的输入或输出。 */
class Tensor(val shape: LongArray, val data: FloatArray)

/** 在本机推理的模型。测试里可以换成假的实现。 */
interface TensorModel : AutoCloseable {
    /** 单输入单输出的模型。 */
    fun run(input: FloatBuffer, shape: LongArray): Tensor

    /** 有几个输入或输出的模型：输入按名字给，输出按模型里的顺序返回。 */
    fun run(inputs: Map<String, Tensor>): List<Tensor>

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
    private val declared = session.inputInfo
    private val metadata = session.metadata.customMetadata

    override fun run(input: FloatBuffer, shape: LongArray): Tensor =
        OnnxTensor.createTensor(environment, input, shape).use { infer(mapOf(declared.keys.single() to it)).single() }

    override fun run(inputs: Map<String, Tensor>): List<Tensor> {
        val tensors = inputs.mapValues { (name, value) -> tensorOf(name, value) }
        try {
            return infer(tensors)
        } finally {
            tensors.values.forEach(OnnxTensor::close)
        }
    }

    private fun infer(tensors: Map<String, OnnxTensor>): List<Tensor> =
        session.run(tensors, returnMemory).use { result ->
            result.map { (_, value) ->
                val output = value as OnnxTensor
                val buffer = output.floatBuffer
                Tensor(output.info.shape, FloatArray(buffer.remaining()).also(buffer::get))
            }
        }

    /** 模型要整数的输入（如采样率），在这里转。 */
    private fun tensorOf(name: String, value: Tensor): OnnxTensor =
        if ((declared.getValue(name).info as TensorInfo).type == OnnxJavaType.INT64) {
            OnnxTensor.createTensor(environment, LongBuffer.wrap(LongArray(value.data.size) { value.data[it].toLong() }), value.shape)
        } else {
            OnnxTensor.createTensor(environment, FloatBuffer.wrap(value.data), value.shape)
        }

    override fun metadata(key: String): String? = metadata[key]

    override fun close() {
        session.close()
        returnMemory.close()
    }
}

/** 直接内存里的浮点数组，交给推理引擎时不用再拷一遍。 */
fun directFloats(size: Int): FloatBuffer =
    ByteBuffer.allocateDirect(size * Float.SIZE_BYTES).order(ByteOrder.nativeOrder()).asFloatBuffer()
