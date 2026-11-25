using System;
using System.IO;
using Microsoft.Win32;
internal static class PromoteTrayIcon {
  static int Main() {
    string log=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"data","tray-visibility.log");
    string target=Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"TacticusManagementTray.exe"));
    try {
      using(RegistryKey root=Registry.CurrentUser.OpenSubKey(@"Control Panel\NotifyIconSettings",true)) {
        if(root==null) throw new Exception("Windows notification settings were not accessible.");
        foreach(string name in root.GetSubKeyNames()) {
          using(RegistryKey k=root.OpenSubKey(name,true)) {
            string exe=Convert.ToString(k.GetValue("ExecutablePath",""));
            if(String.Equals(exe,target,StringComparison.OrdinalIgnoreCase)) {
              k.SetValue("IsPromoted",1,RegistryValueKind.DWord);
              File.WriteAllText(log,"Tacticus Management tray icon pinned to the visible notification area.");
              return 0;
            }
          }
        }
      }
      throw new Exception("Windows has not registered the Tacticus Management tray icon yet.");
    } catch(Exception e) { File.WriteAllText(log,e.GetType().Name+": "+e.Message); return 1; }
  }
}
