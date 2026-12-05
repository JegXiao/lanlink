# LanLink PC

Windows 端：局域网剪贴板同步 + 文件互传的本地服务与托盘程序。

## 用 PyCharm 打开

1. PyCharm → **Open** → 选择本目录 `lanlink/pc`（不要选仓库根目录）。
2. Interpreter 选系统 Python 3.12（本项目不使用 venv）。
3. 安装依赖：

```bash
pip install -r requirements.txt
```

4. 运行：

```bash
python app.py --console
```

或者双击 `run.vbs`（无窗口，托盘运行）。

## 文件

| 文件 | 作用 |
|---|---|
| `app.py` | 启动入口：选网卡、起 HTTP/WS 服务、托盘 |
| `server.py` | FastAPI 路由、token 鉴权、WebSocket、文件收发 |
| `clipboard.py` | Win32 剪贴板读写与轮询监听 |
| `netinfo.py` | 挑选局域网 IP，排除 TUN / 虚拟网卡 |
| `files.py` | 上传落盘、文件名净化、发件箱 |
| `tray.py` | 系统托盘菜单 |
| `firewall.py` | 一键添加 Windows 防火墙规则 |
| `autostart.py` | HKCU 开机自启 |
| `adb_watch.py` | 后台读取 SDK adb，面板显示无线调试设备 |
| `adb_pair.py` | 无线调试二维码/配对码配对、mDNS 扫描、端口扫描与 `adb connect` |
| `wireless_store.py` | 最近成功无线调试 IP:端口缓存（`%APPDATA%\LanLink`） |
| `panel/` | 本机面板（二维码、设备、历史、拖拽发送） |

## 运行时数据

- 配置与 token：`%APPDATA%\LanLink\config.json`
- 日志：`%APPDATA%\LanLink\lanlink.log`
- 收件箱：`D:\LanLink分享`（没有 D 盘时回退到 `%USERPROFILE%\Downloads\LanLink`）
- 发件箱临时文件：`%APPDATA%\LanLink\outbox`（24 小时清理）
- 无线调试最近成功端口：`%APPDATA%\LanLink\wireless_endpoints.json`

收到文件时会在 Windows 通知中心弹出“收到文件”，带文件名和“打开文件夹”按钮；点击按钮或通知本体都会打开收件箱。

## 电脑显示名

面板 → 设置 → “电脑显示名” → 保存。二维码、手机连接页和已连接设备会同步更新（手机端需要新版本才会实时收到 `pc-name` 推送）。

## 资源管理器右键菜单

面板 → 设置 → 勾选“资源管理器右键菜单”。之后在文件上右键：

**通过LanLink发送** → 弹窗选择手机/平板 → 发送。

Windows 11 默认菜单可能收起了旧式菜单项，需要先点“显示更多选项”（或 Shift+F10）。

## 面板主题

面板右上角有 **亮 / 暗 / 跟随主题** 三个按钮，选择保存在浏览器 `localStorage`（键名 `lanlink-theme`）。选择“跟随主题”时会实时响应 Windows 的明暗模式变化。

## 开发辅助：无线调试

面板底部的“开发辅助”区域与 Android Studio 的无线调试配合使用，和 LanLink 的配对、剪贴板、文件传输互不影响：

- **二维码配对**：点“生成配对二维码”，在手机“无线调试 → 使用二维码配对设备”中扫描。二维码由 SDK 的 `adb pair --qr` 生成；首次使用可能弹出 Windows 防火墙授权，请允许 adb。
- **配对码**：在手机“使用配对码配对设备”弹窗里读取 IP、配对端口和 6 位码，填入面板后配对。成功后会自动通过 mDNS、最近成功端口和 adb 已知地址查找连接端口；找不到时用“扫描局域网”“扫描端口”或手动填入手机无线调试主页面上的 IP + 连接端口。
- **扫描 / 连接**：扫描使用 mDNS（`zeroconf`）并合并 adb 已知的 `IP:端口` 和最近成功端口缓存；后台每 30 秒还会重试一次 mDNS，端口不变时通常会自动恢复。也可以手动输入 IP 和连接端口后点“连接”。
- **端口扫描**：输入手机 IP 后扫描 30000–61000，再对开放端口逐个执行 `adb connect` 分类；找到可用端口会自动连接。扫描是 mDNS 不稳定时的兜底，耗时约 20–40 秒。
- **错误区分**：TCP 不可达、配对端口/未配对、offline、unauthorized 会分别提示；不会把“TCP 通但 adb 握手失败”误当成普通连接失败。
- **修复按钮**：“断开重连”会断开所有无线 adb transport 后重新发现；“清缓存”清空最近端口缓存；“重置 adb”还会重启 adb server（可能影响 Android Studio 调试，操作前会确认）。
- **已连接**：每 4 秒读取一次 Android SDK 的 `adb devices -l`，按硬件序列号去重（USB/mDNS/`(2)` 重复项只保留一个），显示型号、状态和序列号。
- 面板显示当前 adb 版本；设备列表中的 `198.18.x.x` 是 VPN/TUN 虚拟地址，不能作为连接目标，请使用设备的局域网 IP。

优先使用 Android SDK 的 `platform-tools/adb.exe`，避免 PATH 里版本不同的 adb 重启 adb server、影响 Android Studio 的调试连接。找不到 adb 时，检查 SDK 的 platform-tools 是否安装；依赖变更后重新执行 `pip install -r requirements.txt`。

## 说明

- 服务监听 `0.0.0.0:8765`，但只接受来自当前局域网网段或本机的请求；token 只在本机面板展示。
- 首次使用若手机连不上，点面板里的“添加规则”放行防火墙。
- 手机 VPN（如 FIClash）需把 LanLink 排除，或允许局域网访问。