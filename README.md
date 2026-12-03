# 壁纸轮换器 V0.30

Wallpaper Rotator 是一款适用于 Windows 的本地壁纸轮换工具。你可以把喜欢的图片导入壁纸库，预览它们在屏幕上的实际效果，再手动设置或定时轮换。图片会等比例完整显示，空余区域可选择边缘渐变或模糊。无需联网或登录。

## 启动

在 Windows x64 上完整解压下载包。电脑尚未准备好 Python 环境时：

1. 双击 `SetupRuntime.exe`，等待下载安装完成。升级已有版本时，先退出正在运行的壁纸轮换器，再运行新版安装器以补齐裁剪依赖。需要联网，并确保解压目录可写。
2. 双击 `WallpaperRotator.exe` 启动。安装器把嵌入式 Python、Pillow、PySide6 和裁剪依赖 安装到项目的 `runtime/`，无需设置系统 PATH。

已经配置 Python 3.12 或更新版本的开发者，也可以从项目目录执行：

```powershell
py -m pip install -r requirements.txt
```

双击 WallpaperRotator.exe。独立启动器优先使用随应用提供的 runtime\pythonw.exe，其次使用本机 Python。也可以直接运行 `py app\main.py`。

前端使用 PySide6 Essentials 中的 Qt Widgets。后端使用 Pillow 和 Windows API。点「查看当前壁纸」可回到已应用效果。侧栏可展开或收起，托盘菜单提供恢复窗口和退出程序。

每个 Windows 登录会话只运行一个实例。程序在托盘里时，再次双击 EXE 会恢复现有窗口。升级前请从托盘退出仍在运行的 V0.11 或更早的版本。

点击左栏「导入」或壁纸库里的「导入图片」进入导入页。选择来源文件夹后，下方会显示其中支持的图片。单击选中，按 Ctrl 可多选，双击查看大图。点击「加入壁纸库」或卡片右上角的爱心可导入。再次点击亮红爱心会移除库里的对应副本。

软件随附 `assets/sample.jpg`。启动后可在「我的壁纸」预览和应用它。内置壁纸条目不可移除，A/B 成品可单独删除和重新生成。如果库中已有同名文件，程序会给内置壁纸的副本另加序号。

副本保存在 `%LOCALAPPDATA%\WallpaperRotator\library`。同名副本追加序号，源文件保留原样。右键壁纸卡片或 A/B 成品，可以打开原图所在的文件夹。预览、手动应用与自动轮换都使用库里的副本。V0.16 及更早版本的导入没有记录来源路径，旧副本继续留在库中，但来源卡片不会自动显示星标。

在左栏底部打开「设置」，选择轮换方式、默认显示方式和间隔。首次启动暂停。默认显示方式用于自动轮换。点壁纸库里的原图卡片，可从下方选择 A（边缘渐变）或 B（边缘模糊），并在右侧预览与应用。成品名分别以 `-A.bmp` 和 `-B.bmp` 结尾。

导入时会按屏幕分辨率预生成 A、B 两种 BMP，归组存入项目根目录的 `cache/`。右侧预览和「设为壁纸」共用成品。回收站按钮删除单个版本。取消收藏则删除库内副本和该图的成品。来源目录始终只读。

A、B 槽位始终显示，点击空位可重新生成。切换到导入或设置等页面时，浮层会立即隐藏。

## 工作台

从左栏打开工作台，或在壁纸预览中点「加入到工作台」传入对应的原图副本。拖动裁剪框或输入宽、高、X、Y，选择比例按钮锁定或解锁。裁剪框始终在原图内部，锁定比例后仍能拖动四角缩放。

点「完成」后在来源目录另存，文件名形如 `图片_20261203001.jpg`。来源目录不可用时可选择保存目录。导入页会刷新以显示结果，裁剪图可按需导入。「工作台」的裁剪和导出逻辑位于 `app/image_tools/`，可以独立用于 Python 脚本。

「我的壁纸」与导入页均支持鼠标拖动框选。可在「我的壁纸」批量删除所选原图或成品。把图片拖入右侧预览下方的图标区域，可直接导入并生成成品。

标题栏最小化按钮将窗口收进 Windows 任务栏。点击 × 的行为可在设置中选择，默认收进系统托盘，也可设为直接退出。设置和日志位于 %LOCALAPPDATA%\WallpaperRotator。

## 重新编译启动器

在项目目录运行：

```powershell
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /target:winexe /win32icon:assets\wallpaper-rotator.ico /out:WallpaperRotator.exe Launcher.cs
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /target:winexe /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll /win32icon:assets\wallpaper-rotator.ico /out:SetupRuntime.exe SetupRuntime.cs
```

设置中的「在线壁纸」开关默认关闭。启用后可打开占位页，暂未接入站点。

应用图标采用 [Lucide Images](https://lucide.dev/icons/images)。许可证见 [assets/lucide-LICENSE.txt](assets/lucide-LICENSE.txt)。
删除及拖拽区同样使用 Lucide 图标。回收站图标的 Feather 许可见 [assets/feather-LICENSE.txt](assets/feather-LICENSE.txt)。
