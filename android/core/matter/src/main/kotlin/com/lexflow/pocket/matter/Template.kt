package com.lexflow.pocket.matter

/** 渲染结果，以及用到了哪些值。 */
data class Rendered(val text: String, val used: Map<String, String>)

/**
 * 文稿模板，支持 Mustache 的一个小子集：`{{变量}}`、有值才显示的 `{{#变量}}…{{/变量}}`、
 * 没有值才显示的 `{{^变量}}…{{/变量}}`。段落可以嵌套，同名段落不能嵌套。没有值的变量留一道横线，等用户填。
 */
object Template {
    private const val BLANK = "＿＿＿＿"
    private val TAG = Regex("""\{\{([#^/]?)\s*([a-z_]+)\s*\}\}""")

    fun render(source: String, values: Map<String, String?>): Rendered {
        val used = linkedMapOf<String, String>()
        val text = render(source, values, used)
        return Rendered(text.replace(Regex("\n{3,}"), "\n\n").trim(), used)
    }

    private fun render(source: String, values: Map<String, String?>, used: MutableMap<String, String>): String {
        val out = StringBuilder()
        var at = 0
        while (true) {
            val tag = TAG.find(source, at) ?: return out.append(source, at, source.length).toString()
            out.append(source, at, tag.range.first)
            val (mark, name) = tag.destructured
            val value = values[name]?.takeIf { it.isNotBlank() }
            if (mark.isEmpty()) {
                out.append(value ?: BLANK)
                value?.let { used[name] = it }
                at = tag.range.last + 1
                continue
            }
            require(mark != "/") { "模板里多了一个结束标记：$name" }
            val body = tag.range.last + 1
            val close = "{{/$name}}"
            val end = source.indexOf(close, body)
            require(end >= 0) { "模板里的 $name 段落没有结束" }
            if ((mark == "#") == (value != null)) out.append(render(source.substring(body, end), values, used))
            at = end + close.length
        }
    }
}
