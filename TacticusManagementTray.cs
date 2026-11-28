using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class Program {
    internal static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
    internal static readonly string Data = Path.Combine(Root, "data");
    internal static readonly string StartRequest = Path.Combine(Data, "start-server.req");

    [STAThread]
    static void Main() {
        try {
            Directory.CreateDirectory(Data);
            bool firstInstance;
            using (var mutex = new Mutex(true, @"Local\TacticusManagementTray", out firstInstance)) {
                if (!firstInstance) {
                    File.WriteAllText(StartRequest, "start");
                    return;
                }

                try {
                    Application.EnableVisualStyles();
                    using (var tray = new TacticusTray()) {
                        Application.Run(tray);
                    }
                } finally {
                    mutex.ReleaseMutex();
                }
            }
        } catch (Exception ex) {
            Log("tray-error.log", ex.ToString());
            MessageBox.Show("Ошибка запуска Tacticus Management: " + ex.Message,
                "Tacticus Management", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    internal static void Log(string name, string message) {
        try {
            File.AppendAllText(Path.Combine(Data, name),
                DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss ") + message + Environment.NewLine,
                Encoding.UTF8);
        } catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }
}

internal sealed class TacticusTray : ApplicationContext {
    const string AppName = "Tacticus Management";
    const string Url = "http://127.0.0.1:65501/";
    const string KnownPython = @"D:\Work\Ai\Soft\Python314\python.exe";
    readonly string serverPidFile = Path.Combine(Program.Data, "server.pid");
    readonly string trayPidFile = Path.Combine(Program.Data, "tray.pid");
    readonly string stopRequest = Path.Combine(Program.Data, "stop-server.req");
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval = 1000 };
    readonly ContextMenuStrip menu = new ContextMenuStrip();
    readonly ToolStripMenuItem status = new ToolStripMenuItem { Enabled = false };
    readonly ToolStripMenuItem start = new ToolStripMenuItem("Запустить сервер");
    readonly ToolStripMenuItem stop = new ToolStripMenuItem("Остановить сервер");
    readonly Icon icon = MakeIcon();
    readonly NotifyIcon tray;
    Process server;
    DateTime? startDeadline;
    bool openWhenReady;

    internal TacticusTray() {
        var open = new ToolStripMenuItem("Открыть Tacticus Management");
        var quit = new ToolStripMenuItem("Выйти и остановить сервер");
        menu.Items.AddRange(new ToolStripItem[] {
            status, new ToolStripSeparator(), open, start, stop, new ToolStripSeparator(), quit
        });
        open.Click += (s, e) => StartServer(true);
        start.Click += (s, e) => StartServer(false);
        stop.Click += (s, e) => StopServer();
        quit.Click += (s, e) => ExitThread();

        tray = new NotifyIcon { Icon = icon, Text = AppName, ContextMenuStrip = menu, Visible = true };
        tray.DoubleClick += (s, e) => StartServer(true);
        using (var self = Process.GetCurrentProcess()) WritePid(trayPidFile, self);
        server = FindTrackedServer();
        openWhenReady = true;
        UpdateStatus(false);
        timer.Tick += Tick;
        timer.Start();
    }

    void Tick(object sender, EventArgs args) {
        try {
            if (TakeRequest(stopRequest)) StopServer();
            if (TakeRequest(Program.StartRequest)) StartServer(true);

            bool ready = IsReady();
            if (ready) {
                startDeadline = null;
                if (openWhenReady) {
                    openWhenReady = false;
                    OpenPanel();
                }
            } else if (startDeadline.HasValue) {
                if (server == null || server.HasExited) {
                    var detail = server == null ? "" : " Код выхода: " + server.ExitCode + ".";
                    ForgetServer();
                    StartupFailed("Сервер завершился при запуске." + detail);
                } else if (DateTime.UtcNow >= startDeadline.Value) {
                    StopServer();
                    StartupFailed("Сервер не ответил за 20 секунд.");
                }
            } else if (openWhenReady) {
                StartServer(true);
            } else if (server != null && server.HasExited) {
                ForgetServer();
            }
            UpdateStatus(ready);
        } catch (Exception ex) {
            Program.Log("tray-error.log", ex.ToString());
        }
    }

    void StartServer(bool openPanel) {
        openWhenReady |= openPanel;
        if (startDeadline.HasValue) return;
        if (IsReady()) {
            if (openWhenReady) {
                openWhenReady = false;
                OpenPanel();
            }
            UpdateStatus(true);
            return;
        }

        try {
            if (server == null || server.HasExited) {
                ForgetServer();
                server = new Process {
                    StartInfo = new ProcessStartInfo(File.Exists(KnownPython) ? KnownPython : "python.exe",
                        "\"" + Path.Combine(Program.Root, "server.py") + "\"") {
                        WorkingDirectory = Program.Root,
                        UseShellExecute = false,
                        CreateNoWindow = true,
                        RedirectStandardOutput = true,
                        RedirectStandardError = true,
                        StandardOutputEncoding = Encoding.UTF8,
                        StandardErrorEncoding = Encoding.UTF8
                    }
                };
                server.StartInfo.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                server.OutputDataReceived += (s, e) => {
                    if (e.Data != null) Program.Log("server-out.log", e.Data);
                };
                server.ErrorDataReceived += (s, e) => {
                    if (e.Data != null) Program.Log("server-error.log", e.Data);
                };
                if (!server.Start()) throw new InvalidOperationException("Не удалось запустить Python.");
                server.BeginOutputReadLine();
                server.BeginErrorReadLine();
                WritePid(serverPidFile, server);
            }
            startDeadline = DateTime.UtcNow.AddSeconds(20);
            UpdateStatus(false);
        } catch (Exception ex) {
            StopServer();
            StartupFailed(ex.Message);
        }
    }

    void StopServer() {
        openWhenReady = false;
        startDeadline = null;
        if (server != null) {
            try {
                if (!server.HasExited) {
                    server.Kill();
                    if (!server.WaitForExit(3000)) return;
                }
            } catch (InvalidOperationException) { }
            catch (System.ComponentModel.Win32Exception ex) {
                Program.Log("tray-error.log", ex.Message);
                return;
            }
            ForgetServer();
        }
        UpdateStatus(IsReady());
    }

    void ForgetServer() {
        if (server == null) return;
        server.Dispose();
        server = null;
        File.Delete(serverPidFile);
    }

    Process FindTrackedServer() {
        Process process = null;
        try {
            var fields = File.ReadAllText(serverPidFile).Trim().Split(',');
            int pid;
            long started;
            if (fields.Length == 2 && Int32.TryParse(fields[0], out pid)
                && Int64.TryParse(fields[1], out started)) {
                process = Process.GetProcessById(pid);
                if (process.ProcessName.StartsWith("python", StringComparison.OrdinalIgnoreCase)
                    && process.StartTime.ToUniversalTime().Ticks == started) return process;
            }
        } catch (Exception ex) {
            if (ex is UnauthorizedAccessException || ex is System.ComponentModel.Win32Exception)
                Program.Log("tray-error.log", ex.Message);
        }
        if (process != null) process.Dispose();
        return null;
    }

    static bool IsReady() {
        try {
            var request = (HttpWebRequest)WebRequest.Create(Url + "api/health");
            request.Proxy = null;
            request.Timeout = 500;
            request.ReadWriteTimeout = 500;
            request.KeepAlive = false;
            using (var response = (HttpWebResponse)request.GetResponse()) {
                return response.StatusCode == HttpStatusCode.NoContent
                    && response.Headers["X-Application"] == "Tacticus Management";
            }
        } catch (WebException) { return false; }
    }

    static void WritePid(string path, Process process) {
        File.WriteAllText(path, process.Id + "," + process.StartTime.ToUniversalTime().Ticks, Encoding.ASCII);
    }

    static bool TakeRequest(string path) {
        if (!File.Exists(path)) return false;
        File.Delete(path);
        return true;
    }

    void UpdateStatus(bool ready) {
        status.Text = AppName + (ready ? ": сервер работает"
            : startDeadline.HasValue ? ": сервер запускается" : ": сервер остановлен");
        start.Enabled = !ready && !startDeadline.HasValue;
        stop.Enabled = server != null;
    }

    void StartupFailed(string detail) {
        startDeadline = null;
        openWhenReady = false;
        Program.Log("server-error.log", detail);
        tray.ShowBalloonTip(5000, AppName, detail + " Подробности в data/server-error.log", ToolTipIcon.Error);
        UpdateStatus(false);
    }

    static void OpenPanel() {
        try {
            Process.Start(new ProcessStartInfo(Url) { UseShellExecute = true });
        } catch (System.ComponentModel.Win32Exception ex) {
            Program.Log("tray-error.log", ex.Message);
        }
    }

    protected override void ExitThreadCore() {
        timer.Stop();
        try { StopServer(); }
        finally { base.ExitThreadCore(); }
    }

    protected override void Dispose(bool disposing) {
        if (disposing) {
            timer.Dispose();
            tray.Visible = false;
            tray.Dispose();
            menu.Dispose();
            icon.Dispose();
            File.Delete(trayPidFile);
        }
        base.Dispose(disposing);
    }

    [DllImport("user32.dll")]
    static extern bool DestroyIcon(IntPtr handle);

    static Icon MakeIcon() {
        using (var bitmap = new Bitmap(32, 32))
        using (var graphics = Graphics.FromImage(bitmap))
        using (var outline = new Pen(Color.FromArgb(183, 140, 70), 2))
        using (var cross = new Pen(Color.FromArgb(183, 140, 70), 3)) {
            graphics.Clear(Color.FromArgb(13, 14, 16));
            graphics.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            graphics.DrawPolygon(outline, new[] { new Point(16, 2), new Point(28, 9),
                new Point(28, 23), new Point(16, 30), new Point(4, 23), new Point(4, 9) });
            graphics.DrawLine(cross, 16, 9, 16, 23);
            graphics.DrawLine(cross, 10, 16, 22, 16);
            IntPtr handle = bitmap.GetHicon();
            try {
                using (var original = Icon.FromHandle(handle)) return (Icon)original.Clone();
            } finally { DestroyIcon(handle); }
        }
    }
}
