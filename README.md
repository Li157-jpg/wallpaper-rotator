# 壁纸轮换器 V0.13

## 启动

在 Windows 安装 Python 3.10 或更新版本。在本目录运行：

```powershell
py -m pip install -r requirements.txt
```

双击 WallpaperRotator.exe。独立启动器优先使用随应用提供的 runtime\pythonw.exe，其次使用本机 Python。也可以直接运行 `py app\main.py`。

前端使用 PySide6 Essentials 中的 Qt Widgets。后端使用 Pillow 和 Windows API。在图片库选中卡片可预览，点「设为壁纸」才应用。点「查看当前壁纸」可回到已应用效果。侧栏可展开或收起。关闭或最小化窗口后可通过托盘恢复，也可从托盘退出。

每个 Windows 登录会话只运行一个实例。程序在托盘里时，再次双击 EXE 会恢复现有窗口。升级前请从托盘退出仍在运行的 V0.11 或更早的版本。

在设置页选择图片文件夹、轮换方式和间隔。首次启动暂停。普通「填充」使用 Windows 的背景显示设置，请在「设置 → 个性化 → 背景」里选择「填充」。边缘渐变由程序生成单屏成品。GIF 会跳过。设置和日志位于 %LOCALAPPDATA%\WallpaperRotator。

交给 Windows 的成品 BMP 保存到项目根目录的 `cache/`。同一张原图、显示方式和屏幕尺寸下会复用成品，原图更新后会生成新的缓存文件。缓存跨重启保留，图片越多占用的磁盘空间越多。

## 重新编译启动器

在项目目录运行：

```powershell
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /target:winexe /out:WallpaperRotator.exe Launcher.cs
```
