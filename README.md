# LanLink 局域网互传 | LanLink

> 局域网剪贴板同步与文件互传，不依赖组播、广播和云端。

**中文** · [English](#english)

---

## 功能特性

- 电脑复制文字，手机自动收到并可一键粘贴；手机发电脑用桌面小组件 / 快捷磁贴，一次点击。
- 双向文件互传：电脑拖拽发送，手机可从相册/文件管理器“分享”到 LanLink 或直接选择文件；手机收到后保存到 `内部存储/LanLink`（首次使用选择一次文件夹，不再使用 Download）。
- 二维码配对：手机直连电脑的局域网 IP，绕开 mDNS、组播与广播，电脑开着 TUN 也不影响。
- token 鉴权；电脑只接受当前局域网网段与本机请求，数据不经过任何云端。
- 手机前台服务常驻、断线指数退避重连；手机和平板可同时连接。
- 电脑端附带开发辅助：无线调试二维码/配对码、mDNS + IP/端口扫描和已连接设备；与 LanLink 传输互不影响。
- 手机 App 提供全局运行开关、连接修复（断开重连/清缓存/重置）和 GitHub Release 新版本检查、下载安装。

## 快速开始

### 电脑（Windows）

电脑端是 Windows 专用，直接从源码运行，不提供打包 EXE；要求 Python 3.10+（开发机使用 3.12），不使用 venv：

```bash
pip install -r pc/requirements.txt
python pc/app.py --console
```

也可以双击 `pc/run.vbs`，以托盘方式无窗口运行（需 `pythonw.exe` 在 PATH）。面板地址：`http://127.0.0.1:8765/`

首次手机连不上时，在面板的“配对”卡片点“添加规则”，放行防火墙 TCP 8765。

### 手机 / 平板

1. 从 [Releases](https://github.com/JegXiao/lanlink/releases) 下载 APK 安装。
2. 打开 LanLink → 扫描电脑面板上的二维码（也可以手动输入 IP、端口和 6 位配对码）。
3. 允许通知与相机权限。
4. 把“发送剪贴板”桌面小组件（1×1）或快捷设置磁贴放到桌面。

## 配置

| 项 | 默认值 |
|---|---|
| 端口 | `8765` |
| 电脑收件箱 | `D:\LanLink分享`（没有 D 盘时回退到 `%USERPROFILE%\Downloads\LanLink`） |
| 手机保存位置 | `内部存储/LanLink`（首次使用选择一次文件夹；未选择时暂存到应用专属 LanLink，不使用 Download） |
| 配置与 token | `%APPDATA%\LanLink\config.json` |
| 日志 | `%APPDATA%\LanLink\lanlink.log` |

手动配对示例：`192.168.1.10` / `8765` / 面板上显示的 6 位配对码。

## 说明

- **手机→电脑必须一次点击**：Android 10+ 只允许默认输入法或有焦点的应用读取剪贴板。电脑→手机是全自动的。
- 电脑面板和手机 App 的剪贴板历史都收在“显示剪贴板传输记录”按钮后面，默认不铺开。
- 快捷设置磁贴：**点击只发送剪贴板**（透明 Activity，不打开主界面）；**长按通过 `ACTION_QS_TILE_PREFERENCES` 打开 App**。个别系统若仍显示“应用信息”，是 OEM 没实现这个标准入口。
- 电脑面板 → 设置 → “电脑显示名”可改电脑在手机上的显示名；二维码和已连接设备会同步更新。
- 电脑收到文件会弹 Windows 通知，带“打开文件夹”按钮，直达 `D:\LanLink分享`。
- 资源管理器右键支持多选：选中多个文件时“通过LanLink发送”仍会出现，所有文件一次传给选择设备的弹窗。
- 电脑面板 → 设置 → “资源管理器右键菜单”可添加“通过LanLink发送”；Windows 11 需要先点“显示更多选项”。
- 传输为明文 + token，请只在可信局域网使用；二维码/配对码可换取 token，token 泄露等于可读写剪贴板和文件，面板可一键重新生成配对码或 token。
- 手机开着 VPN（如 FIClash）时，请在应用分流中排除 `me.jegxiao.lanlink`，否则局域网流量会被 VPN 接管。
- 电脑端监听 `0.0.0.0:8765`，但只接受当前局域网网段与本机请求；`/api/state`、二维码、设置等仅允许 `127.0.0.1`。
- 电脑开着 TUN 不影响本工具：手机直连电脑的局域网 IP，不会走 fake-ip。
- MagicOS 建议允许 LanLink 自启动、关闭电池优化，否则前台服务可能被系统清理。

## 构建

### Android

用 Android Studio 打开 `android/`（不要打开仓库根目录），Gradle JDK 选 21。
项目基线：Gradle 9.6.0、AGP 9.5.1（内置 Kotlin）、compileSdk 35、minSdk 29。命令行（`JAVA_HOME` 指向本机 JDK 21）：

```bash
cd android
gradlew.bat assembleDebug      # Windows
./gradlew assembleDebug        # macOS / Linux
```

产物：`android/app/build/outputs/apk/debug/app-debug.apk`

`assembleRelease` 需要 `android/keystore.properties`（本机签名配置，已被 git 忽略）或 `RELEASE_*` 环境变量；没有签名配置时 release 产物是 unsigned。

本机存在 `android/keystore.properties` 时，Android Studio 的 debug 构建也会使用同一 release keystore；因此本地 debug 包与 GitHub Release APK 在 `versionCode` 不降时可以直接互相覆盖安装。首次从旧的默认 debug 签名包切换仍需卸载一次。

## 发布

`VERSION` 是唯一版本源。只有 **Android 代码变化，或确实需要新 APK** 时，才升 `VERSION` 并推送与之一致的 tag（如 `v1.2.0`）。tag 会触发 `.github/workflows/release.yml`，用固定 release keystore 构建签名 APK，并把 `LanLink-<version>.apk` 发布到 Releases。CI 使用的 keystore 与密码只存在于 GitHub Secrets，不进入仓库。

**只改 `pc/` 或文档时：直接提交并 push `main`，不升 `VERSION`、不打 tag、不产生 APK Release。** 电脑端功能以 `main` 分支源码为准。

首次从本地 debug 包切换到 release 签名包需要卸载一次；之后保持同一 keystore / alias，即可覆盖升级。

### 目录

```
pc/       Windows 端（Python / FastAPI / 托盘）
android/  手机端（Kotlin / Compose）
VERSION   版本单一源头
```

---

# English

> LAN clipboard sync and file transfer without multicast, broadcast, or cloud.

**中文** · [English](#english)

---

## Features

- Copy on the PC and the phone receives it automatically; sending from phone to PC is one tap via a home-screen widget or Quick Settings tile.
- Two-way file transfer: drag and drop on the PC, share from the phone gallery/file manager, or pick a file in the app. Files land in `Internal storage/LanLink` on the phone (choose the folder once on first use; no Download fallback).
- QR pairing: the phone connects directly to the PC's LAN IP, so mDNS, multicast, and broadcast are not involved, and a TUN on the PC does not interfere.
- Token authentication; the PC only accepts requests from the current LAN subnet and localhost. Nothing goes through a cloud service.
- A foreground service keeps the phone connected, reconnects with exponential backoff, and supports phone and tablet at the same time.
- The PC side also includes a wireless-debugging helper: QR/pair-code pairing, mDNS plus IP/port discovery, and a connected-device list. It is independent of LanLink's own transfer features.

## Quick Start

### PC (Windows)

The PC side is Windows-only and runs from source; there is no packaged EXE. It requires Python 3.10+ (developed with 3.12) and does not use a venv:

```bash
pip install -r pc/requirements.txt
python pc/app.py --console
```

Or double-click `pc/run.vbs` to run in the tray without a console (requires `pythonw.exe` on `PATH`). Panel: `http://127.0.0.1:8765/`

If the phone cannot connect, click "添加规则" in the pairing card to allow TCP 8765 through Windows Firewall.

### Phone / Tablet

1. Download the APK from [Releases](https://github.com/JegXiao/lanlink/releases).
2. Open LanLink, scan the QR code on the PC panel (or enter the IP, port, and 6-digit pair code manually).
3. Grant notification and camera permissions.
4. Add the "Send clipboard" 1×1 widget or the Quick Settings tile.

## Configuration

| Item | Default |
|---|---|
| Port | `8765` |
| PC inbox | `D:\LanLink分享` (falls back to `%USERPROFILE%\Downloads\LanLink` when there is no D: drive) |
| Phone save location | `Internal storage/LanLink` (choose the folder once on first use; otherwise a private LanLink folder is used, never Download) |
| Config and token | `%APPDATA%\LanLink\config.json` |
| Log | `%APPDATA%\LanLink\lanlink.log` |

Manual pairing example: `192.168.1.10` / `8765` / the 6-digit pair code shown in the panel.

## Notes

- **Phone → PC always takes one tap.** Android 10+ only lets the default IME or the focused app read the clipboard. PC → phone is fully automatic.
- Clipboard history is hidden behind a "显示剪贴板传输记录" button in both the PC panel and the phone app.
- Quick Settings tile: **tapping sends the clipboard only** (transparent activity, no main UI); **long-press opens the app** through `ACTION_QS_TILE_PREFERENCES`. If an OEM still shows "App info", that OEM has not implemented the standard hook.
- When the PC receives a file it shows a Windows notification with an "打开文件夹" button that opens `D:\LanLink分享`.
- Explorer context menu supports multi-select: the item stays visible for multiple files and the dialog receives all of them.
- The PC panel's Settings has an "资源管理器右键菜单" toggle that adds "通过LanLink发送". On Windows 11, use "显示更多选项" first.
- Traffic is plaintext with a token. Use it only on a trusted LAN; the QR/pair code grants a token, and a leaked token grants clipboard and file access. Regenerate the pair code or token from the panel.
- If the phone runs a VPN such as FIClash, exclude `me.jegxiao.lanlink` from the VPN or LAN traffic will be captured.
- The PC listens on `0.0.0.0:8765` but only accepts the current LAN subnet and localhost; `/api/state`, the QR code, and settings are loopback-only.
- A TUN on the PC does not break LanLink: the phone connects to the PC's LAN IP directly, not through fake-IP.
- On MagicOS, allow LanLink to auto-start and disable battery optimization, otherwise the foreground service may be killed.

## Build

### Android

Open `android/` in Android Studio (not the repository root) and select Gradle JDK 21.
Baseline: Gradle 9.6.0, AGP 9.5.1 (built-in Kotlin), compileSdk 35, minSdk 29. Command line (`JAVA_HOME` pointing at JDK 21):

```bash
cd android
gradlew.bat assembleDebug      # Windows
./gradlew assembleDebug        # macOS / Linux
```

Output: `android/app/build/outputs/apk/debug/app-debug.apk`

`assembleRelease` needs `android/keystore.properties` (local signing config, git-ignored) or the `RELEASE_*` environment variables; without signing config the release output is unsigned.

## Release

`VERSION` is the single version source. Bump it and push a matching tag (for example `v1.2.0`) only when **Android code changes or a new APK is actually needed**. The tag triggers `.github/workflows/release.yml`, which builds a signed APK with the fixed release keystore and publishes `LanLink-<version>.apk` to Releases. The CI keystore and passwords live only in GitHub Secrets and are never committed.

**PC-only or docs-only changes: commit and push `main` only — do not bump `VERSION`, do not tag, and do not create an APK Release.** The PC side is distributed from the `main` branch source.

Switching from a local debug build to the release-signed build requires one uninstall; after that, keeping the same keystore/alias allows in-place upgrades.

### Layout

```
pc/      Windows side (Python / FastAPI / tray)
android/ Phone side (Kotlin / Compose)
VERSION  Single version source
```