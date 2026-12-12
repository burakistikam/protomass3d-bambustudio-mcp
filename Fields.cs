using System;
using System.Diagnostics;
using System.Globalization;
using System.Windows.Automation;
using System.Runtime.InteropServices;

// Use the UI Automation ValuePattern on native wxTextCtrl edit children.
// No foreground activation, clipboard, mouse cursor or global keyboard input.
class Fields {
    [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr h, uint msg, IntPtr w, IntPtr l, uint flags, uint ms, out IntPtr result);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, uint flags);
    [MTAThread]
    static int Main(string[] args) {
        try {
            Console.OutputEncoding = new System.Text.UTF8Encoding(false);
            var root=new IntPtr(long.Parse(args[0]));
            var app=AutomationElement.FromHandle(root);
            int pid=app.Current.ProcessId;
            if (!String.Equals(Process.GetProcessById(pid).MainModule.FileName,@"C:\Program Files\Bambu Studio\bambu-studio.exe",StringComparison.OrdinalIgnoreCase))return 2;
            for(int i=1;i<args.Length;i++){
                var parts=args[i].Split('=');
                IntPtr h=new IntPtr(long.Parse(parts[0]));
                var e=AutomationElement.FromHandle(h);
                if(GetAncestor(h,2)!=root || e.Current.ProcessId!=pid || e.Current.ControlType!=ControlType.Edit || !e.Current.IsEnabled)return 3;
                var value=(ValuePattern)e.GetCurrentPattern(ValuePattern.Pattern);
                if(parts.Length==3){
                    decimal next;
                    if(!Decimal.TryParse(parts[2],NumberStyles.AllowDecimalPoint,CultureInfo.InvariantCulture,out next) || value.Current.Value!=parts[1] || value.Current.IsReadOnly)return 4;
                    value.SetValue(parts[2]);
                    // wxWidgets validates input on kill-focus. Do not redirect keyboard focus.
                    IntPtr result;
                    if(SendMessageTimeout(h,8,IntPtr.Zero,IntPtr.Zero,2,1500,out result)==IntPtr.Zero)return 5;
                }
                Console.WriteLine(value.Current.Value);
            }
            return 0;
        }catch(Exception e){ Console.Error.WriteLine(e.GetType().Name);return 6; }
    }
}
