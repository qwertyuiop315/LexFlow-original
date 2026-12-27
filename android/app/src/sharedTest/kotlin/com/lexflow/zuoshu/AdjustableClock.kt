package com.lexflow.zuoshu

import java.time.Clock
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId

/** 可以拨的时钟，不用真的等到周五。电脑和手机上的测试共用。 */
class AdjustableClock(var now: LocalDateTime) : Clock() {
    override fun getZone(): ZoneId = ZoneId.systemDefault()

    override fun withZone(zone: ZoneId): Clock = this

    override fun instant(): Instant = now.atZone(zone).toInstant()
}
