package me.jegxiao.lanlink.ui

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.documentfile.provider.DocumentFile
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import me.jegxiao.lanlink.AppGraph
import me.jegxiao.lanlink.BuildConfig
import me.jegxiao.lanlink.data.ClipItem
import me.jegxiao.lanlink.data.FileOffer
import me.jegxiao.lanlink.data.Pairing
import me.jegxiao.lanlink.data.Settings
import me.jegxiao.lanlink.data.TransferItem
import me.jegxiao.lanlink.net.ConnState
import me.jegxiao.lanlink.service.LanLinkService
import me.jegxiao.lanlink.ui.theme.LanLinkTheme
import me.jegxiao.lanlink.util.ClipboardUtil
import me.jegxiao.lanlink.util.UpdateChecker
import me.jegxiao.lanlink.util.UpdateInfo
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private val INTERNAL_STORAGE_ROOT =
    Uri.parse("content://com.android.externalstorage.documents/root/primary")

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AppRoot(graph: AppGraph) {
    val context = LocalContext.current
    val client = graph.client
    val store = graph.store
    val state by client.state.collectAsState()
    val status by client.status.collectAsState()
    val pcName by client.pcName.collectAsState()
    val history by client.history.collectAsState()
    val transfers by client.transfers.collectAsState()
    val pending by client.pending.collectAsState()
    var settings by remember { mutableStateOf(store.load()) }
    var tab by rememberSaveable { mutableIntStateOf(0) }

    fun refreshSettings() {
        settings = store.load()
    }

    LaunchedEffect(Unit) {
        client.events.collect { message ->
            Toast.makeText(context, message, Toast.LENGTH_SHORT).show()
        }
    }

    val scanOptions = remember {
        ScanOptions().apply {
            setDesiredBarcodeFormats(ScanOptions.QR_CODE)
            setPrompt("扫描电脑上的二维码")
            setBeepEnabled(false)
            setOrientationLocked(false)
        }
    }
    val scanLauncher = rememberLauncherForActivityResult(ScanContract()) { result ->
        val contents = result.contents
        if (!contents.isNullOrBlank()) {
            val pairing = parsePairing(contents)
            if (pairing == null) {
                Toast.makeText(context, "二维码格式不正确", Toast.LENGTH_SHORT).show()
            } else if (pairing.code.length == 6) {
                client.pair(pairing.host, pairing.port, pairing.code) { ok, message ->
                    Toast.makeText(context, message, Toast.LENGTH_SHORT).show()
                    if (ok) refreshSettings()
                }
            } else {
                store.savePairing(pairing.host, pairing.port, pairing.token, pairing.name)
                refreshSettings()
                client.reconnect()
                Toast.makeText(
                    context,
                    "已配对 ${pairing.name.ifBlank { pairing.host }}",
                    Toast.LENGTH_SHORT,
                ).show()
            }
        }
    }
    val cameraPermission = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            scanLauncher.launch(scanOptions)
        } else {
            Toast.makeText(context, "需要相机权限才能扫码", Toast.LENGTH_SHORT).show()
        }
    }
    val launchScan: () -> Unit = {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
            PackageManager.PERMISSION_GRANTED
        ) {
            scanLauncher.launch(scanOptions)
        } else {
            cameraPermission.launch(Manifest.permission.CAMERA)
        }
    }
    val filePicker = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument()
    ) { uri ->
        if (uri != null) client.uploadUri(uri)
    }
    val saveTreeLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocumentTree()
    ) { uri ->
        store.setFolderPrompted()
        if (uri != null) {
            val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or
                Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            runCatching {
                context.contentResolver.takePersistableUriPermission(uri, flags)
            }
            store.setSaveTreeUri(uri.toString())
            refreshSettings()
            Toast.makeText(context, "已设置保存文件夹", Toast.LENGTH_SHORT).show()
        }
    }

    var showFolderSetup by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        if (settings.saveTreeUri.isBlank() && !store.isFolderPrompted()) {
            showFolderSetup = true
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                title = { Text("LanLink", fontWeight = FontWeight.SemiBold) },
                actions = {
                    StatusPill(state)
                    Spacer(Modifier.width(14.dp))
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.background,
                ),
            )
        },
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surface) {
                NavigationBarItem(
                    selected = tab == 0,
                    onClick = { tab = 0 },
                    icon = { Icon(Icons.Default.Home, contentDescription = null) },
                    label = { Text("连接") },
                )
                NavigationBarItem(
                    selected = tab == 1,
                    onClick = { tab = 1 },
                    icon = { Icon(Icons.AutoMirrored.Filled.Send, contentDescription = null) },
                    label = { Text("剪贴板") },
                )
                NavigationBarItem(
                    selected = tab == 2,
                    onClick = { tab = 2 },
                    icon = { Icon(Icons.Default.Refresh, contentDescription = null) },
                    label = { Text("文件") },
                )
                NavigationBarItem(
                    selected = tab == 3,
                    onClick = { tab = 3 },
                    icon = { Icon(Icons.Default.Settings, contentDescription = null) },
                    label = { Text("设置") },
                )
            }
        },
    ) { padding ->
        Column(
            Modifier
                .padding(padding)
                .fillMaxSize()
                .padding(horizontal = 16.dp, vertical = 10.dp)
        ) {
            when (tab) {
                0 -> ConnectTab(
                    settings = settings,
                    state = state,
                    status = status,
                    pcName = pcName,
                    onScan = launchScan,
                    onSaved = { refreshSettings() },
                    onReconnect = { client.reconnect() },
                    onDisconnect = { client.stop() },
                    onPair = { host, port, code, onResult ->
                        client.pair(host, port, code, onResult)
                    },
                    onSaveAddress = { host, port ->
                        store.savePairing(host, port, settings.token, settings.pcName)
                        client.reconnect()
                    },
                )
                1 -> ClipboardTab(
                    history = history,
                    onSend = { text, force -> client.sendClip(text, force) },
                )
                2 -> FilesTab(
                    transfers = transfers,
                    pending = pending,
                    onPick = { filePicker.launch(arrayOf("*/*")) },
                    onAccept = { client.acceptOffer(it) },
                    onDecline = { client.declineOffer(it) },
                )
                else -> SettingsTab(
                    context = context,
                    settings = settings,
                    pcName = pcName,
                    onChanged = { refreshSettings() },
                    onScan = launchScan,
                    onPickSaveFolder = { saveTreeLauncher.launch(INTERNAL_STORAGE_ROOT) },
                    onClearPairing = {
                        store.clearPairing()
                        client.stop()
                    },
                    onSetAutoAccept = { checked ->
                        store.setAutoAccept(checked)
                        client.setAutoAccept(checked)
                    },
                    onSaveDeviceName = { name ->
                        store.setDeviceName(name)
                        client.reconnect()
                    },
                    onSetEnabled = { enabled ->
                        store.setEnabled(enabled)
                        if (enabled) {
                            LanLinkService.start(context)
                            client.reconnect()
                        } else {
                            client.stop("已关闭")
                            context.stopService(Intent(context, LanLinkService::class.java))
                        }
                        refreshSettings()
                    },
                    onRepairReconnect = {
                        if (!store.isEnabled()) {
                            Toast.makeText(context, "请先开启 LanLink 运行", Toast.LENGTH_SHORT).show()
                        } else {
                            client.reconnect()
                            LanLinkService.start(context)
                            Toast.makeText(context, "正在重新连接…", Toast.LENGTH_SHORT).show()
                        }
                    },
                    onRepairClear = {
                        if (!store.isEnabled()) {
                            Toast.makeText(context, "请先开启 LanLink 运行", Toast.LENGTH_SHORT).show()
                        } else {
                            client.repair(clearCache = true)
                            LanLinkService.start(context)
                            Toast.makeText(context, "已清理缓存并重连", Toast.LENGTH_SHORT).show()
                        }
                    },
                    onRepairReset = {
                        if (!store.isEnabled()) {
                            Toast.makeText(context, "请先开启 LanLink 运行", Toast.LENGTH_SHORT).show()
                        } else {
                            client.repair(clearCache = false)
                            LanLinkService.start(context)
                            Toast.makeText(context, "已重置连接状态", Toast.LENGTH_SHORT).show()
                        }
                    },
                )
            }
        }
    }

    if (showFolderSetup) {
        AlertDialog(
            onDismissRequest = {
                showFolderSetup = false
                store.setFolderPrompted()
            },
            title = { Text("设置文件保存位置") },
            text = {
                Text(
                    "默认保存到 内部存储/LanLink。Android 不允许应用静默写入根目录，" +
                        "请选择一次文件夹；以后收到的文件会直接存到这里，不再使用 Download。" +
                        "未选择时会暂存到应用专属 LanLink 目录。"
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    showFolderSetup = false
                    store.setFolderPrompted()
                    saveTreeLauncher.launch(INTERNAL_STORAGE_ROOT)
                }) { Text("选择文件夹") }
            },
            dismissButton = {
                TextButton(onClick = {
                    showFolderSetup = false
                    store.setFolderPrompted()
                }) { Text("稍后") }
            },
        )
    }
}

