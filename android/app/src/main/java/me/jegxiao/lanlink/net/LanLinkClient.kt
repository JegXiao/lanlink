package me.jegxiao.lanlink.net

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.provider.OpenableColumns
import me.jegxiao.lanlink.data.ClipItem
import me.jegxiao.lanlink.data.ConfigStore
import me.jegxiao.lanlink.data.FileOffer
import me.jegxiao.lanlink.data.Settings
import me.jegxiao.lanlink.data.TransferItem
import me.jegxiao.lanlink.service.NotificationHelper
import me.jegxiao.lanlink.util.ClipboardUtil
import me.jegxiao.lanlink.util.FileSaver
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import okhttp3.MediaType
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.BufferedSink
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit

enum class ConnState { IDLE, NOT_PAIRED, CONNECTING, CONNECTED, DISCONNECTED }

class LanLinkClient(
    private val context: Context,
    private val store: ConfigStore,
) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val main = Handler(Looper.getMainLooper())
    private val json = Json { ignoreUnknownKeys = true }
    private val http = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .pingInterval(20, TimeUnit.SECONDS)
        .build()

    private var settings: Settings = store.load()
    private var socket: WebSocket? = null
    private var reconnectJob: Job? = null
    private var wantConnection = false
    private var generation = 0
    private var backoff = 1_000L
    private var autoAccept = settings.autoAccept
    private var lastAppliedHash = ""

    private val _state = MutableStateFlow(ConnState.IDLE)
    val state: StateFlow<ConnState> = _state.asStateFlow()

    private val _status = MutableStateFlow("")
    val status: StateFlow<String> = _status.asStateFlow()

    private val _pcName = MutableStateFlow(settings.pcName)
    val pcName: StateFlow<String> = _pcName.asStateFlow()

    private val _history = MutableStateFlow<List<ClipItem>>(emptyList())
    val history: StateFlow<List<ClipItem>> = _history.asStateFlow()

    private val _transfers = MutableStateFlow<List<TransferItem>>(emptyList())
    val transfers: StateFlow<List<TransferItem>> = _transfers.asStateFlow()

    private val _pending = MutableStateFlow<List<FileOffer>>(emptyList())
    val pending: StateFlow<List<FileOffer>> = _pending.asStateFlow()

    private val _events = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val events: SharedFlow<String> = _events

    private val connectivity = context.getSystemService(ConnectivityManager::class.java)
    private val networkCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            if (!wantConnection || _state.value == ConnState.CONNECTED) return
            // Wi-Fi just came back (or the network changed): retry immediately
            // instead of waiting for the reconnect backoff to expire.
            backoff = 1_000L
            reconnectJob?.cancel()
            scope.launch { connect() }
        }
    }

    init {
        runCatching { connectivity?.registerDefaultNetworkCallback(networkCallback) }
    }

    fun currentSettings(): Settings = settings

    fun start() {
        settings = store.load()
        if (!settings.enabled) {
            stop("已关闭")
            return
        }
        wantConnection = true
        autoAccept = settings.autoAccept
        _pcName.value = settings.pcName
        if (!settings.paired) {
            _state.value = ConnState.NOT_PAIRED
            _status.value = "未配对"
            return
        }
        connect()
    }

    fun reconnect() {
        settings = store.load()
        if (!settings.enabled) {
            stop("已关闭")
            return
        }
        autoAccept = settings.autoAccept
        _pcName.value = settings.pcName
        backoff = 1_000L
        reconnectJob?.cancel()
        socket?.close(1000, null)
        socket = null
        if (!settings.paired) {
            _state.value = ConnState.NOT_PAIRED
            _status.value = "未配对"
            return
        }
        wantConnection = true
        connect()
    }

    fun stop(message: String = "已停止") {
        wantConnection = false
        generation++
        reconnectJob?.cancel()
        socket?.close(1000, null)
        socket = null
        _state.value = ConnState.IDLE
        _status.value = message
    }

    fun repair(clearCache: Boolean) {
        val enabled = store.isEnabled()
        stop("正在修复…")
        _history.value = emptyList()
        _transfers.value = emptyList()
        _pending.value = emptyList()
        lastAppliedHash = ""
        if (clearCache) {
            runCatching { context.cacheDir.deleteRecursively() }
        }
        if (!enabled) {
            _status.value = "已关闭"
            return
        }
        reconnect()
    }

    fun setAutoAccept(value: Boolean) {
        autoAccept = value
        store.setAutoAccept(value)
    }

    private fun connect() {
        if (!wantConnection) return
        settings = store.load()
        if (!settings.enabled) {
            wantConnection = false
            _state.value = ConnState.IDLE
            _status.value = "已关闭"
            return
        }
        if (!settings.paired) {
            _state.value = ConnState.NOT_PAIRED
            return
        }
        val gen = ++generation
        socket?.close(1000, null)
        socket = null
        _state.value = ConnState.CONNECTING
        _status.value = "正在连接 ${settings.host}:${settings.port}"
        val request = Request.Builder()
            .url("ws://${settings.host}:${settings.port}/ws")
            .build()
        socket = http.newWebSocket(request, listenerFor(gen))
    }

    private fun listenerFor(gen: Int) = object : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) {
            if (gen != generation) {
                webSocket.close(1000, null)
                return
            }
            val hello = buildJsonObject {
                put("type", "hello")
                put("token", settings.token)
                put("device_id", settings.deviceId)
                put("name", settings.deviceName)
                put("platform", "android")
            }
            webSocket.send(hello.toString())
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
            if (gen == generation) handle(text)
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            if (gen != generation) return
            _status.value = t.message ?: "连接失败"
            _state.value = ConnState.DISCONNECTED
            scheduleReconnect()
        }

        override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
            if (gen != generation) return
            if (wantConnection) {
                _state.value = ConnState.DISCONNECTED
                _status.value = if (reason.isBlank()) "连接已断开" else reason
                scheduleReconnect()
            }
        }

        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
            if (gen == generation) webSocket.close(1000, null)
        }
    }

    private fun scheduleReconnect() {
        if (!wantConnection) return
        reconnectJob?.cancel()
        reconnectJob = scope.launch {
            delay(backoff)
            backoff = (backoff * 2).coerceAtMost(30_000L)
            if (wantConnection) connect()
        }
    }

    private fun handle(text: String) {
        val obj = runCatching { json.parseToJsonElement(text).jsonObject }.getOrNull() ?: return
        when (obj["type"]?.jsonPrimitive?.contentOrNull) {
            "welcome" -> {
                _state.value = ConnState.CONNECTED
                _status.value = "已连接"
                backoff = 1_000L
                val name = obj["pc_name"]?.jsonPrimitive?.contentOrNull
                if (!name.isNullOrBlank()) {
                    _pcName.value = name
                    store.setPcName(name)
                }
                val history = (obj["history"] as? JsonArray)?.mapNotNull { element ->
                    val item = element.jsonObject
                    val value = item["text"]?.jsonPrimitive?.contentOrNull ?: return@mapNotNull null
                    val origin = item["origin"]?.jsonPrimitive?.contentOrNull ?: "电脑"
                    val ts = ((item["ts"]?.jsonPrimitive?.doubleOrNull ?: 0.0) * 1000).toLong()
                    ClipItem(value, origin, ts)
                } ?: emptyList()
                _history.value = history.take(20)
            }

            "pc-name" -> {
                val name = obj["name"]?.jsonPrimitive?.contentOrNull
                if (!name.isNullOrBlank()) {
                    _pcName.value = name
                    store.setPcName(name)
                }
            }

            "clip" -> {
                val value = obj["text"]?.jsonPrimitive?.contentOrNull ?: return
                val origin = obj["origin"]?.jsonPrimitive?.contentOrNull ?: "电脑"
                val ts = ((obj["ts"]?.jsonPrimitive?.doubleOrNull ?: 0.0) * 1000).toLong()
                applyRemote(value, origin, ts)
            }

            "file-offer" -> {
                val id = obj["id"]?.jsonPrimitive?.contentOrNull ?: return
                val name = obj["name"]?.jsonPrimitive?.contentOrNull ?: "file"
                val size = obj["size"]?.jsonPrimitive?.doubleOrNull?.toLong() ?: 0L
                val offer = FileOffer(id, name, size)
                if (autoAccept) downloadFile(offer) else {
                    _pending.update { list -> list + offer }
                    toast("收到文件：$name，打开 App 接收")
                }
            }
        }
    }

    private fun applyRemote(text: String, origin: String, ts: Long) {
        val hash = ClipboardUtil.sha256(text)
        if (hash == lastAppliedHash) return
        lastAppliedHash = hash
        main.post { ClipboardUtil.write(context, text) }
        addHistory(text, origin, ts)
    }

    private fun addHistory(text: String, origin: String, ts: Long) {
        _history.update { current ->
            val rest = current.filterNot { it.text == text }
            (listOf(ClipItem(text, origin, ts)) + rest).take(20)
        }
    }

    fun pair(host: String, port: Int, code: String, onResult: (Boolean, String) -> Unit) {
        val cleanHost = host.trim()
        val cleanCode = code.trim()
        if (cleanHost.isBlank() || cleanCode.isBlank()) {
            onResult(false, "请输入 IP 和配对码")
            return
        }
        scope.launch {
            try {
                val payload = buildJsonObject { put("code", cleanCode) }.toString()
                    .toRequestBody("application/json; charset=utf-8".toMediaType())
                val request = Request.Builder()
                    .url("http://$cleanHost:$port/api/pair")
                    .post(payload)
                    .build()
                http.newCall(request).execute().use { response ->
                    val bodyText = response.body?.string().orEmpty()
                    if (!response.isSuccessful) {
                        val message = when (response.code) {
                            403 -> "配对码错误"
                            429 -> "尝试次数过多，请稍后再试"
                            else -> "配对失败（HTTP ${response.code}）"
                        }
                        main.post { onResult(false, message) }
                    } else {
                        val obj = json.parseToJsonElement(bodyText).jsonObject
                        val token = obj["token"]?.jsonPrimitive?.contentOrNull
                        val pcName = obj["pc_name"]?.jsonPrimitive?.contentOrNull ?: ""
                        if (token.isNullOrBlank()) {
                            main.post { onResult(false, "配对响应缺少 token") }
                        } else {
                            store.savePairing(cleanHost, port, token, pcName)
                            settings = store.load()
                            _pcName.value = pcName
                            main.post {
                                onResult(true, "已配对 ${pcName.ifBlank { cleanHost }}")
                                reconnect()
                            }
                        }
                    }
                }
            } catch (e: Exception) {
                main.post { onResult(false, e.message ?: "配对失败") }
            }
        }
    }

    fun sendClip(text: String, force: Boolean = false) {
        if (!store.isEnabled()) {
            toast("LanLink 已关闭，请先在 App 设置中开启")
            return
        }
        if (text.isEmpty()) {
            toast("剪贴板为空")
            return
        }
        if (!settings.paired) {
            toast("请先扫码配对")
            return
        }
        if (_state.value != ConnState.CONNECTED) {
            toast("未连接电脑")
            return
        }
        if (!force && ClipboardUtil.sha256(text) == lastAppliedHash) {
            toast("这条内容刚从电脑同步过来")
            return
        }
        val message = buildJsonObject {
            put("type", "clip")
            put("text", text)
        }.toString()
        if (socket?.send(message) == true) {
            addHistory(text, "本机", System.currentTimeMillis())
            toast("已发送到电脑")
        } else {
            toast("发送失败")
        }
    }

    fun acceptOffer(offer: FileOffer) {
        _pending.update { list -> list.filterNot { it.id == offer.id } }
        downloadFile(offer)
    }

    fun declineOffer(offer: FileOffer) {
        _pending.update { list -> list.filterNot { it.id == offer.id } }
    }

    fun uploadUri(uri: Uri) {
        if (!store.isEnabled()) {
            toast("LanLink 已关闭，请先在 App 设置中开启")
            return
        }
        val current = settings
        if (!current.paired) {
            toast("请先配对电脑")
            return
        }
        val resolver = context.contentResolver
        var name = "file"
        var size = -1L
        runCatching {
            resolver.query(uri, null, null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val nameIndex = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    val sizeIndex = cursor.getColumnIndex(OpenableColumns.SIZE)
                    if (nameIndex >= 0) name = cursor.getString(nameIndex) ?: name
                    if (sizeIndex >= 0 && !cursor.isNull(sizeIndex)) size = cursor.getLong(sizeIndex)
                }
            }
        }
        val key = "out-${System.nanoTime()}"
        upsertTransfer(TransferItem(key, name, size.coerceAtLeast(0), 0, "发送", "上传中"))
        scope.launch {
            try {
                val body = object : RequestBody() {
                    override fun contentType(): MediaType? = null
                    override fun contentLength(): Long = size
                    override fun writeTo(sink: BufferedSink) {
                        val input = resolver.openInputStream(uri)
                            ?: throw IOException("无法读取文件")
                        input.use { stream ->
                            val buffer = ByteArray(64 * 1024)
                            var written = 0L
                            while (true) {
                                val read = stream.read(buffer)
                                if (read < 0) break
                                sink.write(buffer, 0, read)
                                written += read
                                if (size > 0) {
                                    updateProgress(key, (written * 100 / size).toInt())
                                }
                            }
                        }
                    }
                }
                val multipart = MultipartBody.Builder()
                    .setType(MultipartBody.FORM)
                    .addFormDataPart("file", name, body)
                    .build()
                val request = Request.Builder()
                    .url("http://${current.host}:${current.port}/api/upload")
                    .header("Authorization", "Bearer ${current.token}")
                    .post(multipart)
                    .build()
                http.newCall(request).execute().use { response ->
                    if (!response.isSuccessful) throw IOException("HTTP ${response.code}")
                }
                upsertTransfer(TransferItem(key, name, size.coerceAtLeast(0), 100, "发送", "已发送"))
                toast("已发送：$name")
                NotificationHelper.notifyTransfer(context, key.hashCode(), "文件已发送", name)
            } catch (e: Exception) {
                upsertTransfer(TransferItem(key, name, size.coerceAtLeast(0), 0, "发送", "失败：${e.message}"))
                NotificationHelper.notifyTransfer(
                    context, key.hashCode(), "发送失败", "$name：${e.message}"
                )
            }
        }
    }

    private fun downloadFile(offer: FileOffer) {
        val current = settings
        if (!current.paired) return
        val key = "in-${offer.id}"
        upsertTransfer(TransferItem(key, offer.name, offer.size, 0, "接收", "下载中"))
        scope.launch {
            var temp: File? = null
            try {
                val request = Request.Builder()
                    .url("http://${current.host}:${current.port}/api/file/${offer.id}")
                    .header("Authorization", "Bearer ${current.token}")
                    .build()
                http.newCall(request).execute().use { response ->
                    if (!response.isSuccessful) throw IOException("HTTP ${response.code}")
                    val body = response.body ?: throw IOException("空响应")
                    val file = File(context.cacheDir, "lanlink-${offer.id}")
                    temp = file
                    body.byteStream().use { input ->
                        file.outputStream().use { output ->
                            val buffer = ByteArray(64 * 1024)
                            var written = 0L
                            while (true) {
                                val read = input.read(buffer)
                                if (read < 0) break
                                output.write(buffer, 0, read)
                                written += read
                                if (offer.size > 0) {
                                    updateProgress(key, (written * 100 / offer.size).toInt())
                                }
                            }
                        }
                    }
                    val mime = FileSaver.guessMime(offer.name)
                    val uri = FileSaver.save(
                        context, store.load().saveTreeUri, file, offer.name, mime
                    )
                    if (uri != null) {
                        upsertTransfer(TransferItem(key, offer.name, offer.size, 100, "接收", "已保存"))
                        NotificationHelper.notifyFile(context, offer.name, uri)
                    } else {
                        upsertTransfer(TransferItem(key, offer.name, offer.size, 100, "接收", "保存失败"))
                        NotificationHelper.notifyTransfer(
                            context, key.hashCode(), "保存失败", offer.name
                        )
                    }
                    file.delete()
                    temp = null
                }
            } catch (e: Exception) {
                upsertTransfer(TransferItem(key, offer.name, offer.size, 0, "接收", "失败：${e.message}"))
            } finally {
                temp?.delete()
            }
        }
    }

    private fun upsertTransfer(item: TransferItem) {
        _transfers.update { list ->
            val index = list.indexOfFirst { it.key == item.key }
            if (index >= 0) {
                list.toMutableList().also { it[index] = item }
            } else {
                (listOf(item) + list).take(30)
            }
        }
    }

    private fun updateProgress(key: String, percent: Int) {
        val bounded = percent.coerceIn(0, 100)
        _transfers.update { list ->
            list.map { item ->
                if (item.key == key && item.progress != bounded) item.copy(progress = bounded) else item
            }
        }
    }

    private fun toast(message: String) {
        _events.tryEmit(message)
    }
}