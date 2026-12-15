# iPhone 位置工作室

一个带地图的可视化「iPhone 模拟定位」工具：点地图、搜地点、拖图钉，坐标实时下发到连接的 iPhone。

底层用的是开源项目 [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) 的
`developer dvt simulate-location`，走苹果官方的开发者镜像 + DVT 通道，**不需要越狱**，
**不需要管理员权限**，也不依赖 Xcode。

---

## 功能

- 高德标准图 / 卫星图 / OpenStreetMap 三种底图，中文地名友好
- 点击地图选点、拖动图钉微调、实时显示 WGS-84 与 GCJ-02 两套坐标
- 地名搜索（OpenStreetMap Nominatim，失败自动回退高德网页接口）
- 一键「应用到手机」/「还原真实位置」，可开启「点地图立即生效」
- 自动处理中国区坐标偏移（GCJ-02 / BD-09 / WGS-84 互转）
- 收藏常用地点（保存在本地浏览器）
- 设备卡片：机型、iOS 版本、连接通道、开发者模式状态
- 一键让 iPhone 显示「开发者模式」开关（iOS 16+）

---

## 环境要求

| 项目 | 要求 |
|---|---|
| 系统 | Windows 10 / 11（macOS、Linux 理论上也可，把 .bat 换成 shell 命令即可） |
| Python | 3.10 及以上 |
| Apple 驱动 | 桌面版 iTunes 或「Apple 设备」应用（提供 usbmuxd 服务） |
| iPhone | iOS 12 ~ 最新；iOS 16+ 需要开启开发者模式 |
| 网络 | 首次挂载开发者镜像需要联网（从 Apple 服务器下载） |

---

## 快速开始

1. **双击 `启动.bat`**。首次运行会自动创建 `.venv` 并安装依赖（约 2~5 分钟）。
2. 用数据线连接 iPhone，解锁，手机上点「信任」并输入密码。
3. 左侧设备卡片出现 UDID 后点「连接」。
   - 首次连接会下载开发者镜像，慢的话等 1~3 分钟。
   - iOS 16+ 若提示开发者模式未开启：点卡片里的「让 iPhone 显示『开发者模式』开关」，
     然后去 iPhone「设置 → 隐私与安全性 → 最底部 → 开发者模式」打开并重启确认。
4. 在地图上点选位置 → 点「应用到手机」。
5. 用完点「还原真实位置」再关闭程序（直接关窗口也会断开模拟）。

也可以手动启动：

```bash
pip install pymobiledevice3 pywebview
python app.py            # 有 pywebview 开原生窗口，否则自动用浏览器
python app.py --browser  # 强制浏览器
python app.py --port 8899
```

---

## 无线使用（iOS 17+，不用数据线）

第一次仍要插一次数据线做「引导配对」（手机上不会弹窗），之后就可以拔线：

1. 插线 → 设备卡切到 **「Wi-Fi 无线」** → 点 **「引导配对（需插 USB）」**
   成功后生成 `%USERPROFILE%\.pymobiledevice3\remote_<UDID>.plist`
2. 拔线，让手机和电脑连**同一个局域网**（别开 AP 隔离）
3. 点「无线连接」，首次约 5~10 秒

原理是 iOS 17+ 的 **RemotePairing**（Bonjour 发现 + 用户态 RSD 隧道），和 Xcode「通过网络连接」是同一套机制。

注意：

- iOS 16 及以下没有 RemotePairing，只能用 USB
- 手机要保持解锁亮屏；Windows 防火墙需放行 Python 的 mDNS（UDP 5353）
- 首次挂载开发者镜像（约 16MB）要走无线，会慢一些，之后走手机本地缓存

等价命令：

```bash
pymobiledevice3 lockdown remotepairing --pair          # 插线时执行一次
pymobiledevice3 developer dvt simulate-location set --remotepairing -- 31.230416 121.473701
```

## 浏览器打不开时：用原生窗口

程序有多级兜底：原生窗口 → Edge 独立窗口 → Edge 普通窗口 → 浏览器 → **tkinter 原生窗口**。

如果 Edge 在这台机器上渲染异常（白屏 / 灰屏 / 标题是 `127.0.0.1_/`），直接双击：

- **`启动(原生窗口).bat`** —— 完全不依赖浏览器，功能一致（连接、输坐标、应用、还原、日志），只是没有地图
- 或命令行：`python app.py --tk`

想恢复网页版：正常双击桌面快捷方式，或在原生窗口里关掉后用 `启动.bat`。

## 界面说明

- **标准 / 卫星**：高德瓦片（GCJ-02），国内加载快
- **OSM**：OpenStreetMap（WGS-84），国内可能较慢
- 底部坐标条同时显示 WGS-84 和 GCJ-02，点 ⧉ 可复制
  （从高德复制的坐标请把输入坐标系切到 GCJ-02，程序会自动换算）
