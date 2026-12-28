package com.lexflow.pocket.desk

import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.withContext

/**
 * 几步必须一起做完的事，比如存下原图再记一笔，删掉服务器上的再删本机的。
 *
 * 用户点完就离开页面时，页面上的协程会被取消；放在这里面的步骤照样做完，不会只做一半。
 */
suspend fun <T> toTheEnd(steps: suspend () -> T): T = withContext(NonCancellable) { steps() }
