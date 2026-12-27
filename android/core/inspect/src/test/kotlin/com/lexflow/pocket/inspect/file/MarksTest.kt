package com.lexflow.pocket.inspect.file

import com.lexflow.pocket.inspect.file.Samples.IPTC_SPACE
import com.lexflow.pocket.inspect.file.Samples.mdta
import com.lexflow.pocket.inspect.file.Samples.read
import com.lexflow.pocket.inspect.file.Samples.tEXt
import com.lexflow.pocket.inspect.file.Samples.xmp
import com.lexflow.pocket.model.Verdict
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MarksTest {
    private fun aigc(value: String) = read(Samples.png(tEXt("AIGC", value)))

    private fun sourceType(value: String) = read(Samples.jpeg(Samples.xmpSegment(xmp("<Iptc4xmpExt:DigitalSourceType>$value</Iptc4xmpExt:DigitalSourceType>", IPTC_SPACE))))

    @Test
    fun `国家标准写「属于」算写明，「可能」和「疑似」只算线索`() {
        assertEquals(Verdict.DECLARED, aigc("""{"Label":"1"}""").verdict)
        for ((code, word) in listOf("2" to "可能", "3" to "疑似")) {
            val reading = aigc("""{"Label":"$code"}""")
            assertEquals(Verdict.CLUES, reading.verdict)
            assertTrue(reading.card("aigc-label").observation.contains("写着${word}人工智能生成合成内容"))
        }
    }

    @Test
    fun `标识的几种不规矩写法都认得`() {
        val plain = """{"Label":"1","ContentProducer":"测试"}"""
        val quoted = plain.replace("\"", "\\\"")
        for (value in listOf(plain, """{"AIGC":$plain}""", """{"AIGC":"$quoted"}""", "\"$quoted\"", plain.replace("\"", "&quot;"), """{"Label":1,"ContentProducer":"测试"}""", "{\n \"Label\": \"1\",\n \"ContentProducer\": \"测试\"}")) {
            val card = aigc(value).card("aigc-label")
            assertEquals(value, listOf("写在：PNG tEXt", "标签 Label：1（属于）", "生成方 ContentProducer：测试"), card.details)
        }
    }

    @Test
    fun `性质一项不是标准里的值，就照原样写出来，只当线索`() {
        val reading = aigc("""{"Label":"value1"}""")
        assertEquals(Verdict.CLUES, reading.verdict)
        assertTrue(reading.card("aigc-label").observation.contains("写的是「value1」，标准里没有这个值"))
        assertEquals(Verdict.CLUES, aigc("读不懂的内容").verdict)
    }

    @Test
    fun `编码里的个人编号要隐去，单位编号告诉用户去哪里查`() {
        val person = aigc("""{"Label":"1","ContentProducer":"002111010519491231002X10832"}""").card("aigc-label").details.joinToString()
        assertFalse(person.contains("11010519491231002X"))
        assertTrue(person.contains("个人编号，已隐去"))
        val company = aigc("""{"Label":"1","ContentProducer":"001191350100M000100Y4300000"}""").card("aigc-label").details.last()
        assertEquals("91350100M000100Y43 是统一社会信用代码，可以到国家企业信用信息公示系统查是哪家单位", company)
    }

    @Test
    fun `IPTC 来源类型只有写明用了 AI 的才算写明`() {
        val space = "http://cv.iptc.org/newscodes/digitalsourcetype/"
        for (value in listOf("${space}trainedAlgorithmicMedia", "https${space.drop(4)}compositeWithTrainedAlgorithmicMedia", "compositeSynthetic")) assertEquals(value, Verdict.DECLARED, sourceType(value).verdict)
        for (value in listOf("digitalCapture", "algorithmicMedia", "composite", "humanEdits", "没有这个值")) {
            assertNull(value, sourceType(space + value).verdict)
            assertTrue(sourceType(space + value).cards.any { it.id == "source-type" })
        }
    }

    @Test
    fun `生成工具写进文件的记录只算线索`() {
        val webui = "一只猫\nNegative prompt: blurry\nSteps: 20, Sampler: Euler a, CFG scale: 7, Seed: 1, Size: 512x512, Model hash: 6ce0161689"
        val job = "一只猫 --ar 16:9 --v 7 Job ID: 0123abcd-4567-89ef-0123-456789abcdef"
        val samples =
            listOf(
                "Stable Diffusion" to Samples.png(tEXt("parameters", webui)),
                "Stable Diffusion" to Samples.jpeg(Samples.exifSegment(0x9286 to "UNICODE\u0000".toByteArray() + webui.toByteArray(Charsets.UTF_16BE))),
                "ComfyUI" to Samples.png(tEXt("prompt", """{"3": {"class_type": "KSampler", "inputs": {}}}""")),
                "ComfyUI" to Samples.mp4(Samples.box("udta", mdta("workflow" to """{"last_node_id": 9, "nodes": []}"""))),
                "NovelAI" to Samples.png(tEXt("Software", "NovelAI")),
                "InvokeAI" to Samples.png(tEXt("invokeai_metadata", "{}")),
                "InvokeAI" to Samples.png(tEXt("sd-metadata", """{"model": "stable diffusion", "app_id": "invoke-ai/InvokeAI"}""")),
                "SwarmUI" to Samples.png(tEXt("parameters", """{"sui_image_params": {"steps": 20}}""")),
                "Fooocus" to Samples.png(tEXt("fooocus_scheme", "fooocus")),
                "Easy Diffusion" to Samples.png(tEXt("use_stable_diffusion_model", "sd-v1-5")),
                "Easy Diffusion" to Samples.jpeg(Samples.exifSegment(0x9286 to """{"prompt": "一只猫", "use_stable_diffusion_model": "sd-v1-5"}""".toByteArray())),
                "Stable Diffusion" to Samples.png(tEXt("Software", "Stable Diffusion XL 7BCCAA2C")),
                "Draw Things" to Samples.png(Samples.iTXt("XML:com.adobe.xmp", xmp("<xmp:CreatorTool>Draw Things</xmp:CreatorTool>", "xmlns:xmp=\"http://ns.adobe.com/xap/1.0/\""))),
                "Midjourney" to Samples.png(tEXt("Description", job)),
                "Google AI" to Samples.png(Samples.iTXt("XML:com.adobe.xmp", xmp("<photoshop:Credit>Made with Google AI</photoshop:Credit>", "xmlns:photoshop=\"http://ns.adobe.com/photoshop/1.0/\""))),
                "Ideogram" to Samples.jpeg(Samples.exifSegment(0x010F to "Ideogram AI")),
                "Suno" to Samples.mp3(Samples.frame("COMM", byteArrayOf(3) + "eng\u0000made with suno; created=2026-03-11".toByteArray())),
            )
        for ((tool, file) in samples) {
            val reading = read(file)
            assertEquals(tool, Verdict.CLUES, reading.verdict)
            assertEquals("文件里留着 $tool 的记录。", reading.card("generator-trace").observation)
        }
    }

    @Test
    fun `修图、剪辑软件的名字不算 AI 痕迹`() {
        for (software in listOf("Adobe Photoshop 25.0", "美图秀秀", "GIMP 3.0.6", "剪映", "Lavf60.16.100", "Stable Channel Editor")) {
            for (file in listOf(Samples.jpeg(Samples.exifSegment(0x0131 to software)), Samples.mp4(Samples.box("udta", mdta("encoder" to software))))) {
                val reading = read(file)
                assertNull(software, reading.verdict)
                assertEquals("文件里写着处理过它的软件：$software。", reading.card("software-trace").observation)
                assertTrue(reading.cards.any { it.id == "no-mark" })
            }
        }
    }

    @Test
    fun `正文里提到这些工具和词语，不算工具自己留下的记录`() {
        for (text in listOf("Steps: 三步学会摄影", "转发自 NovelAI 讨论区", "Job ID: 12345", "用 ComfyUI 做的教程", "Label the photo")) {
            assertNull(text, read(Samples.png(tEXt("Comment", text))).verdict)
        }
    }

    @Test
    fun `拍摄记录只算弱线索，拍摄地点只说有，不显示坐标`() {
        val photo = Samples.exif(0x010F to "测试厂商", 0x0110 to "T-1", 0x829A to 1, 0x8825 to 8)
        val reading = read(Samples.jpeg(Samples.segment(0xE1, "Exif\u0000\u0000".toByteArray() + photo)))
        assertNull(reading.verdict)
        val card = reading.card("camera-trace")
        assertEquals("文件里有拍摄记录，设备写的是 测试厂商 T-1。", card.observation)
        assertTrue(card.details.last().contains("带着拍摄地点，这里不显示"))

        val video = read(Samples.mp4(Samples.box("udta", mdta("com.apple.quicktime.make" to "测试厂商", "com.apple.quicktime.creationdate" to "2026-12-01", "com.apple.quicktime.location.ISO6709" to "+31.2304+121.4737/"))))
        assertFalse(video.cards.toString().contains("31.2304"))
        assertTrue(video.card("camera-trace").details.last().contains("带着拍摄地点"))
    }

    @Test
    fun `光有厂商名字不算拍摄记录`() {
        assertTrue(read(Samples.jpeg(Samples.exifSegment(0x010F to "测试厂商"))).cards.none { it.id == "camera-trace" })
    }

    @Test
    fun `原文件里什么都没有才给说明卡，不是原文件由别处提醒`() {
        assertEquals(listOf("no-mark"), read(Samples.jpeg()).cards.map { it.id })
        assertEquals(emptyList<String>(), read(Samples.jpeg(), original = false).cards.map { it.id })
        assertNull(read(Samples.jpeg()).verdict)
    }

    @Test
    fun `很长的原文只显示开头，并写明一共多长`() {
        val detail = read(Samples.png(tEXt("prompt", "\"class_type\": " + "长".repeat(500)))).card("generator-trace").details.single()
        assertTrue(detail.endsWith("长…（共 514 个字符，只显示开头）"))
    }
}
