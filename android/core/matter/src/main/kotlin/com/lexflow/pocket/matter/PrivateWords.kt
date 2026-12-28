package com.lexflow.pocket.matter

import com.lexflow.pocket.knowledge.Holds
import com.lexflow.pocket.knowledge.Playbook
import com.lexflow.pocket.privacy.SensitiveKind

/** 光看写法认不出来、出手机前要换成代号的内容：双方和聊天里别人的称呼，用户自己的联系方式和住址，还有剧本问到的人名和账号。 */
fun Matter.privateWords(playbook: Playbook, author: Author): Map<String, SensitiveKind> {
    fun held(what: Holds) = playbook.facts.filter { it.holds == what }.mapNotNull { facts[it.id] }
    val people = (listOfNotNull(counterpart, author.name) + held(Holds.PERSON) + evidence.flatMap { it.people }).flatMap(::forms)
    val others = listOf(author.contact to SensitiveKind.MOBILE, author.address to SensitiveKind.ADDRESS) + held(Holds.ACCOUNT).map { it to SensitiveKind.BANK_ACCOUNT }
    return people.associateWith { SensitiveKind.PERSON } + others.mapNotNull { (word, kind) -> word?.let { it to kind } }
}

/** 三四个字的多半是全名，平时常省掉姓。 */
private fun forms(name: String): List<String> = listOfNotNull(name, name.takeLast(2).takeIf { name.length in 3..4 })
