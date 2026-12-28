package com.lexflow.pocket

import android.content.ContentProvider
import android.content.ContentValues
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import java.io.File
import java.io.FileNotFoundException

/** 别的应用分享文件时用的那种内容提供者，文件取自测试资源。 */
class TestFiles : ContentProvider() {
    private val asked = mutableMapOf<Uri, Int>()

    override fun onCreate() = true

    override fun getType(uri: Uri): String = type(checkNotNull(uri.lastPathSegment))

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        val times = asked.merge(uri, 1, Int::plus)
        if (uri.getQueryParameter("fails")?.toInt() == times) throw FileNotFoundException("这一次读不到")
        return ParcelFileDescriptor.open(fileOf(uri), ParcelFileDescriptor.MODE_READ_ONLY)
    }

    override fun query(uri: Uri, columns: Array<String>?, where: String?, values: Array<String>?, order: String?): Cursor =
        MatrixCursor(arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE)).apply { addRow(arrayOf<Any?>(uri.lastPathSegment, fileOf(uri).length())) }

    override fun insert(uri: Uri, values: ContentValues?): Uri? = null

    override fun update(uri: Uri, values: ContentValues?, where: String?, arguments: Array<String>?) = 0

    override fun delete(uri: Uri, where: String?, arguments: Array<String>?) = 0

    companion object {
        const val AUTHORITY = "chat.test"

        /** [fails] 是第几次来读时读不到。 */
        fun uri(file: String, fails: Int? = null): Uri = Uri.parse("content://$AUTHORITY/$file" + fails?.let { "?fails=$it" }.orEmpty())

        fun type(file: String) = if (file.endsWith(".jpg")) "image/jpeg" else "image/png"

        private fun fileOf(uri: Uri) = File("src/test/resources/journey", checkNotNull(uri.lastPathSegment))
    }
}
