package me.jegxiao.lanlink.util

import android.content.Context
import android.net.Uri
import android.webkit.MimeTypeMap
import androidx.core.content.FileProvider
import androidx.documentfile.provider.DocumentFile
import java.io.File

object FileSaver {
    /**
     * Saves to the selected SAF folder (normally internal storage/LanLink).
     * If no folder has been selected yet, saves to the app-specific LanLink
     * directory instead of Download, so Android scoped storage never forces
     * received files into the public Downloads folder.
     */
    fun save(
        context: Context,
        treeUri: String?,
        source: File,
        displayName: String,
        mime: String,
    ): Uri? {
        val name = safeName(displayName)
        if (!treeUri.isNullOrBlank()) {
            val uri = runCatching {
                saveToTree(context, Uri.parse(treeUri), source, name, mime)
            }.getOrNull()
            if (uri != null) return uri
        }
        return saveToAppStorage(context, source, name)
    }

    private fun saveToTree(
        context: Context,
        treeUri: Uri,
        source: File,
        displayName: String,
        mime: String,
    ): Uri? {
        val tree = DocumentFile.fromTreeUri(context, treeUri) ?: return null
        val document = tree.createFile(mime, displayName) ?: return null
        val output = context.contentResolver.openOutputStream(document.uri) ?: return null
        output.use { out ->
            source.inputStream().use { input -> input.copyTo(out) }
        }
        return document.uri
    }

    private fun saveToAppStorage(
        context: Context,
        source: File,
        displayName: String,
    ): Uri? {
        val base = context.getExternalFilesDir(null) ?: context.filesDir
        val dir = File(base, "LanLink")
        if (!dir.exists() && !dir.mkdirs()) return null
        val target = uniqueFile(dir, displayName)
        return runCatching {
            source.inputStream().use { input ->
                target.outputStream().use { output -> input.copyTo(output) }
            }
            FileProvider.getUriForFile(
                context,
                "${context.packageName}.fileprovider",
                target,
            )
        }.getOrNull()
    }

    private fun safeName(name: String): String {
        val base = name.substringAfterLast('/').substringAfterLast('\\').trim()
        return if (base.isBlank() || base == "." || base == "..") "file" else base
    }

    private fun uniqueFile(dir: File, displayName: String): File {
        var candidate = File(dir, displayName)
        if (!candidate.exists()) return candidate
        val base = candidate.nameWithoutExtension
        val ext = candidate.extension
        var index = 2
        while (true) {
            val next = if (ext.isBlank()) "$base ($index)" else "$base ($index).$ext"
            candidate = File(dir, next)
            if (!candidate.exists()) return candidate
            index++
        }
    }

    fun guessMime(name: String): String {
        val ext = name.substringAfterLast('.', "").lowercase()
        return MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext)
            ?: "application/octet-stream"
    }
}