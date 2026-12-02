using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Security.Cryptography;
using System.Threading;
using System.Windows.Forms;

internal static class SetupRuntime
{
    private const string Title = "Wallpaper Rotator 运行环境安装";

    private static readonly string[][] Packages = {
        new[] { "Python 3.14.10",
            "https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip",
            "90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159" },
        new[] { "Pillow 12.2.0",
            "https://files.pythonhosted.org/packages/cd/8b/601e6566b957ca50e28725cb6c355c59c2c8609751efbecd980db44e0349/pillow-12.2.0-cp314-cp314-win_amd64.whl",
            "4e6c62e9d237e9b65fac06857d511e90d8461a32adcc1b9065ea0c0fa3a28150" },
        new[] { "Shiboken 6.11.3",
            "https://files.pythonhosted.org/packages/ec/f7/db1cb2ce128d5b7d5397cafdf666520db4466cf41d9c04aa7cb299341051/shiboken6-6.11.3-cp310-abi3-win_amd64.whl",
            "1d38919492d08417b7579ad077bc81110d05183d21eb21d66316bc556140a8a3" },
        new[] { "PySide6 6.11.3",
            "https://files.pythonhosted.org/packages/10/02/24eeb84caf10de98e366a2e536abf8e66b23a90c72553ccb3d77acef2dfd/pyside6_essentials-6.11.3-cp310-abi3-win_amd64.whl",
            "ea61687d2c27f8cc7a851c259481be1001dbffa3bebacea4491d9905e7a5d0cf" }
    };

    [STAThread]
    private static int Main(string[] args)
    {
        string directory = AppDomain.CurrentDomain.BaseDirectory;
        if (args.Length == 1 && args[0] == "--quiet")
        {
            try
            {
                Install(directory, delegate { });
                return 0;
            }
            catch (Exception error)
            {
                try { File.WriteAllText(Path.Combine(directory, "setup-runtime.log"), error.ToString()); }
                catch (IOException) { }
                return 1;
            }
        }

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        using (Form window = new Form())
        using (BackgroundWorker worker = new BackgroundWorker())
        {
            window.Text = Title;
            window.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            window.StartPosition = FormStartPosition.CenterScreen;
            window.FormBorderStyle = FormBorderStyle.FixedDialog;
            window.MaximizeBox = false;
            window.ClientSize = new Size(420, 112);
            Label status = new Label { Left = 18, Top = 16, Width = 384, Height = 45 };
            ProgressBar bar = new ProgressBar {
                Left = 18, Top = 68, Width = 384, Height = 16,
                Style = ProgressBarStyle.Marquee
            };
            window.Controls.Add(status);
            window.Controls.Add(bar);
            status.Text = "正在准备运行环境…";
            int result = 0;
            worker.WorkerReportsProgress = true;
            worker.ProgressChanged += delegate(object sender, ProgressChangedEventArgs change) {
                status.Text = (string)change.UserState;
            };
            worker.DoWork += delegate {
                Install(directory, message => worker.ReportProgress(0, message));
            };
            worker.RunWorkerCompleted += delegate(object sender, RunWorkerCompletedEventArgs completed) {
                if (completed.Error == null)
                    MessageBox.Show(window, "运行环境已就绪。请打开 WallpaperRotator.exe。",
                        Title, MessageBoxButtons.OK, MessageBoxIcon.Information);
                else
                {
                    result = 1;
                    MessageBox.Show(window, completed.Error.Message, Title,
                        MessageBoxButtons.OK, MessageBoxIcon.Error);
                }
                window.Close();
            };
            window.Shown += delegate { worker.RunWorkerAsync(); };
            window.FormClosing += delegate(object sender, FormClosingEventArgs close) {
                close.Cancel = worker.IsBusy;
            };
            Application.Run(window);
            return result;
        }
    }

    private static void Install(string directory, Action<string> progress)
    {
        if (!Environment.Is64BitOperatingSystem)
            throw new InvalidOperationException("此安装器需要 64 位 Windows。");
        if (!File.Exists(Path.Combine(directory, "app", "main.py")))
            throw new FileNotFoundException("找不到应用文件。请完整解压项目后再运行此安装器。");
        string runtime = Path.Combine(directory, "runtime");
        using (Mutex installation = new Mutex(false, @"Local\WallpaperRotator.RuntimeSetup"))
        {
            bool ownsMutex;
            try { ownsMutex = installation.WaitOne(0); }
            catch (AbandonedMutexException) { ownsMutex = true; }
            if (!ownsMutex)
                throw new InvalidOperationException("已有一个运行环境安装器正在运行。");
            try { InstallLocked(directory, runtime, progress); }
            finally { installation.ReleaseMutex(); }
        }
    }

