package com.lexflow.pocket.inspect.file

/** 一条痕迹：像是哪个工具留下的，原文在哪。 */
internal data class Trace(val tool: String, val field: Field)

/**
 * 生成工具、相机和编辑软件留下的痕迹。
 *
 * 这些文字没有统一规定，改起来也容易，所以只算线索。生成工具的每条规则都在公开源码或真实文件里
 * 核对过；修图、剪辑软件的名字不说明用了 AI，单独归一类。
 */
internal class Traces(fields: List<Field>) {
    val generators: List<Trace> = fields.mapNotNull { field -> RULES.firstOrNull { it.matches(field) }?.let { Trace(it.tool, field) } }

    private val others = fields - generators.map { it.field }.toSet()

    /** 只有厂商和型号不够：换个软件存一下就能写上。照片还要有曝光或镜头参数，视频由系统自己写。 */
    val camera: List<Field> = others.filter { it.name in CAMERA }.takeIf { found -> found.any { it.name in SHOOTING } && found.any { it.name in DEVICE } }.orEmpty()

    val software: List<Field> = others.filter { it.name in SOFTWARE }.distinctBy { it.value }

    /** [names] 为空表示这种内容写在哪个字段里都算。 */
    private class Rule(val tool: String, val names: Set<String>, val value: Regex) {
        fun matches(field: Field): Boolean = (names.isEmpty() || field.name in names) && value.containsMatchIn(field.value)
    }

    private companion object {
        val ANY = Regex("")

        fun rule(tool: String, value: String, vararg names: String) = Rule(tool, names.toSet(), if (value.isEmpty()) ANY else Regex(value))

        /**
         * 前面九种开源工具的写法，对照了它们写元数据的源码和 sd-metadata 项目收集的真实成品；
         * Google、Ideogram、Suno、Dreamina 对照了真实成品；Midjourney 照的是公开资料里的格式。
         * 顺序有讲究：几种工具都沿用了第一种的写法，再加自己的记号，所以有记号的排在前面。
         */
        val RULES =
            listOf(
                rule("SwarmUI", "\"sui_image_params\""),
                rule("Fooocus", "", "fooocus_scheme"),
                rule("Fooocus", "^(Ruined)?Fooocus|\"software\": *\"RuinedFooocus\""),
                rule("InvokeAI", "", "invokeai_metadata", "invokeai_graph"),
                rule("InvokeAI", "\"app_id\": *\"invoke-ai/InvokeAI\""),
                rule("Easy Diffusion", "", "use_stable_diffusion_model"),
                rule("Easy Diffusion", "\"use_stable_diffusion_model\" *:"),
                rule("NovelAI", "^NovelAI", "Software", "Source", "Title", "DocumentName", "ImageDescription"),
                rule("Draw Things", "^Draw Things", "xmp:CreatorTool"),
                rule("ComfyUI", "\"class_type\" *:|\"last_node_id\" *:"),
                rule("Stable Diffusion", "Steps: \\d+,[^\\n]{0,200}Sampler: "),
                rule("Stable Diffusion", "^Stable Diffusion ", "Software", "Source"),
                rule("Midjourney", "Job ID: [0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", "Description", "dc:description", "ImageDescription"),
                rule("Google AI", "^(Made|Edited) with Google AI", "photoshop:Credit", "Credit"),
                rule("Ideogram", "^Ideogram AI", "Make"),
                rule("Suno", "^made with suno", "COMM"),
                rule("Dreamina", "^Dreamina/", "softwareAgent"),
            )

        val SHOOTING =
            setOf("ExposureTime", "FNumber", "ISO", "FocalLength", "LensModel", "com.apple.quicktime.creationdate", "com.android.version")
        val DEVICE = setOf("Make", "Model", "com.apple.quicktime.make", "com.apple.quicktime.model", "com.android.manufacturer", "com.android.model")
        val CAMERA = SHOOTING + DEVICE + setOf("LensMake", "DateTimeOriginal", Contents.LOCATION)

        val SOFTWARE =
            setOf(
                "Software", "xmp:CreatorTool", "stEvt:softwareAgent", "OriginatingProgram", // 图片
                "encoder", "©too", "©swr", "com.apple.quicktime.software", "ISFT", "Encoder", "TSSE", "TENC", // 视频和音频
            )
    }
}
