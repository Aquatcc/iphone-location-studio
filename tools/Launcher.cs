// iPhone 位置工作室 —— 启动器
// 作用：静默启动同目录 .venv 里的 pythonw.exe app.py，不弹黑框；重复双击时聚焦已有窗口。
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

public static class Launcher
{
    private const string WindowTitle = "iPhone 位置工作室";
    private delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [DllImport("user32.dll")] private static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    private static bool FocusExisting()
    {
        IntPtr found = IntPtr.Zero;
        EnumWindows(delegate(IntPtr hWnd, IntPtr lParam)
        {
            if (!IsWindowVisible(hWnd)) return true;
            StringBuilder sb = new StringBuilder(512);
            GetWindowText(hWnd, sb, sb.Capacity);
            if (sb.ToString() == WindowTitle) { found = hWnd; return false; }
            return true;
        }, IntPtr.Zero);

        if (found == IntPtr.Zero) return false;
        ShowWindow(found, 9);
        SetForegroundWindow(found);
        return true;
    }

    [STAThread]
    public static void Main()
    {
        if (FocusExisting()) return;

        string dir = AppDomain.CurrentDomain.BaseDirectory;
        string py = Path.Combine(dir, Path.Combine(".venv", Path.Combine("Scripts", "pythonw.exe")));
        string script = Path.Combine(dir, "app.py");

        if (!File.Exists(py) || !File.Exists(script))
        {
            MessageBox.Show(
                "找不到运行环境，请确认整个文件夹完整。\n\n缺少：\n" + py + "\n\n" +
                "如果还没装依赖，请先双击 启动.bat 或执行：pip install pymobiledevice3 pywebview",
                WindowTitle, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }

        try
        {
            ProcessStartInfo psi = new ProcessStartInfo(py, "\"" + script + "\"");
            psi.WorkingDirectory = dir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            Process.Start(psi);
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "启动失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}