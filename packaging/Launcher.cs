using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

internal static class Launcher
{
    [STAThread]
    static int Main()
    {
        Application.EnableVisualStyles();
        try
        {
            Directory.SetCurrentDirectory(AppDomain.CurrentDomain.BaseDirectory);
            Directory.CreateDirectory(".bancut");
            var logPath = Path.GetFullPath(".bancut/desktop.log");
            using (var log = new StreamWriter(logPath, false))
            using (var process = new Process())
            using (var splash = new Form())
            {
                log.AutoFlush = true;
                splash.Text = "BANCUT";
                splash.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
                splash.StartPosition = FormStartPosition.CenterScreen;
                splash.FormBorderStyle = FormBorderStyle.FixedDialog;
                splash.ControlBox = false;
                splash.ClientSize = new Size(440, 115);
                splash.BackColor = Color.FromArgb(25, 25, 28);
                splash.ForeColor = Color.White;
                var status = new Label { Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter,
                    Font = new Font("Segoe UI", 11), Text = "Starting BANCUT..." };
                splash.Controls.Add(status);
                splash.Controls.Add(new ProgressBar { Dock = DockStyle.Bottom, Style = ProgressBarStyle.Marquee, Height = 5 });
                process.StartInfo = new ProcessStartInfo {
                    FileName = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"),
                    Arguments = @"-NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\start-windows.ps1",
                    UseShellExecute = false, CreateNoWindow = true,
                    RedirectStandardOutput = true, RedirectStandardError = true
                };
                process.StartInfo.EnvironmentVariables.Remove("BANCUT_NO_BROWSER");
                process.StartInfo.EnvironmentVariables["PYTHONUTF8"] = "1";
                DataReceivedEventHandler record = delegate(object sender, DataReceivedEventArgs e) {
                    if (e.Data == null) return;
                    lock (log) log.WriteLine(e.Data);
                };
                process.ErrorDataReceived += record;
                process.OutputDataReceived += record;
                process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e) {
                    if (e.Data == null) return;
                    splash.BeginInvoke((Action)delegate {
                        if (e.Data == "BANCUT_READY") splash.Hide();
                        else if (e.Data.EndsWith("...")) status.Text = e.Data;
                    });
                };
                splash.Show();
                process.Start();
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();
                using (var timer = new Timer { Interval = 200 })
                {
                    timer.Tick += delegate {
                        if (!process.HasExited) return;
                        process.WaitForExit();
                        splash.Close();
                        Application.ExitThread();
                    };
                    timer.Start();
                    Application.Run();
                }
                if (process.ExitCode != 0 && Environment.GetEnvironmentVariable("BANCUT_DESKTOP_SMOKE") != "1")
                    MessageBox.Show("BANCUT stopped. Check setup and WebView2, then see the log for details:\n" + logPath,
                                    "BANCUT", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return process.ExitCode;
            }
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "BANCUT", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