@Composable
private fun statusColor(state: ConnState): Color = when (state) {
    ConnState.CONNECTED -> MaterialTheme.colorScheme.secondary
    ConnState.CONNECTING -> MaterialTheme.colorScheme.tertiary
    ConnState.DISCONNECTED -> MaterialTheme.colorScheme.error
    ConnState.NOT_PAIRED, ConnState.IDLE -> MaterialTheme.colorScheme.onSurfaceVariant
}

@Composable
private fun StatusPill(state: ConnState) {
    val label = when (state) {
        ConnState.CONNECTED -> "已连接"
        ConnState.CONNECTING -> "连接中"
        ConnState.DISCONNECTED -> "已断开"
        ConnState.NOT_PAIRED -> "未配对"
        ConnState.IDLE -> "未启动"
    }
    val color = statusColor(state)
    Surface(
        color = color.copy(alpha = 0.16f),
        shape = RoundedCornerShape(50),
    ) {
        Text(
            label,
            color = color,
            style = MaterialTheme.typography.labelMedium,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp),
        )
    }
}

@Composable
private fun ConnectTab(
    settings: Settings,
    state: ConnState,
    status: String,
    pcName: String,
    onScan: () -> Unit,
    onSaved: () -> Unit,
    onReconnect: () -> Unit,
    onDisconnect: () -> Unit,
    onPair: (host: String, port: Int, code: String, onResult: (Boolean, String) -> Unit) -> Unit,
    onSaveAddress: (host: String, port: Int) -> Unit,
) {
    val context = LocalContext.current
    var host by remember(settings.host) {
        mutableStateOf(settings.host.ifBlank { "192.168.0.7" })
    }
    var port by remember(settings.port) { mutableStateOf(settings.port.toString()) }
    var code by remember { mutableStateOf("") }
    var editing by remember { mutableStateOf(false) }

    Column(
        Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Button(onClick = onScan, modifier = Modifier.fillMaxWidth()) {
            Text(if (settings.paired) "重新扫码配对" else "扫描电脑二维码")
        }

        if (settings.paired) {
            Card(colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surfaceVariant
            )) {
                Column(Modifier.padding(16.dp)) {
                    Text(
                        pcName.ifBlank { settings.pcName.ifBlank { settings.host } },
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        "${settings.host}:${settings.port}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Spacer(Modifier.height(10.dp))
                    Text(
                        statusText(state, status),
                        color = statusColor(state),
                    )
                    Spacer(Modifier.height(12.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Button(onClick = onReconnect) { Text("重新连接") }
                        OutlinedButton(onClick = onDisconnect) { Text("断开") }
                    }
                }
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                "手动连接",
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = {
                if (editing) {
                    editing = false
                    host = settings.host.ifBlank { "192.168.0.7" }
                    port = settings.port.toString()
                    code = ""
                } else {
                    editing = true
                }
            }) {
                Text(if (editing) "完成" else "编辑")
            }
        }
        OutlinedTextField(
            value = host,
            onValueChange = { host = it },
            label = { Text("电脑 IP") },
            singleLine = true,
            enabled = editing,
            modifier = Modifier.fillMaxWidth(),
        )
        if (editing) {
            TextButton(onClick = { host = "192.168.0.7" }) {
                Text("恢复为 192.168.0.7")
            }
        }
        OutlinedTextField(
            value = port,
            onValueChange = { port = it.filter { ch -> ch.isDigit() } },
            label = { Text("端口") },
            singleLine = true,
            enabled = editing,
            modifier = Modifier.fillMaxWidth(),
        )
        if (editing) {
            TextButton(onClick = { port = "8765" }) {
                Text("恢复为 8765")
            }
        }
        OutlinedTextField(
            value = code,
            onValueChange = { value ->
                code = value.filter { ch -> ch.isDigit() }.take(6)
            },
            label = { Text("配对码（电脑面板显示）") },
            singleLine = true,
            enabled = editing,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
            modifier = Modifier.fillMaxWidth(),
        )
        if (editing) {
            Button(
                onClick = {
                    val parsedPort = port.toIntOrNull() ?: 8765
                    val cleanHost = host.trim()
                    val cleanCode = code.trim()
                    when {
                        cleanHost.isBlank() -> Toast.makeText(
                            context, "电脑 IP 不能为空", Toast.LENGTH_SHORT
                        ).show()
                        cleanCode.isNotEmpty() && cleanCode.length != 6 ->
                            Toast.makeText(
                                context, "配对码是 6 位数字", Toast.LENGTH_SHORT
                            ).show()
                        cleanCode.length == 6 -> onPair(
                            cleanHost, parsedPort, cleanCode
                        ) { ok, message ->
                            Toast.makeText(context, message, Toast.LENGTH_SHORT).show()
                            if (ok) {
                                editing = false
                                code = ""
                                onSaved()
                            }
                        }
                        settings.paired && settings.token.isNotBlank() -> {
                            onSaveAddress(cleanHost, parsedPort)
                            onSaved()
                            editing = false
                            Toast.makeText(
                                context, "已更新连接地址", Toast.LENGTH_SHORT
                            ).show()
                        }
                        else -> Toast.makeText(
                            context, "请输入电脑面板上的 6 位配对码",
                            Toast.LENGTH_SHORT
                        ).show()
                    }
                },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("保存并连接")
            }
        }
        Text(
            "二维码或 6 位配对码均可。配对码在电脑面板显示，只用于换取配对 token。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        Text(
            "提示：电脑和手机要在同一 Wi-Fi，或电脑连手机热点。手机开着 VPN 时，请把 LanLink 排除在 VPN 之外。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(Modifier.height(20.dp))
    }
}

@Composable
private fun ClipboardTab(
    history: List<ClipItem>,
    onSend: (text: String, force: Boolean) -> Unit,
    initiallyShowHistory: Boolean = false,
) {
    val context = LocalContext.current
    var showHistory by rememberSaveable { mutableStateOf(initiallyShowHistory) }
    Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Button(
            onClick = {
                val text = ClipboardUtil.read(context)
                if (text.isNullOrEmpty()) {
                    Toast.makeText(context, "剪贴板为空", Toast.LENGTH_SHORT).show()
                } else {
                    onSend(text, false)
                }
            },
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text("发送当前剪贴板到电脑")
        }

        Button(
            onClick = { showHistory = !showHistory },
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text(
                if (showHistory) {
                    "收起剪贴板传输记录"
                } else {
                    "显示剪贴板传输记录 (${history.size})"
                }
            )
        }

        if (showHistory) {
            if (history.isEmpty()) {
                Text(
                    "还没有记录。电脑复制后会自动出现在这里。",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            } else {
                Text(
                    "点击记录可复制到手机剪贴板",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                LazyColumn(
                    modifier = Modifier.weight(1f),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(history) { item ->
                        Card(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    ClipboardUtil.write(context, item.text)
                                    Toast.makeText(context, "已复制", Toast.LENGTH_SHORT).show()
                                },
                            colors = CardDefaults.cardColors(
                                containerColor = MaterialTheme.colorScheme.surfaceVariant
                            ),
                        ) {
                            Column(Modifier.padding(12.dp)) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Text(
                                        item.origin,
                                        style = MaterialTheme.typography.labelSmall,
                                        color = MaterialTheme.colorScheme.primary,
                                    )
                                    Spacer(Modifier.weight(1f))
                                    Text(
                                        formatTime(item.ts),
                                        style = MaterialTheme.typography.labelSmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                Spacer(Modifier.height(5.dp))
                                Text(
                                    item.text,
                                    maxLines = 4,
                                    overflow = TextOverflow.Ellipsis,
                                    style = MaterialTheme.typography.bodyMedium,
                                )
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.End,
                                ) {
                                    TextButton(
                                        onClick = {
                                            onSend(item.text, true)
                                        }
                                    ) {
                                        Text(
                                            "发送到电脑",
                                            style = MaterialTheme.typography.labelSmall,
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun FilesTab(
    transfers: List<TransferItem>,
    pending: List<FileOffer>,
    onPick: () -> Unit,
    onAccept: (FileOffer) -> Unit,
    onDecline: (FileOffer) -> Unit,
) {
    Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Button(onClick = onPick, modifier = Modifier.fillMaxWidth()) {
            Text("选择文件发送到电脑")
        }
        Text(
            "也可以从相册、文件管理器里「分享」到 LanLink。电脑发来的文件默认保存到 内部存储/LanLink（首次使用选择一次文件夹）。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        if (pending.isNotEmpty()) {
            Text(
                "待接收",
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            pending.forEach { offer ->
                Card(colors = CardDefaults.cardColors(
                    containerColor = MaterialTheme.colorScheme.surfaceVariant
                )) {
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(offer.name, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(
                                formatSize(offer.size),
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        TextButton(onClick = { onAccept(offer) }) { Text("接收") }
                        TextButton(onClick = { onDecline(offer) }) { Text("忽略") }
                    }
                }
            }
        }

        Text(
            "传输记录",
            style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (transfers.isEmpty()) {
            Text(
                "暂无传输",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            LazyColumn(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(transfers) { item -> TransferCard(item) }
            }
        }
    }
}

@Composable
private fun TransferCard(item: TransferItem) {
    Card(colors = CardDefaults.cardColors(
        containerColor = MaterialTheme.colorScheme.surfaceVariant
    )) {
        Column(Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    item.name,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                Text(
                    item.direction,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
            if (item.progress in 1..99) {
                Spacer(Modifier.height(7.dp))
                LinearProgressIndicator(
                    progress = { item.progress / 100f },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            Spacer(Modifier.height(5.dp))
            Text(
                "${formatSize(item.size)} · ${item.status}",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun SettingsTab(
    context: Context,
    settings: Settings,
    pcName: String,
    onChanged: () -> Unit,
    onScan: () -> Unit,
    onPickSaveFolder: () -> Unit,
    onClearPairing: () -> Unit,
    onSetAutoAccept: (Boolean) -> Unit,
    onSaveDeviceName: (String) -> Unit,
    onSetEnabled: (Boolean) -> Unit,
    onRepairReconnect: () -> Unit,
    onRepairClear: () -> Unit,
    onRepairReset: () -> Unit,
) {
    var deviceName by remember(settings.deviceName) { mutableStateOf(settings.deviceName) }
    val scope = rememberCoroutineScope()
    var updateInfo by remember { mutableStateOf<UpdateInfo?>(null) }
    var updateChecking by remember { mutableStateOf(false) }
    var updateDownloading by remember { mutableStateOf(false) }
    var updateProgress by remember { mutableIntStateOf(0) }
    var updateStatus by remember { mutableStateOf("") }

    Column(
        Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Card(colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceVariant
        )) {
            Row(
                Modifier.padding(16.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text("LanLink 运行", style = MaterialTheme.typography.labelMedium)
                    Spacer(Modifier.height(4.dp))
                    Text(
                        "关闭后停止后台连接、通知和自动重连；配对与设置保留。",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Switch(
                    checked = settings.enabled,
                    onCheckedChange = onSetEnabled,
                )
            }
        }

        Card(colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceVariant
        )) {
            Column(Modifier.padding(16.dp)) {
                Text("连接修复", style = MaterialTheme.typography.labelMedium)
                Spacer(Modifier.height(4.dp))
                Text(
                    "连接不稳定时优先试“断开重连”；仍不行再清缓存或重置连接状态。",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = onRepairReconnect) { Text("断开重连") }
                    OutlinedButton(onClick = onRepairClear) { Text("清缓存并重连") }
                }
                Spacer(Modifier.height(6.dp))
                OutlinedButton(onClick = onRepairReset) { Text("重置连接状态") }
            }
        }

        Card(colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceVariant
        )) {
            Column(Modifier.padding(16.dp)) {
                Text("当前电脑", style = MaterialTheme.typography.labelMedium)
                Spacer(Modifier.height(4.dp))
                Text(pcName.ifBlank { settings.pcName.ifBlank { settings.host.ifBlank { "未配对" } } })
                Text(
                    if (settings.paired) "${settings.host}:${settings.port}" else "尚未配对",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedButton(onClick = onScan) { Text("重新扫码") }
                    OutlinedButton(onClick = {
                        onClearPairing()
                        onChanged()
                    }) { Text("解除配对") }
                }
            }
        }

        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("自动接收文件")
                Text(
                    "关闭后，电脑发来的文件需要手动点接收",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Switch(
                checked = settings.autoAccept,
                onCheckedChange = { checked ->
                    onSetAutoAccept(checked)
                    onChanged()
                },
            )
        }

        Card(colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceVariant
        )) {
            Column(Modifier.padding(16.dp)) {
                Text("文件保存位置", style = MaterialTheme.typography.labelMedium)
                Spacer(Modifier.height(4.dp))
                Text(
                    if (settings.saveTreeUri.isBlank()) {
                        "尚未选择（默认目标：内部存储/LanLink）"
                    } else {
                        folderLabel(context, settings.saveTreeUri)
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(8.dp))
                OutlinedButton(onClick = onPickSaveFolder) {
                    Text(
                        if (settings.saveTreeUri.isBlank()) {
                            "选择内部存储/LanLink 文件夹"
                        } else {
                            "更改保存文件夹"
                        }
                    )
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    "Android 要求手动选择一次文件夹。未选择时文件暂存到应用专属 LanLink，不会放进 Download。",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        OutlinedTextField(
            value = deviceName,
            onValueChange = { deviceName = it },
            label = { Text("手机在电脑上显示的名字") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Button(
            onClick = {
                onSaveDeviceName(deviceName)
                onChanged()
                Toast.makeText(context, "已保存，正在重连", Toast.LENGTH_SHORT).show()
            },
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text("保存设备名")
        }

        OutlinedButton(
            onClick = {
                val intent = Intent(
                    android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.parse("package:" + context.packageName),
                )
                context.startActivity(intent)
            },
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text("应用设置 / 电池优化")
        }

        Text(
            "如果手机开着 FIClash，请在「访问控制」里把 LanLink 排除，或允许局域网访问，否则连不上电脑。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Card(colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceVariant
        )) {
            Column(Modifier.padding(16.dp)) {
                Text("版本更新", style = MaterialTheme.typography.labelMedium)
                Spacer(Modifier.height(4.dp))
                Text(
                    "当前版本 ${BuildConfig.VERSION_NAME}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(8.dp))
                Button(
                    onClick = {
                        if (updateChecking || updateDownloading) return@Button
                        updateChecking = true
                        updateStatus = "正在检查…"
                        scope.launch {
                            val result = UpdateChecker.check()
                            updateChecking = false
                            updateInfo = result.info
                            updateStatus = when {
                                result.error.isNotBlank() -> result.error
                                result.info != null -> "发现新版本 v${result.info.version}"
                                result.upToDate -> "已是最新版本（v${result.latestVersion}）"
                                else -> "检查完成"
                            }
                        }
                    },
                    enabled = !updateChecking && !updateDownloading,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(if (updateChecking) "正在检查…" else "检查新版本")
                }
                Spacer(Modifier.height(6.dp))
                OutlinedButton(
                    onClick = {
                        val url = UpdateChecker.browserUrl()
                        val opened = runCatching {
                            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                        }.isSuccess
                        if (!opened) {
                            updateStatus = "无法打开浏览器，请手动访问：$url"
                        }
                    },
                    enabled = !updateDownloading,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("在浏览器中打开")
                }
                val info = updateInfo
                if (info != null) {
                    Spacer(Modifier.height(6.dp))
                    Button(
                        onClick = {
                            if (updateDownloading) return@Button
                            updateDownloading = true
                            updateProgress = 0
                            updateStatus = "正在下载 v${info.version}…"
                            scope.launch {
                                try {
                                    val file = UpdateChecker.download(context, info) { value ->
                                        scope.launch { updateProgress = value }
                                    }
                                    updateStatus = if (BuildConfig.DEBUG && !BuildConfig.DEBUG_RELEASE_SIGNED) {
                                        "下载完成。当前 debug 包没有使用 release 签名；若安装器提示签名不一致，请卸载 debug 包后再安装 release 包。"
                                    } else {
                                        "下载完成，正在打开安装器…"
                                    }
                                    val error = UpdateChecker.install(context, file)
                                    if (error != null) updateStatus = error
                                } catch (e: Exception) {
                                    updateStatus = "更新失败：${e.message ?: "未知错误"}"
                                } finally {
                                    updateDownloading = false
                                }
                            }
                        },
                        enabled = !updateDownloading,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(if (updateDownloading) "正在下载…" else "下载并安装 v${info.version}")
                    }
                    if (updateProgress in 1..99) {
                        Spacer(Modifier.height(6.dp))
                        LinearProgressIndicator(
                            progress = { updateProgress / 100f },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
                if (updateStatus.isNotBlank()) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        updateStatus,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
        Text(
            "LanLink ${BuildConfig.VERSION_NAME} · 手机→电脑需要一次点击（Android 权限限制）",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(Modifier.height(20.dp))
    }
}

private fun folderLabel(context: Context, uriString: String): String {
    val uri = Uri.parse(uriString)
    return DocumentFile.fromTreeUri(context, uri)?.name ?: uri.lastPathSegment ?: uriString
}

private fun parsePairing(raw: String): Pairing? {
    val text = raw.trim()
    if (text.startsWith("L1|") || text.startsWith("LL1|")) {
        val parts = text.split("|")
        if (parts.size >= 4 && (parts[0] == "L1" || parts[0] == "LL1")) {
            val host = parts[1].trim()
            val port = parts[2].toIntOrNull() ?: 8765
            val code = parts[3].trim()
            if (host.isNotBlank() && code.length == 6 && code.all { it.isDigit() }) {
                return Pairing(host = host, port = port, code = code)
            }
        }
        return null
    }
    val uri = runCatching { Uri.parse(text) }.getOrNull() ?: return null
    if (uri.scheme != "lanlink") return null
    val host = uri.getQueryParameter("host")?.takeIf { it.isNotBlank() } ?: return null
    val token = uri.getQueryParameter("token")?.takeIf { it.isNotBlank() } ?: return null
    val port = uri.getQueryParameter("port")?.toIntOrNull() ?: 8765
    val name = uri.getQueryParameter("name") ?: ""
    return Pairing(host, port, token, name)
}

private fun statusText(state: ConnState, status: String): String = when (state) {
    ConnState.CONNECTED -> "已连接，剪贴板已同步"
    ConnState.CONNECTING -> "正在连接…"
    ConnState.DISCONNECTED -> "已断开" + if (status.isNotBlank()) " · $status" else ""
    ConnState.NOT_PAIRED -> "未配对"
    ConnState.IDLE -> "未启动"
}

private fun formatSize(bytes: Long): String {
    if (bytes <= 0) return "0 B"
    val units = arrayOf("B", "KB", "MB", "GB", "TB")
    var value = bytes.toDouble()
    var index = 0
    while (value >= 1024 && index < units.lastIndex) {
        value /= 1024
        index++
    }
    return if (index == 0) "${value.toInt()} ${units[index]}"
    else String.format(Locale.getDefault(), "%.1f %s", value, units[index])
}

private fun formatTime(ts: Long): String {
    if (ts <= 0) return ""
    return SimpleDateFormat("M/d HH:mm", Locale.getDefault()).format(Date(ts))
}

// ---------------------------------------------------------------------------
// Android Studio previews
// ---------------------------------------------------------------------------

private val previewSettings = Settings(
    host = "192.168.0.7",
    port = 8765,
    token = "preview-token",
    pcName = "华硕无畏16",
    deviceId = "preview-device",
    deviceName = "荣耀平板10",
    autoAccept = true,
)

private val previewClipHistory = listOf(
    ClipItem(
        text = "https://example.com/a/very/long/link/used/for/the/preview",
        origin = "电脑",
        ts = 1_733_230_000L,
    ),
    ClipItem(
        text = "从手机发送到电脑的示例文本。",
        origin = "本机",
        ts = 1_733_230_300L,
    ),
)

private val previewTransfers = listOf(
    TransferItem("1", "旅行照片.jpg", 2_400_000, 46, "发送", "传输中"),
    TransferItem("2", "会议记录.docx", 86_000, 100, "接收", "已完成"),
)

private val previewOffers = listOf(
    FileOffer("3", "设计稿.pdf", 540_000),
)

@Composable
private fun PreviewContainer(content: @Composable () -> Unit) {
    LanLinkTheme {
        Surface(
            modifier = Modifier.fillMaxSize(),
            color = MaterialTheme.colorScheme.background,
        ) {
            Box(
                Modifier
                    .fillMaxSize()
                    .padding(horizontal = 16.dp, vertical = 10.dp)
            ) {
                content()
            }
        }
    }
}

@Preview(
    name = "连接 · 浅色",
    group = "LanLink",
    showBackground = true,
    widthDp = 400,
    heightDp = 820,
)
@Preview(
    name = "连接 · 深色",
    group = "LanLink",
    showBackground = true,
    uiMode = Configuration.UI_MODE_NIGHT_YES,
    widthDp = 400,
    heightDp = 820,
)
@Composable
private fun ConnectTabPreview() {
    PreviewContainer {
        ConnectTab(
            settings = previewSettings,
            state = ConnState.CONNECTED,
            status = "已连接",
            pcName = previewSettings.pcName,
            onScan = {},
            onSaved = {},
            onReconnect = {},
            onDisconnect = {},
            onPair = { _, _, _, _ -> },
            onSaveAddress = { _, _ -> },
        )
    }
}

@Preview(
    name = "剪贴板 · 浅色",
    group = "LanLink",
    showBackground = true,
    widthDp = 400,
    heightDp = 820,
)
@Preview(
    name = "剪贴板 · 深色",
    group = "LanLink",
    showBackground = true,
    uiMode = Configuration.UI_MODE_NIGHT_YES,
    widthDp = 400,
    heightDp = 820,
)
@Composable
private fun ClipboardTabPreview() {
    PreviewContainer {
        ClipboardTab(
            history = previewClipHistory,
            onSend = { _, _ -> },
            initiallyShowHistory = true,
        )
    }
}

@Preview(
    name = "文件 · 浅色",
    group = "LanLink",
    showBackground = true,
    widthDp = 400,
    heightDp = 820,
)
@Preview(
    name = "文件 · 深色",
    group = "LanLink",
    showBackground = true,
    uiMode = Configuration.UI_MODE_NIGHT_YES,
    widthDp = 400,
    heightDp = 820,
)
@Composable
private fun FilesTabPreview() {
    PreviewContainer {
        FilesTab(
            transfers = previewTransfers,
            pending = previewOffers,
            onPick = {},
            onAccept = { _ -> },
            onDecline = { _ -> },
        )
    }
}

@Preview(
    name = "设置 · 浅色",
    group = "LanLink",
    showBackground = true,
    widthDp = 400,
    heightDp = 820,
)
@Preview(
    name = "设置 · 深色",
    group = "LanLink",
    showBackground = true,
    uiMode = Configuration.UI_MODE_NIGHT_YES,
    widthDp = 400,
    heightDp = 820,
)
@Composable
private fun SettingsTabPreview() {
    PreviewContainer {
        SettingsTab(
            context = LocalContext.current,
            settings = previewSettings,
            pcName = previewSettings.pcName,
            onChanged = {},
            onScan = {},
            onPickSaveFolder = {},
            onClearPairing = {},
            onSetAutoAccept = { _ -> },
            onSaveDeviceName = { _ -> },
            onSetEnabled = { _ -> },
            onRepairReconnect = {},
            onRepairClear = {},
            onRepairReset = {},
        )
    }
}

@Preview(
    name = "状态标签 · 浅色",
    group = "LanLink",
    showBackground = true,
    widthDp = 260,
    heightDp = 220,
)
@Preview(
    name = "状态标签 · 深色",
    group = "LanLink",
    showBackground = true,
    uiMode = Configuration.UI_MODE_NIGHT_YES,
    widthDp = 260,
    heightDp = 220,
)
@Composable
private fun StatusPillPreview() {
    PreviewContainer {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            StatusPill(ConnState.CONNECTED)
            StatusPill(ConnState.CONNECTING)
            StatusPill(ConnState.DISCONNECTED)
            StatusPill(ConnState.NOT_PAIRED)
        }
    }
}