- 「点地图立即生效」：勾选后拖动/点击地图会直接下发，适合边走边调

---

## 常见问题

**双击桌面快捷方式没反应 或 提示「Windows 已保护你的电脑」**

- 快捷方式已改为直接调用 `.venv\Scripts\pythonw.exe`（有 Python 官方数字签名），**不会再触发 SmartScreen**。
- 只有直接双击 `iPhone位置工作室.exe` 时才会提示「未知发布者」——那是正常的，点「更多信息 → 仍要运行」即可，或干脆用桌面快捷方式。

程序会依次尝试：原生窗口 → Edge 独立窗口 → Edge 普通窗口 → 弹窗给出访问地址。



程序会依次尝试：原生窗口 → Edge 独立窗口 → Edge 普通窗口 → 弹窗给出访问地址。
都失败时通常是**默认浏览器关联坏了**（例如卸载过 360 浏览器，注册表仍指向 `SLBrowserHTML`）。

- 临时：双击目录里的 **`打开界面.bat`**（或 Win + R 运行 `msedge http://127.0.0.1:8720/`）
- 彻底：设置 → 应用 → 默认应用 → Web 浏览器，重新选 Edge
- 排查：看 `.data\app.log` 最后几行

**提示「未检测到 Apple 驱动服务 / usbmuxd」**

没有装 Apple 的移动设备驱动，二选一：

- **桌面版 iTunes**（apple.com.cn）：装完会有 Windows 服务 `Apple Mobile Device Service`，确认它是 Running；
- **Microsoft Store 的「Apple 设备」**（本项目的实测环境就是它）：没有这个服务，靠 `AppleMobileDeviceProcess.exe` 进程工作，任务管理器里能看到即可。

装好后重新插拔数据线，iPhone 上会弹「要信任此电脑吗」。

**卡在「正在建立用户态隧道」**
iOS 17.0~17.3 的设备走 RemotePairing 兜底，需要在同一 Wi-Fi 下；
iOS 17.4+ 直接走 USB。多等一会儿或换一根原装数据线。

**卡在「正在准备开发者镜像」**
首次要从 Apple 服务器拉 DDI，国内可能很慢。可以挂着等，或先在另一台设备上成功一次
（镜像会缓存在 `%USERPROFILE%\.pymobiledevice3`）。

**连上后位置没变**
1. 手机必须解锁状态；
2. iOS 16+ 必须开启开发者模式；
3. 打开「地图 / 查找 / 微信」等应用重新获取定位，或先「还原真实位置」再应用一次。

**关掉程序后定位还在假位置？**
正常情况下关闭窗口会断开 DVT 会话并自动恢复。若仍异常，重启手机即可。

**iOS 16 以下能用吗？**
能。iOS 12~15 走传统 lockdown 通道，不需要开发者模式（但需要挂载开发者镜像）。

---

## 工作原理

```
界面(Leaflet 地图) ──HTTP──> 本地服务(127.0.0.1) ──asyncio──> pymobiledevice3
                                                              ├─ usbmuxd（USB 配对）
                                                              ├─ 用户态隧道（iOS 17+，免 admin）
                                                              ├─ 自动挂载开发者镜像 DDI
                                                              └─ DVT LocationSimulation 通道
```

坐标始终以 **WGS-84** 发送给设备；GCJ-02 只用于高德底图渲染，避免中国区偏移。

---

## 从源码运行 / 二次开发

```bash
git clone <repo-url>
cd iphone-location-studio
python -m venv .venv
.venv\Scripts\pip install pymobiledevice3 pywebview
.venv\Scripts\python app.py
```

仓库里**没有**提交第三方前端库和构建产物（`.venv/`、`web/vendor/`、`*.exe`、`icon.ico` 都在 `.gitignore` 里），原因是体积。补齐方式：

| 需要什么 | 命令 |
|---|---|
| 离线地图库（可选，缺省自动走 CDN） | `powershell -File tools\fetch-vendor.ps1` |
| 生成图标 | `powershell -File tools\make-icon.ps1` |
| 编译启动器 exe | `powershell -File tools\build-exe.ps1` |

### 目录结构

```
app.py                 启动入口（本地服务 + 原生窗口）
backend/device.py      设备会话：隧道 / DDI / DVT 全在这里
backend/geo.py         坐标转换 + 地名搜索
backend/server.py      127.0.0.1 本地 API + 静态文件
web/                   地图界面（Leaflet + 高德/OSM 瓦片）
tools/                 图标、exe、vendor 的构建脚本
```

## 声明

- 仅供学习、测试与个人调试使用。模拟定位可能违反部分 App 的用户协议，请自行判断使用场景。
- 本项目不修改系统文件、不越狱、不上传任何数据，所有通信只发生在 `127.0.0.1` 与本机 USB 设备之间。

## 许可证

[MIT](LICENSE) © 2026 Aquatcc
