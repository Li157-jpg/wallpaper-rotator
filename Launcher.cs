using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class Launcher
{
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
                        "Python 程序启动失败。请先按 README 安装依赖：py -m pip install -r requirements.txt");
            }
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "壁纸轮换器 V0.11",
                MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}


