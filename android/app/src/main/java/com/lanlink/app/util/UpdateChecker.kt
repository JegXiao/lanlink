package com.lanlink.app.util

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import androidx.core.content.FileProvider
import com.lanlink.app.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.File
import java.util.concurrent.TimeUnit

data class UpdateInfo(
    val version: String,
    val name: String,
    val url: String,
    val size: Long,
)

data class UpdateCheck(
    val info: UpdateInfo? = null,
    val latestVersion: String = "",
    val error: String = "",
    val upToDate: Boolean = false,
)

object UpdateChecker {
    private const val API = "https://api.github.com/repos/JegXiao/lanlink/releases/latest"
    const val RELEASES_PAGE = "https://github.com/JegXiao/lanlink/releases/latest"
    private val http = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .build()

    fun browserUrl(info: UpdateInfo?): String =
        info?.url?.takeIf { it.isNotBlank() } ?: RELEASES_PAGE

    suspend fun check(): UpdateCheck = withContext(Dispatchers.IO) {
        try {
            val request = Request.Builder()
                .url(API)
                .header("Accept", "application/vnd.github+json")
                .header("User-Agent", "LanLink-Android")
                .build()
            http.newCall(request).execute().use { response ->
                if (!response.isSuccessful) {
                    return@withContext UpdateCheck(error = "检查失败：HTTP ${response.code}")
                }
                val body = response.body?.string().orEmpty()
                val obj = JSONObject(body)
                val tag = obj.optString("tag_name").removePrefix("v")
                val assets = obj.optJSONArray("assets")
                var apkUrl = ""
                var apkName = ""
                var apkSize = 0L
                if (assets != null) {
                    for (index in 0 until assets.length()) {
                        val asset = assets.optJSONObject(index) ?: continue
                        val name = asset.optString("name")
                        if (!name.endsWith(".apk", ignoreCase = true)) continue
                        apkUrl = asset.optString("browser_download_url")
                        apkName = name
                        apkSize = asset.optLong("size")
                        break
                    }
                }
                if (tag.isBlank()) {
                    return@withContext UpdateCheck(error = "Release 缺少版本号")
                }
                val newer = compareVersions(tag, BuildConfig.VERSION_NAME) > 0
                if (!newer) {
                    return@withContext UpdateCheck(
                        latestVersion = tag,
                        upToDate = true,
                    )
                }
                if (apkUrl.isBlank()) {
                    return@withContext UpdateCheck(
                        latestVersion = tag,
                        error = "发现 v$tag，但 Release 没有 APK 附件",
                    )
                }
                UpdateCheck(
                    info = UpdateInfo(tag, apkName, apkUrl, apkSize),
                    latestVersion = tag,
                )
            }
        } catch (e: Exception) {
            UpdateCheck(error = "检查失败：${e.message ?: e.javaClass.simpleName}")
        }
    }

    suspend fun download(
        context: Context,
        info: UpdateInfo,
        onProgress: (Int) -> Unit,
    ): File = withContext(Dispatchers.IO) {
        val dir = File(context.cacheDir, "updates")
        if (!dir.exists() && !dir.mkdirs()) throw IllegalStateException("无法创建更新缓存目录")
        dir.listFiles()?.forEach { it.delete() }
        val target = File(dir, info.name.ifBlank { "LanLink-${info.version}.apk" })
        val request = Request.Builder()
            .url(info.url)
            .header("User-Agent", "LanLink-Android")
            .build()
        http.newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw IllegalStateException("下载失败：HTTP ${response.code}")
            val body = response.body ?: throw IllegalStateException("下载响应为空")
            val total = if (body.contentLength() > 0) body.contentLength() else info.size
            body.byteStream().use { input ->
                target.outputStream().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    var written = 0L
                    while (true) {
                        val read = input.read(buffer)
                        if (read < 0) break
                        output.write(buffer, 0, read)
                        written += read
                        if (total > 0) {
                            onProgress(((written * 100) / total).toInt().coerceIn(0, 100))
                        }
                    }
                }
            }
        }
        val archive = context.packageManager.getPackageArchiveInfo(target.absolutePath, 0)
            ?: throw IllegalStateException("下载的 APK 无法解析")
        if (archive.packageName != context.packageName) {
            target.delete()
            throw IllegalStateException("APK 包名不匹配")
        }
        target
    }

    fun install(context: Context, file: File): String? {
        if (Build.VERSION.SDK_INT >= 26 &&
            !context.packageManager.canRequestPackageInstalls()
        ) {
            val intent = Intent(
                android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:${context.packageName}"),
            ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            runCatching { context.startActivity(intent) }
            return "请先允许 LanLink 安装未知应用，然后回来再点一次“下载并安装”"
        }
        return try {
            val uri = FileProvider.getUriForFile(
                context,
                "${context.packageName}.fileprovider",
                file,
            )
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "application/vnd.android.package-archive")
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            context.startActivity(intent)
            null
        } catch (e: Exception) {
            "打开安装器失败：${e.message ?: e.javaClass.simpleName}"
        }
    }

    private fun compareVersions(a: String, b: String): Int {
        val left = parts(a)
        val right = parts(b)
        for (index in 0 until maxOf(left.size, right.size)) {
            val l = left.getOrElse(index) { 0 }
            val r = right.getOrElse(index) { 0 }
            if (l != r) return l.compareTo(r)
        }
        return 0
    }

    private fun parts(value: String): List<Int> =
        value.trim().removePrefix("v").split(".")
            .map { it.takeWhile { ch -> ch.isDigit() }.toIntOrNull() ?: 0 }
}