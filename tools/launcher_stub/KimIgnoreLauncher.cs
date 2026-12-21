// KimIgnore lightweight launcher: single-instance guard + starts desktop shell with no console window.
using System;
using System.Diagnostics;
using System.IO;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

internal static class KimIgnoreLauncher
{
    private const int Port = 8765;

    [STAThread]
    private static int Main()
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string pythonw = Path.Combine(root, "backend", ".venv", "Scripts", "pythonw.exe");
        string python = Path.Combine(root, "backend", ".venv", "Scripts", "python.exe");
        string script = Path.Combine(root, "desktop", "launcher.py");

        string exe = File.Exists(pythonw) ? pythonw : python;
        if (!File.Exists(exe) || !File.Exists(script))
        {
            MessageBox.Show(
                "Cannot find Python venv or desktop\\launcher.py.\nKimIgnore.exe must stay in the project root folder.\n\n" + exe,
                "KimIgnore", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }

        bool killed = KillExistingInstances();
        if (killed) Thread.Sleep(1000);

        var psi = new ProcessStartInfo
        {
            FileName = exe,
            Arguments = "\"" + script + "\"",
            WorkingDirectory = root,
            UseShellExecute = false,
            CreateNoWindow = true,
            WindowStyle = ProcessWindowStyle.Hidden
        };
        try
        {
            Process.Start(psi);
        }
        catch (Exception ex)
        {
            MessageBox.Show("Failed to start KimIgnore:\n" + ex.Message, "KimIgnore",
                MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 2;
        }
        return 0;
    }

    // Single-instance: stop any process currently listening on the KimIgnore port
    private static bool KillExistingInstances()
    {
        bool killed = false;
        try
        {
            var ns = new ProcessStartInfo("netstat.exe", "-ano")
            {
                UseShellExecute = false,
                RedirectStandardOutput = true,
                CreateNoWindow = true
            };
            string output;
            using (var p = Process.Start(ns))
            {
                output = p.StandardOutput.ReadToEnd();
                p.WaitForExit(5000);
            }

            var rx = new Regex(@":" + Port + @"\s+\S+\s+LISTENING\s+(\d+)", RegexOptions.IgnoreCase);
            foreach (Match m in rx.Matches(output))
            {
                int pid;
                if (!int.TryParse(m.Groups[1].Value, out pid) || pid <= 0) continue;
                var tk = new ProcessStartInfo("taskkill.exe", "/F /T /PID " + pid)
                {
                    UseShellExecute = false,
                    CreateNoWindow = true
                };
                using (var t = Process.Start(tk)) { t.WaitForExit(5000); }
                killed = true;
            }
        }
        catch { }
        return killed;
    }
}
