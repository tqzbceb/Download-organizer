# 下载分类助手

Windows 桌面下载文件自动分类工具，搭配 Chrome/Edge 浏览器扩展实现下载即分类。

## 功能

- **自动分类** — 按文件扩展名将下载文件移动到分类文件夹（视频、音频、图片、文档等）
- **浏览器扩展** — Chrome/Edge 插件在下载时即路由到分类目录，完成后弹出系统通知
- **通知弹窗** — 下载完成后弹出系统级通知，按钮带图标，显示文件名和分类
- **多浏览器支持** — 支持 Edge/Chrome/Brave/Chromium，插件自动注册
- **自定义规则** — 可添加、编辑、删除、排序分类规则
- **系统托盘** — 最小化到托盘后台运行，支持开机自启

## 安装

### 桌面端

```bash
cd download_organizer
pip install -r requirements.txt
python main.py --tray
```

或双击 `启动后台.vbs` 无窗口启动。

### 浏览器扩展

1. 打开 `chrome://extensions`（Edge: `edge://extensions`）
2. 开启"开发者模式"
3. 点击"加载已解压的扩展程序"
4. 选择 `download_organizer/extension/` 目录

## 权限说明

浏览器扩展需要以下权限：

- `downloads` / `downloads.open`：读取下载完成事件、按规则修改下载保存路径，并支持从通知或弹窗打开文件。
- `notifications`：在下载完成后显示浏览器通知。
- `storage`：缓存分类规则和已通知的下载记录，避免重复提醒。
- `alarms`：定时同步桌面端规则并补偿浏览器下载事件遗漏。
- `host_permissions`：仅访问本机 `http://127.0.0.1:9876` 和 `http://localhost:9876`，用于和桌面端通信。

桌面端本地 API 只监听 `127.0.0.1`，并限制跨域请求来源为浏览器扩展。打开文件和打开文件夹接口只会解析已配置下载目录内的文件路径。

## 依赖

- Python 3.10+
- PyQt5
- watchdog

## 许可

MIT
