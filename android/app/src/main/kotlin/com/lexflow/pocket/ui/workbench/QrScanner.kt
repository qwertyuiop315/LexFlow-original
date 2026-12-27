package com.lexflow.pocket.ui.workbench

import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.view.CameraController
import androidx.camera.view.LifecycleCameraController
import androidx.camera.view.PreviewView
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.zxing.BinaryBitmap
import com.google.zxing.LuminanceSource
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import com.lexflow.pocket.desk.remaining
import com.lexflow.pocket.image.RgbImage
import java.util.concurrent.Executors

/** 从一张图里读二维码，没有就返回空。画面只在内存里看一眼，不保存。 */
object QrCodes {
    fun read(image: RgbImage): String? = read(RGBLuminanceSource(image.width, image.height, image.pixels))

    fun read(source: LuminanceSource): String? =
        try {
            QRCodeReader().decode(BinaryBitmap(HybridBinarizer(source))).text
        } catch (_: ReaderException) {
            null
        }
}

private class QrAnalyzer(private val onFound: (String) -> Unit) : ImageAnalysis.Analyzer {
    override fun analyze(frame: ImageProxy) =
        frame.use {
            val plane = it.planes[0]
            val light = ByteArray(plane.buffer.remaining()).also(plane.buffer::get)
            QrCodes.read(PlanarYUVLuminanceSource(light, plane.rowStride, it.height, 0, 0, it.width, it.height, false))?.let(onFound) ?: Unit
        }
}

/** 相机取景框。页面离开时马上关掉相机。 */
@Composable
fun QrScanner(modifier: Modifier = Modifier, onFound: (String) -> Unit) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val controller = remember { LifecycleCameraController(context) }
    DisposableEffect(owner) {
        val worker = Executors.newSingleThreadExecutor()
        controller.setEnabledUseCases(CameraController.IMAGE_ANALYSIS)
        controller.setImageAnalysisAnalyzer(worker, QrAnalyzer { text -> ContextCompat.getMainExecutor(context).execute { onFound(text) } })
        controller.bindToLifecycle(owner)
        onDispose {
            controller.unbind()
            worker.shutdown()
        }
    }
    AndroidView({ PreviewView(it).apply { this.controller = controller } }, modifier)
}