    private static void InstallLocked(string directory, string runtime, Action<string> progress)
    {
        if (Directory.Exists(runtime))
        {
            if (Verify(runtime))
                return;
            throw new InvalidOperationException("已有的 runtime 无法运行。请先将该文件夹移到别处，再运行安装器。");
        }

        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        string work = Path.Combine(directory, ".runtime-setup-" + Guid.NewGuid().ToString("N"));
        string staging = Path.Combine(work, "runtime");
        string libraries = Path.Combine(staging, "packages");
        Directory.CreateDirectory(libraries);
        try
        {
            using (WebClient client = new DownloadClient())
            {
                for (int index = 0; index < Packages.Length; index++)
                {
                    string[] package = Packages[index];
                    progress("正在下载和安装 " + package[0] + "…");
                    string archive = Path.Combine(work, "download.zip");
                    client.DownloadFile(package[1], archive);
                    using (var stream = File.OpenRead(archive))
                    using (var sha = SHA256.Create())
                    {
                        string actual = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
                        if (!actual.Equals(package[2], StringComparison.OrdinalIgnoreCase))
                            throw new InvalidDataException(package[0] + " 的下载文件校验失败。");
                    }
                    if (index == Packages.Length - 1)
                        ExtractQtWidgets(archive, libraries);
                    else
                        ZipFile.ExtractToDirectory(archive, index == 0 ? staging : libraries);
                    File.Delete(archive);
                }
            }

            // Relative paths in this file are anchored to the embedded executable.
            File.WriteAllLines(Path.Combine(staging, "python314._pth"),
                new[] { "python314.zip", ".", "packages", @"..\app" });
            progress("正在验证 Python、图片解码和 Qt 界面…");
            if (!Verify(staging))
                throw new InvalidOperationException("安装后的 Python 或 Qt 无法启动。请检查 Windows 版本和运行库。");
            Directory.Move(staging, runtime);
        }
        finally
        {
            try { Directory.Delete(work, true); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }

    private static void ExtractQtWidgets(string archive, string libraries)
    {
        string root = Path.GetFullPath(libraries) + Path.DirectorySeparatorChar;
        using (ZipArchive zip = ZipFile.OpenRead(archive))
        {
            foreach (ZipArchiveEntry entry in zip.Entries)
            {
                string name = entry.FullName.Replace('\\', '/');
                if (name.StartsWith("PySide6/qml/", StringComparison.OrdinalIgnoreCase) ||
                    name.StartsWith("PySide6/include/", StringComparison.OrdinalIgnoreCase) ||
                    name.StartsWith("PySide6/typesystems/", StringComparison.OrdinalIgnoreCase))
                    continue;
                string path = Path.GetFullPath(Path.Combine(root, name));
                if (!path.StartsWith(root, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("依赖包包含无效路径。");
                if (name.EndsWith("/", StringComparison.Ordinal))
                    Directory.CreateDirectory(path);
                else
                {
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    entry.ExtractToFile(path);
                }
            }
        }
    }

    private static bool Verify(string runtime)
    {
        string python = Path.Combine(runtime, "python.exe");
        if (!File.Exists(python) || !File.Exists(Path.Combine(runtime, "pythonw.exe")))
            return false;
        var start = new ProcessStartInfo(python,
            "-c \"from PIL import Image; from PySide6.QtWidgets import QApplication; " +
            "app = QApplication([]); assert app.platformName() == 'windows'; " +
            "assert Image.new('RGB', (1, 1)).size == (1, 1)\"");
        start.UseShellExecute = false;
        start.CreateNoWindow = true;
        start.EnvironmentVariables["QT_QPA_PLATFORM"] = "windows";
        using (Process process = Process.Start(start))
        {
            if (process.WaitForExit(30000))
                return process.ExitCode == 0;
            process.Kill();
            process.WaitForExit();
            return false;
        }
    }

    private sealed class DownloadClient : WebClient
    {
        protected override WebRequest GetWebRequest(Uri address)
        {
            WebRequest request = base.GetWebRequest(address);
            request.Timeout = 30000;
            if (request is HttpWebRequest)
                ((HttpWebRequest)request).ReadWriteTimeout = 30000;
            return request;
        }
    }
}
