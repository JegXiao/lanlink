# LanLink Android

荣耀手机/平板上的一次点击剪贴板发送 + 文件互传客户端。

## 用 Android Studio 打开

1. Android Studio → **Open** → 选择本目录 `lanlink/android`（不要选仓库根目录）。
2. **Gradle JDK 必须选 21**：Settings → Build, Execution, Deployment → Build Tools → Gradle → Gradle JDK。
   项目基线是 **Gradle 9.6.0 + AGP 9.5.1 + Java 21**；AGP 9 已内置 Kotlin，不再需要
   `org.jetbrains.kotlin.android` 插件（Compose 编译器插件 2.2.10 仍保留）。
   本机需安装 Temurin JDK 21，并在 Gradle JDK 面板选中它。如果 Studio 把
   `.idea/gradle.xml` 改回别的值，以 Gradle JDK 面板里选中的 21 为准。
3. Sync Project。依赖从 `google()` / `mavenCentral()` 拉取。
4. 在 `android/local.properties` 写入 `sdk.dir=<你的 Android SDK 路径>`（该文件已被 git 忽略）。
5. 首次使用：应用会引导选择**内部存储/LanLink**文件夹（没有就新建）。选择一次后，收到的文件默认保存到这里；不再回退到 `Download/LanLink`。

## 本地 debug 也使用 release 签名

`android/keystore.properties` 存在时，Android Studio 的 **debug** 构建也会使用同一个 release keystore：

- Android Studio Run 安装的 debug 包与 GitHub Release APK 使用相同包名、相同签名；`versionCode` 不降时可以直接互相覆盖安装。
- `keystore.properties` 已被 git 忽略，不会进入仓库；不要提交或分享。
- 没有该文件时，debug 回退到系统默认 debug 签名，无法与 release APK 覆盖安装。
- 首次从旧的「默认 debug 签名」包切换到 release 签名包，仍需卸载一次；之后 debug/release 可以互相覆盖。

## 命令行构建

```bash
# Windows CMD / PowerShell
set JAVA_HOME=<你的 JDK 21 路径>
gradlew.bat assembleDebug

# macOS / Linux
JAVA_HOME=<你的 JDK 21 路径> ./gradlew assembleDebug
```

APK：`app/build/outputs/apk/debug/app-debug.apk`

## 版本基线

| 项 | 值 |
|---|---|
| Gradle | 9.6.0（wrapper，带 SHA-256 校验） |
| AGP | 9.5.1（AGP 9 内置 Kotlin 2.2.10，移除 `org.jetbrains.kotlin.android`） |
| Compose 编译器 | 2.2.10（`org.jetbrains.kotlin.plugin.compose`） |
| Gradle JDK | Temurin 21 |
| compileSdk / targetSdk / minSdk | 35 / 35 / 29 |
| Compose BOM | 2024.12.01 |
| R8 | 当前 `optimization.enable = false`；`src/main/keepRules/rules.keep` 已放 `-dontrepackage`，真机验证后再开启 |

## 结构

| 包 | 作用 |
|---|---|
| `net/LanLinkClient.kt` | WebSocket、自动重连、剪贴板、上传/下载 |
| `service/LanLinkService.kt` | 前台服务（dataSync），常驻连接 |
| `ui/AppRoot.kt` | Compose 界面：连接/剪贴板/文件/设置 |
| `clip/SendClipActivity.kt` | 透明 Activity，抢焦点读剪贴板后发送 |
| `share/ShareReceiverActivity.kt` | 系统分享目标（文字/文件） |
| `widget/SendClipWidget.kt` | 1×1 桌面小组件“发送剪贴板” |
| `tile/SendClipTileService.kt` | 快捷设置磁贴 |
| `util/FileSaver.kt` | 保存到设置里选定的 SAF 文件夹（默认 `内部存储/LanLink`）；未选择时暂存到应用专属 LanLink，不使用 Download |

## 连接修复 / 全局开关 / 更新

- 设置 → **LanLink 运行**：关闭后停止前台服务、通知、自动重连和小组件/磁贴发送；配对、token、保存位置等设置保留。打开后自动重新启动服务。
- 设置 → **连接修复**：
  - “断开重连”：重新建立 WebSocket。
  - “清缓存并重连”：清空剪贴板历史、传输记录、待接收文件和 `cacheDir`，保留配对。
  - “重置连接状态”：重置连接状态并重新启动服务。
- 设置 → **版本更新**：从 GitHub `JegXiao/lanlink` 的 latest Release 检查新版本，下载 APK 后打开系统安装器。首次需要在系统设置里允许 LanLink 安装未知应用。
  - 若 App 内访问 GitHub API 失败，可直接点 **在浏览器中打开**：固定打开 `https://github.com/JegXiao/lanlink/releases/latest`，先确认版本，再手动下载；不会直接打开 APK 下载链接。
  - 本机存在 `android/keystore.properties` 时 debug 与 release 同签名，可以直接互相覆盖；没有该文件时 debug 回退默认签名，安装 release 包需先卸载 debug。
  - 下载文件只放在 `cacheDir/updates`，不会进入仓库或公共存储。

## 已知限制

- Android 10+ 只允许有焦点的应用读剪贴板，所以手机→电脑是**一次点击**（小组件/磁贴/分享），无法零点击。
- 快捷设置磁贴：**点击只发送剪贴板**（透明 Activity，不打开主界面）；**长按通过 `ACTION_QS_TILE_PREFERENCES` 打开 App**。个别 OEM 若仍进“应用信息”，是该系统未实现标准入口。
- 桌面 1×1 小组件：可自由缩放，图形始终 1:1 居中（多余区域透明）；点击只发送剪贴板。
- 明文 HTTP/WS + token，仅在可信局域网使用。
- 首次安装需允许通知权限；MagicOS 建议关闭电池优化、允许自启动。
- 手机开着 VPN 时，请在 FIClash 的应用分流里排除 `me.jegxiao.lanlink`。
- 收到的文件保存位置通过 SAF 授权；换文件夹需要重新选择一次。