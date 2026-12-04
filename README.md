# 车影 · CarPlay IPTV 播放器

[![Platform](https://img.shields.io/badge/platform-iPhone%20%7C%20iPad%20%7C%20CarPlay-blue)](https://apps.apple.com/us/app/%E8%BD%A6%E5%BD%B1iptv/id6838970147)
[![iOS](https://img.shields.io/badge/iOS-16%2B-lightgrey)](https://apps.apple.com/us/app/%E8%BD%A6%E5%BD%B1iptv/id6838970147)
[![Version](https://img.shields.io/badge/version-1.0.4-brightgreen)](https://apps.apple.com/us/app/%E8%BD%A6%E5%BD%B1iptv/id6838970147)
[![TestFlight](https://img.shields.io/badge/TestFlight-限100人-orange)](https://testflight.apple.com/join/rh8SVECj)
[![License](https://img.shields.io/badge/license-MIT-green)](#许可)

一个为 **CarPlay 车机场景**打造的 IPTV / 视频播放器，同时支持 iPhone 本机使用。导入你自己的 M3U / M3U8 播放列表，即可在手机上和车机屏幕上浏览频道、选台播放。

> **车影只是一个播放器，不内置、不提供、不分发任何频道或影视内容。** 请只导入你有权使用的播放列表与视频源，并遵守当地法律法规。

## 下载与体验

| 方式 | 说明 |
| --- | --- |
| **App Store（美区）** | [车影IPTV · App Store](https://apps.apple.com/us/app/%E8%BD%A6%E5%BD%B1iptv/id6838970147) — 正式版已上架（$4.99）， bundle id `com.eeuse.cheying` |
| **TestFlight 测试** | [点击加入测试](https://testflight.apple.com/join/rh8SVECj)（**限 100 人**，满员后需等官方扩容） |
| **演示播放列表** | [cheying-demo.m3u8](https://raw.githubusercontent.com/huigege886/cheying-demo/main/cheying-demo.m3u8) — 审核/体验用的公开测试源，含 Apple、Mux、Google 等公开示例流 |

> 正式版目前上架于美区 App Store，其他地区陆续开放。TestFlight 名额有限，先到先得，测试版功能可能与正式版略有差异。

## 功能介绍

### 手机端（iPhone）

- **播放列表**：添加 / 删除 / 开关多个 M3U · M3U8 订阅源，本地持久化；支持链接、文件、粘贴文本多种导入方式。
- **频道浏览**：按 `group-title` 分组，搜索频道名或分组，多源自动去重；支持单列列表 ⇄ 双列宫格切换。
- **播放器**：AVPlayer 原生播放 HLS / M3U8，VLC 内核兜底兼容更多格式；支持 AirPlay、画中画、后台音频、倍速、比例切换。
- **秒换台**：后台预加载相邻频道，来回切台接近秒开。
- **收藏与 EPG**：频道收藏持久化、独立收藏页；支持 XMLTV 电子节目单。
- **浏览器**：内置网页浏览器，自动检测页面可播地址，一键用原生播放器打开。
- **投屏**：支持将视频推送到电视 / 兼容接收端播放。
- **iCloud 同步**：播放列表、收藏等数据跨设备同步。
- **外观**：深色 / 浅色模式、主题色切换。

### CarPlay 车机端

- **官方模板 + 自绘界面**：车机首页、收藏、设置走 CarPlay 官方模板；浏览器等官方模板装不下的界面用半透明玻璃质感自绘窗口呈现。
- **频道分组浏览**：车机屏按分组展示频道，支持收藏置顶、频道缩略图。
- **车机播放器**：上一台 / 下一台、播放暂停、节目单、画面比例一键切换；方向盘按键换台。
- **车机浏览器**：APTV 同款顶部工具栏（关闭 / 后退 / 主页 / 地址栏 / 刷新 / 收藏 / 全屏 / 更多），可播放页面内视频。
- **界面模板**：多套车机界面配色模板（曜石黑免费，冰川蓝 / 暮光紫 / 暖阳橙 / 薄荷青 / 云瓷白为 Pro 专属），手机端选择、车机实时同步；后续持续更新更多不同布局的模板。
- **mini 播放器**：切到别的界面时角落常驻播放控制。

### 车影 Pro（买断制内购）

> 关于价格：App 本身为**付费下载**（美区 $4.99），下载后 Pro 功能另需**一次性买断内购**（¥38）。

一次性买断，永久解锁：车机浏览器、无限制频道、投屏，以及全部 Pro 界面模板。未购买 Pro 的用户每组频道可浏览前 30 个，车机保持默认样式。

## 更新日志

> 更新至 2026-12-04。以下版本记录根据工程提交历史整理；版本号与构建号不连续属正常情况。

### Version 1.0.4（构建 6）

**2026-12-04**

- 【新增】车影 Pro 买断制内购：车机浏览器、投屏、无限制频道、Pro 界面模板统一接入。
- 【新增】车机界面模板系统：6 套配色模板（1 免费 + 5 Pro），手机设置页选择、车机实时同步。
- 【新增】网页可播地址检测：工具栏红色角标显示当页可播地址数量，点击选流原生播放。
- 【新增】车机浏览器顶部工具栏（APTV 同款）：关闭 / 后退 / 主页 / 地址栏 / 刷新 / 收藏 / 全屏 / 更多，3 秒淡出、点屏唤起。
- 【新增】官方 CarPlay 视频通道声明（Video in the Car）与横版推荐卡片、mini 播放器进度同步。
- 【优化】自绘页面改为 27.2.1 官方模板同款玻璃质感：渐变底 + 半透卡 + 高光 + 折射边。
- 【优化】浏览器工具栏精致化：高度收紧、图标缩小、间距优化。
- 【修复】真车 CarPlay 崩溃：移除 `CPTabBarTemplate` 中违规的 `CPMapTemplate` 导航 tab（validateTemplates 崩溃）。
- 【修复】VLC 主线程销毁触发 Watchdog 崩溃：改为 App 生命周期单例。
- 【修复】iOS 26.4 新 API 可用性编译错误。

### Version 1.0.3

**2026-12-03**

- 【新增】CarPlay 导航模板（CPMapTemplate + CPManeuver）与转向引导（导航权限申请用）。
- 【新增】车机端 Pro 完整购买页、更多页入口收口。
- 【新增】手机版频道页单列 ⇄ 双列宫格切换、台标样式。
- 【新增】模拟器 CarPlay 玻璃 UI 预览模式。
- 【优化】iOS 26 Liquid Glass 全页面统一改造、深浅模式自适应。
- 【修复】车机浏览器全屏放大、悬浮按钮隐藏、多种宽屏布局问题。
- 【修复】构建上传失败（90062/90186）：新开 1.0.4 轨道解决。

### Version 1.0.1

**2026-11-30**

- 【新增】首个 TestFlight 公开版本。
- 【新增】评价入口跳转 App Store 写评论页。
- 【优化】浏览器起始页改为白卡三列布局。
- 【修复】多轮构建上传与编译稳定性问题。

### Version 1.0

**2026-11**

- 【新增】首版上线：M3U / M3U8 播放列表、频道分组、收藏、EPG、AirPlay、画中画、后台音频。
- 【新增】CarPlay 车机场景：官方模板频道列表、选台播放。
- 【新增】iCloud 同步、深浅主题、主题色切换。

## 隐私与免责声明

- **隐私**：播放列表、收藏、历史记录均保存在你的 iPhone 本地（可选 iCloud 同步），无需注册账号。
- **内容**：车影不包含任何频道、影视或其他内容，仅播放用户自行导入的合法来源。请只访问你有权使用的内容。
- **CarPlay 视频**：车机屏幕上的视频仅供停车时使用。行驶中请关闭画面、仅听声音，遵守交通法规。实际视频显示取决于 iOS 版本、车型及 Apple 政策。
- Apple、CarPlay 为 Apple Inc. 商标。

## 许可

MIT License © huigege886
