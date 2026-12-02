using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

internal static class Launcher
{
    private const string Title = "壁纸轮换器 V0.23";
    private const string MutexName = @"Local\WallpaperRotator.Application";
    private const string ActivateName = @"Local\WallpaperRotator.Activate";

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr FindWindow(string className, string title);

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);

    [DllImport("user32.dll")]
    private static extern bool AllowSetForegroundWindow(uint processId);

    private static bool ActivateExistingWindow()
    {
        using (Mutex mutex = OpenInstanceMutex())
        {
            if (mutex == null)
                return false;
            try
            {
                if (mutex.WaitOne(0))
                {
                    mutex.ReleaseMutex();
                    return false;
                }
            }
            catch (AbandonedMutexException)
            {
                mutex.ReleaseMutex();
                return false;
            }

            using (EventWaitHandle activation = EventWaitHandle.OpenExisting(ActivateName))
            {
                IntPtr window = FindWindow(null, Title);
                uint processId;
                if (window != IntPtr.Zero && GetWindowThreadProcessId(window, out processId) != 0)
                    AllowSetForegroundWindow(processId);
                return activation.Set();
            }
        }
    }

    private static Mutex OpenInstanceMutex()
    {
        Mutex mutex;
        return Mutex.TryOpenExisting(MutexName, out mutex) ? mutex : null;
    }

    [STAThread]
    private static void Main()
    {
        string directory = AppDomain.CurrentDomain.BaseDirectory;
        string script = Path.Combine(directory, "app", "main.py");
        string runtime = Path.Combine(directory, "runtime", "pythonw.exe");
        string windowsLauncher = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.Windows), "pyw.exe");

        try
        {
            if (ActivateExistingWindow())
                return;

            if (!File.Exists(script))
                throw new FileNotFoundException("找不到 app\\main.py。");

            bool bundledRuntime = File.Exists(runtime);
            string executable = bundledRuntime ? runtime :
                (File.Exists(windowsLauncher) ? windowsLauncher : "pythonw.exe");
            string arguments = ((!bundledRuntime && executable == windowsLauncher) ? "-3 " : "")
                + "\"" + script + "\"";

            ProcessStartInfo start = new ProcessStartInfo(executable, arguments);
            start.WorkingDirectory = directory;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            using (Process process = Process.Start(start))
            {
                // A healthy GUI remains running; report immediate startup failures.
                if (process.WaitForExit(1200) && process.ExitCode != 0)
                    throw new InvalidOperationException(
                        "Python 程序启动失败。请先运行同目录的 SetupRuntime.exe 安装或检查运行环境。");
            }
        }
        catch (System.ComponentModel.Win32Exception error)
        {
            string detail = error.NativeErrorCode == 2
                ? "找不到 Python。请先双击同目录的 SetupRuntime.exe 安装运行环境。"
                : error.Message;
            MessageBox.Show(detail, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, Title,
                MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}


