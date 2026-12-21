# KimIgnore 轻量 Android 投喂端 (原生 Kotlin)

零重型第三方库依赖（打包体积约 2~3 MB），专注于**手机看电子书/浏览时一键系统分享文字或书页截图 + 离线暂存队列 + 回家连 Wi-Fi / Tailscale 自动直连电脑入库**。

## 核心特性
1. **接入安卓系统「分享」菜单 (`ACTION_SEND`)**：在微信读书、Kindle、浏览器选中一段话或刚截完书页图，点「分享 → KimIgnore 快投」即自动填入。
2. **离线队列防丢**：在地铁/外出时照样随手投喂，自动存入手机本地队列；回家连上同一 Wi-Fi 后点右上角「同步队列」一键冲刷进电脑端 `POST /api/v1/inbox`。
3. **零云端费用**：完全私有直连你自己的电脑（支持局域网 IP 或 Tailscale 私有组网），通过 `X-Kim-Token` 鉴权。

## 如何打包安装 APK
1. 用 **Android Studio** 直接打开本 `android/` 目录；
2. 等待 Gradle 同步完成后，点击菜单 `Build → Build Bundle(s) / APK(s) → Build APK(s)`；
3. 将生成的 `app-debug.apk` 发送到手机安装；
4. 在电脑端 KimIgnore 右上角「设置」中勾选**启用局域网 Token 校验**并重启 `start.bat`，将显示的局域网地址（如 `http://192.168.x.x:8765`）与 `X-Kim-Token` 填入 App 底部即可。

> **免装 Android Studio 替代方案（今天就能直接用）**：  
> 在 PC 端「设置」勾选启用局域网并重启后，直接把里面生成的**手机快投地址（`/?mode=mobile&token=...`）**发到手机浏览器打开并「添加到主屏幕」，即可立即获得支持离线队列的 PWA 手机快投端！
