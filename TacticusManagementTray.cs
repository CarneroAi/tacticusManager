using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Windows.Forms;
using System.Threading;

internal static class Program {
  static string Root = AppDomain.CurrentDomain.BaseDirectory;
  static string Data = Path.Combine(Root, "data");
  static string PidFile = Path.Combine(Data, "server.pid");
  static string Url = "http://127.0.0.1:65501/";
  static string Python = @"D:\Work\Ai\Soft\Python314\python.exe";
  static NotifyIcon Tray;
  static ToolStripMenuItem Status;
  static ToolStripMenuItem StartItem;
  static ToolStripMenuItem StopItem;
  static Process OwnedServer;
  static System.Windows.Forms.Timer Watch;
  static Form Pump;

  [STAThread]
  static void Main() {
    Application.EnableVisualStyles();
    Directory.CreateDirectory(Data);
    Pump = new Form(); Pump.ShowInTaskbar = false; Pump.WindowState = FormWindowState.Minimized; Pump.Opacity = 0; Pump.Load += (s,e)=>Pump.Hide();
    var menu = new ContextMenuStrip();
    Status = new ToolStripMenuItem("Tacticus Management: запускается") { Enabled = false };
    menu.Items.Add(Status); menu.Items.Add(new ToolStripSeparator());
    var open = new ToolStripMenuItem("Открыть Tacticus Management"); open.Click += (s,e)=>OpenPanel(); menu.Items.Add(open);
    StartItem = new ToolStripMenuItem("Запустить сервер"); StartItem.Click += (s,e)=>{StartServer();OpenPanel();}; menu.Items.Add(StartItem);
    StopItem = new ToolStripMenuItem("Остановить сервер"); StopItem.Click += (s,e)=>StopServer(); menu.Items.Add(StopItem);
    menu.Items.Add(new ToolStripSeparator());
    var quit = new ToolStripMenuItem("Выйти и остановить сервер"); quit.Click += (s,e)=>{StopServer();Tray.Visible=false;Tray.Dispose();Watch.Stop();Application.Exit();}; menu.Items.Add(quit);
    Tray = new NotifyIcon(); Tray.Icon = MakeIcon(); Tray.Text = "Tacticus Management"; Tray.ContextMenuStrip=menu; Tray.Visible=true;
    Tray.DoubleClick += (s,e)=>OpenPanel();
    bool wasRunning = ApiIsUp();
    if (wasRunning) AttachExistingServer(); else StartServer();
    if (!wasRunning) OpenPanel();
    var me=Process.GetCurrentProcess(); File.WriteAllText(Path.Combine(Data,"tray.pid"),me.Id+","+me.StartTime.ToUniversalTime().Ticks,Encoding.ASCII); Watch = new System.Windows.Forms.Timer(); Watch.Interval=1000; Watch.Tick += (s,e)=>{ProcessControlFile();RefreshStatus();}; Watch.Start(); RefreshStatus();
    Application.Run(Pump);
  }
  static Icon MakeIcon() {
    var bmp=new Bitmap(32,32); using(var g=Graphics.FromImage(bmp)) { g.Clear(Color.FromArgb(13,14,16)); g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias; using(var p=new Pen(Color.FromArgb(183,140,70),2)) { g.DrawPolygon(p,new[]{new Point(16,2),new Point(28,9),new Point(28,23),new Point(16,30),new Point(4,23),new Point(4,9)}); } using(var p=new Pen(Color.FromArgb(183,140,70),3)) {g.DrawLine(p,16,9,16,23);g.DrawLine(p,10,16,22,16);} } return Icon.FromHandle(bmp.GetHicon());
  }
  static bool ApiIsUp() { try { using(var c=new TcpClient()) { var a=c.BeginConnect("127.0.0.1",65501,null,null); if(!a.AsyncWaitHandle.WaitOne(300))return false; c.EndConnect(a); return true; } } catch { return false; } }
  static void StartServer() {
    if(ApiIsUp()) { AttachExistingServer(); RefreshStatus(); return; }
    if(!File.Exists(Python)) Python="python.exe";
    var psi=new ProcessStartInfo(Python,"\""+Path.Combine(Root,"server.py")+"\""); psi.WorkingDirectory=Root; psi.UseShellExecute=false; psi.CreateNoWindow=true; psi.WindowStyle=ProcessWindowStyle.Hidden; psi.RedirectStandardOutput=true; psi.RedirectStandardError=true;
    try { OwnedServer=Process.Start(psi); File.WriteAllText(PidFile,OwnedServer.Id+","+OwnedServer.StartTime.ToUniversalTime().Ticks,Encoding.ASCII); Thread.Sleep(900); if(OwnedServer.HasExited) { MessageBox.Show("Не удалось запустить локальный сервер. Проверьте Python и data/server-error.log.","Tacticus Management",MessageBoxButtons.OK,MessageBoxIcon.Error); } } catch(Exception ex) { MessageBox.Show("Не удалось запустить сервер: "+ex.Message,"Tacticus Management",MessageBoxButtons.OK,MessageBoxIcon.Error); }
    RefreshStatus();
  }
  static void AttachExistingServer() {
    try { var parts=File.Exists(PidFile)?File.ReadAllText(PidFile).Trim().Split(','):new string[0]; if(parts.Length==2) { var p=Process.GetProcessById(Int32.Parse(parts[0])); if(p.ProcessName.ToLower().StartsWith("python") && p.StartTime.ToUniversalTime().Ticks==Int64.Parse(parts[1])) OwnedServer=p; } } catch { }
  }
  static void StopServer() {
    try { if(OwnedServer==null) AttachExistingServer(); if(OwnedServer!=null && !OwnedServer.HasExited) { OwnedServer.Kill(); OwnedServer.WaitForExit(4000); } } catch { }
    try { if(File.Exists(PidFile))File.Delete(PidFile); } catch { }
    OwnedServer=null; RefreshStatus();
  }
  static void ProcessControlFile() { string f=Path.Combine(Data,"stop-server.req"); if(File.Exists(f)) { try { File.Delete(f); } catch {} StopServer(); } string r=Path.Combine(Data,"start-server.req"); if(File.Exists(r)) { try { File.Delete(r); } catch {} StartServer(); OpenPanel(); } }
  static void RefreshStatus() { bool up=ApiIsUp(); Status.Text=up?"Tacticus Management: сервер работает":"Tacticus Management: сервер остановлен"; StartItem.Enabled=!up; StopItem.Enabled=up; }
  static void OpenPanel() { try { Process.Start(new ProcessStartInfo(Url){UseShellExecute=true}); } catch { } }
}
