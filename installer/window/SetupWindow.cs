// The setup window: shows the glass pages and drives the real installer, which runs unseen.
//
// TradeBot0.iss compiles this with the C# compiler that is part of Windows, starts it with one
// argument (a text file of name=value lines saying what is on this computer), and falls back to
// the ordinary wizard when it ends with a code other than 0.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("TradeBot0 Setup")]
[assembly: AssemblyProduct("TradeBot0")]
[assembly: AssemblyCopyright("Copyright (c) 2026 will095614. MIT License.")]

class SetupWindow : Form
{
    // Setup reports progress with this message: wParam is the percentage of files copied.
    const int Progress = 0x8001;
    // Setup stops when it finds this property on the window.
    const string CancelMark = "TradeBot0.Cancel";
    const int PageWidth = 940, PageHeight = 580;
    // Automated tests set this: the window works as usual, but off the screen and without taking the focus.
    static readonly bool Unseen = Environment.GetEnvironmentVariable("TB0_UNSEEN") == "1";

    readonly Dictionary<string, string> info;
    readonly string home;
    readonly Image still;
    readonly WebView2 web = new WebView2();
    readonly JavaScriptSerializer json = new JavaScriptSerializer();
    bool working, waiting;
    int exitCode = 2; // until the pages are on screen

    SetupWindow(string infoFile)
    {
        home = Path.GetDirectoryName(Path.GetFullPath(infoFile));
        info = File.ReadAllLines(infoFile, Encoding.UTF8).Select(l => l.Split(new[] { '=' }, 2)).Where(p => p.Length == 2).ToDictionary(p => p[0], p => p[1]);
        Text = info["name"] + " Setup";
        var picture = Path.Combine(home, info["mode"] == "remove" ? "setup.up.jpg" : "setup.jpg");
        if (File.Exists(picture)) still = Image.FromStream(new MemoryStream(File.ReadAllBytes(picture)));
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.Manual;
        BackColor = Color.FromArgb(27, 67, 86);
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint, true);
        var area = Screen.FromPoint(Cursor.Position).WorkingArea;
        double scale = Scale(area);
        Size = new Size((int)(PageWidth * scale), (int)(PageHeight * scale));
        Location = new Point(area.X + (area.Width - Width) / 2, area.Y + (area.Height - Height) / 2);
        if (Unseen) { Location = new Point(-20000, -20000); ShowInTaskbar = false; }
        int round = 2;
        DwmSetWindowAttribute(Handle, 33, ref round, 4); // rounded corners and a shadow on Windows 11
        // Kept out of sight, but alive, until its first picture is ready.
        web.Bounds = new Rectangle(Width, 0, Width, Height);
        web.DefaultBackgroundColor = BackColor;
        Controls.Add(web);
        Load += ShowPages;
    }

    protected override CreateParams CreateParams
    {
        get
        {
            var p = base.CreateParams;
            p.Style |= 0x20000;       // WS_MINIMIZEBOX: the taskbar button minimizes it
            p.ClassStyle |= 0x20000;  // CS_DROPSHADOW: a shadow on Windows 10
            if (Unseen) p.ExStyle |= 0x8000000; // WS_EX_NOACTIVATE
            return p;
        }
    }

    protected override bool ShowWithoutActivation { get { return Unseen; } }

    double Scale(Rectangle area)
    {
        double wanted = GetDpiForWindow(Handle) / 96.0;
        return Math.Min(wanted, Math.Min(area.Width / (PageWidth + 20.0), area.Height / (PageHeight + 20.0)));
    }

    // A still of the page's first picture, so nothing jumps when the page takes over.
    protected override void OnPaint(PaintEventArgs e)
    {
        if (still == null) return;
        e.Graphics.InterpolationMode = InterpolationMode.HighQualityBicubic;
        e.Graphics.PixelOffsetMode = PixelOffsetMode.HighQuality;
        e.Graphics.DrawImage(still, ClientRectangle);
    }

    async void ShowPages(object sender, EventArgs e)
    {
        try
        {
            var options = new CoreWebView2EnvironmentOptions("--disable-background-networking --disable-component-update --disable-features=msSmartScreenProtection");
            await web.EnsureCoreWebView2Async(await CoreWebView2Environment.CreateAsync(null, Path.Combine(home, "web"), options));
            var page = web.CoreWebView2;
            page.Settings.AreDefaultContextMenusEnabled = false;
            page.Settings.AreBrowserAcceleratorKeysEnabled = false;
            page.Settings.IsStatusBarEnabled = false;
            page.Settings.IsZoomControlEnabled = false;
            page.Settings.IsNonClientRegionSupportEnabled = true;
            page.ProcessFailed += (s, a) => Close();
            page.SetVirtualHostNameToFolderMapping("setup.tradebot0", home, CoreWebView2HostResourceAccessKind.DenyCors);
            page.NavigationStarting += (s, a) => a.Cancel = !a.Uri.StartsWith("https://setup.tradebot0/");
            page.NewWindowRequested += (s, a) => a.Handled = true;
            page.WebMessageReceived += (s, a) => Hear(a.TryGetWebMessageAsString());
            web.ZoomFactor = Width / (double)PageWidth / (GetDpiForWindow(Handle) / 96.0);
            var facts = new Dictionary<string, string>(info);
            facts["language"] = Language();
            foreach (var terms in Directory.GetFiles(home, "TERMS*.md")) facts[Path.GetFileNameWithoutExtension(terms)] = File.ReadAllText(terms, Encoding.UTF8);
            await page.AddScriptToExecuteOnDocumentCreatedAsync("const SETUP = " + json.Serialize(facts) + ";");
            page.Navigate("https://setup.tradebot0/setup.html");
        }
        catch (Exception problem)
        {
            Trace.WriteLine(problem);
            Close();
        }
    }

    void Say(string name, object value)
    {
        if (web.CoreWebView2 != null)
            web.CoreWebView2.PostWebMessageAsJson(json.Serialize(new Dictionary<string, object> { { name, value } }));
    }

    async void Hear(string message)
    {
        if (message == "ready") { await Task.Delay(60); web.Bounds = ClientRectangle; web.Anchor = (AnchorStyles)15; if (!Unseen) web.Focus(); exitCode = 0; }
        else if (message == "close") { if (!working) Close(); }
        else if (message == "minimize") WindowState = FormWindowState.Minimized;
        else if (message == "cancel") SetProp(Handle, CancelMark, (IntPtr)1);
        else if (message == "stop waiting") waiting = false;
        else if (message.StartsWith("title ")) Text = message.Substring(6);
        else if (message.StartsWith("folder ")) PickFolder(message.Substring(7));
        else if (message == "open") { Process.Start(new ProcessStartInfo(Path.Combine(info["dir"], info["exe"])) { WorkingDirectory = info["dir"] }); Close(); }
        else if (message.StartsWith("start ")) await Run(json.Deserialize<Dictionary<string, object>>(message.Substring(6)));
    }

    // --- The work ------------------------------------------------------------------

    async Task Run(Dictionary<string, object> choice)
    {
        if (working) return;
        working = true;
        string failure;
        try
        {
            if (!await AppClosed()) return;
            RemoveProp(Handle, CancelMark);
            Say("working", true);
            failure = info["mode"] == "remove" ? await Remove((bool)choice["wipe"]) : await Install(choice);
        }
        catch (Exception problem)
        {
            Trace.WriteLine(problem);
            failure = info["mode"] == "remove" ? "remove" : "install";
        }
        finally { working = false; }
        if (failure == null) Say("done", Directory.Exists(info["userdata"]));
        else Say("failed", failure);
    }

    // Waits until TradeBot0 has been closed. False when the user gave up waiting.
    async Task<bool> AppClosed()
    {
        waiting = true;
        if (AppIsOpen()) Say("busy", true);
        while (AppIsOpen())
        {
            await Task.Delay(300);
            if (!waiting || IsDisposed) return false;
        }
        return true;
    }

    bool AppIsOpen()
    {
        Mutex running;
        if (Mutex.TryOpenExisting(info["mutex"], out running)) { running.Dispose(); return true; }
        // Versions up to 3.4.0 do not hold the mutex, so look for their window.
        return info["oldTitle"] != "" && FindWindow(null, info["oldTitle"]) != IntPtr.Zero;
    }

    async Task<string> Install(Dictionary<string, object> choice)
    {
        int step = 0;
        if (info["oldRemover"] != "")
        {
            // Started from this window on purpose: from the background, the permission
            // prompt of Windows can stay hidden behind a flashing taskbar icon.
            // It runs with more rights than this window, which might not learn of its end. But it is done
            // when its own file is gone, so whichever is seen first counts.
            var removing = Launch(info["oldRemover"], "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART", info["oldVerb"]);
            await Watch(info["oldDir"], step++, Task.WhenAny(removing, Gone(info["oldRemover"], int.MaxValue)));
            if (!removing.IsCompleted || removing.Result == 0) await Gone(info["oldRemover"], 150);
            if (File.Exists(info["oldRemover"])) return "denied";
            info["oldRemover"] = "";
        }
        var dir = (string)choice["dir"];
        if (!CanWrite(dir)) return "folder";
        var arguments = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /WINDOW=" + Handle.ToInt64() + " \"/DIR=" + dir + "\"";
        if (info["mode"] == "install") arguments += " /MERGETASKS=" + ((bool)choice["desktop"] ? "" : "!") + "desktopicon";
        else if (info["tasks"] != "") arguments += " /MERGETASKS=" + info["tasks"];
        if ((bool)choice["wipe"]) arguments += " /WIPE=1";
        copyStep = step;
        int code = await Launch(info["setup"], arguments, "");
        info["dir"] = dir;
        if (code != 0) return GetProp(Handle, CancelMark) != IntPtr.Zero ? "cancelled" : "install";
        // The app takes its language over from here with its next start (_take_over_language in dashboard.py).
        try { File.WriteAllText(Path.Combine(dir, "setup", "language.txt"), (string)choice["language"]); }
        catch (Exception problem) { Trace.WriteLine(problem); }
        return null;
    }

    // The language of the app, "" when none was chosen yet.
    string Language()
    {
        try
        {
            var settings = json.Deserialize<Dictionary<string, object>>(File.ReadAllText(Path.Combine(info["userdata"], "data", "system_config.json"), Encoding.UTF8));
            return (string)((Dictionary<string, object>)settings["look"])["language"];
        }
        catch (Exception problem) { Trace.WriteLine(problem); return ""; }
    }

    async Task<string> Remove(bool wipe)
    {
        // The uninstaller goes on from a temporary copy of itself, which waits for this window to
        // close and then clears away the window's folder. So watch the files, not the program.
        await Launch(info["setup"], "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /WINDOW=" + Handle.ToInt64() + (wipe ? " /WIPE=1" : ""), "");
        await Watch(info["dir"], 0, Gone(info["setup"], 150));
        return File.Exists(Path.Combine(info["dir"], info["exe"])) ? "remove" : null;
    }

    // Ends when the file is gone, or after so many tenths of a second.
    static async Task Gone(string file, int patience)
    {
        for (int i = 0; i < patience && File.Exists(file); i++) await Task.Delay(100);
    }

    // Runs a program. The result is its exit code, or -1 when Windows refused to start it.
    static Task<int> Launch(string file, string arguments, string verb)
    {
        var end = new TaskCompletionSource<int>();
        var program = new Process { StartInfo = new ProcessStartInfo(file, arguments) { UseShellExecute = verb != "", Verb = verb, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden, WorkingDirectory = Path.GetTempPath() }, EnableRaisingEvents = true };
        program.Exited += (s, e) => end.TrySetResult(program.ExitCode);
        try { program.Start(); }
        catch (System.ComponentModel.Win32Exception) { end.TrySetResult(-1); }
        return end.Task;
    }

    // Removing says nothing about its progress, so count the files that are still there.
    async Task Watch(string dir, int step, Task job)
    {
        int all = await Task.Run(() => Count(dir));
        while (!job.IsCompleted)
        {
            await Task.WhenAny(job, Task.Delay(50));
            int left = await Task.Run(() => Count(dir));
            if (all > 0) Say("progress", new[] { step, 100 - 100 * Math.Min(left, all) / all });
        }
    }

    static int Count(string dir)
    {
        try { return Directory.EnumerateFiles(dir, "*", SearchOption.AllDirectories).Count(); }
        catch (Exception e) { if (e is IOException || e is UnauthorizedAccessException) return 0; throw; }
    }

    static bool CanWrite(string dir)
    {
        try
        {
            bool fresh = !Directory.Exists(dir);
            Directory.CreateDirectory(dir);
            using (File.Create(Path.Combine(dir, Path.GetRandomFileName()), 1, FileOptions.DeleteOnClose)) { }
            if (fresh) Directory.Delete(dir);
            return true;
        }
        catch (Exception e) { if (e is IOException || e is UnauthorizedAccessException || e is ArgumentException || e is NotSupportedException) return false; throw; }
    }

    // --- Windows ---------------------------------------------------------------------

    int copyStep;

    protected override void WndProc(ref Message m)
    {
        if (m.Msg == Progress) Say("progress", new[] { copyStep, m.WParam.ToInt64() });
        else if (m.Msg == 0x02E0) // WM_DPICHANGED: moved to a screen with another scale
        {
            var to = (Rect)Marshal.PtrToStructure(m.LParam, typeof(Rect));
            Bounds = Rectangle.FromLTRB(to.Left, to.Top, to.Right, to.Bottom);
        }
        base.WndProc(ref m);
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        // Closing halfway, for example with Alt+F4, is the same as Cancel.
        if (working && !waiting && e.CloseReason == CloseReason.UserClosing) e.Cancel = true;
        base.OnFormClosing(e);
    }

    void PickFolder(string title)
    {
        var dialog = (IFileDialog)new FileOpenDialog();
        IShellItem item;
        string path;
        dialog.SetOptions(0x20 | 0x40 | 0x800); // folders only, from the file system, must exist
        dialog.SetTitle(title);
        if (dialog.Show(Handle) != 0) return;
        dialog.GetResult(out item);
        item.GetDisplayName(0x80058000, out path);
        // Like every installer: a folder of its own inside the chosen one.
        if (!string.Equals(Path.GetFileName(path), info["name"], StringComparison.OrdinalIgnoreCase)) path = Path.Combine(path, info["name"]);
        Say("dir", path);
    }

    [STAThread]
    static int Main(string[] arguments)
    {
        SetProcessDpiAwarenessContext((IntPtr)(-4));
        SetCurrentProcessExplicitAppUserModelID("TradeBot0.Setup");
        Application.EnableVisualStyles();
        using (var window = new SetupWindow(arguments[0]))
        {
            Application.Run(window);
            // Setup goes on with its ordinary pages by itself; the uninstaller has to be asked.
            if (window.exitCode != 0 && window.info["mode"] == "remove") Process.Start(window.info["setup"], "/ORDINARY");
            return window.exitCode;
        }
    }

    // Setup deletes the temporary folder next, so wait until the browser has let go of it.
    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        Process browser = null;
        try { if (web.CoreWebView2 != null) browser = Process.GetProcessById((int)web.CoreWebView2.BrowserProcessId); }
        catch (Exception problem) { Trace.WriteLine(problem); }
        web.Dispose();
        if (browser != null) browser.WaitForExit(3000);
        try { Directory.Delete(Path.Combine(home, "web"), true); }
        catch (Exception problem) { Trace.WriteLine(problem); }
        base.OnFormClosed(e);
    }

    [StructLayout(LayoutKind.Sequential)] struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr window, int name, ref int value, int size);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr window);
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)] static extern int SetCurrentProcessExplicitAppUserModelID(string id);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr FindWindow(string kind, string title);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern bool SetProp(IntPtr window, string name, IntPtr value);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr GetProp(IntPtr window, string name);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr RemoveProp(IntPtr window, string name);

    [ComImport, Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")] class FileOpenDialog { }
    [ComImport, Guid("42F85136-DB7E-439C-85F1-E4075D135FC8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFileDialog
    {
        [PreserveSig] int Show(IntPtr owner);
        void SetFileTypes(uint count, IntPtr types); void SetFileTypeIndex(uint index); void GetFileTypeIndex(out uint index);
        void Advise(IntPtr events, out uint cookie); void Unadvise(uint cookie);
        void SetOptions(uint options); void GetOptions(out uint options);
        void SetDefaultFolder(IShellItem item); void SetFolder(IShellItem item); void GetFolder(out IShellItem item); void GetCurrentSelection(out IShellItem item);
        void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string name); void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string name);
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
        void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string text); void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string text);
        void GetResult(out IShellItem item);
    }
    [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellItem
    {
        void BindToHandler(IntPtr context, ref Guid handler, ref Guid kind, out IntPtr result);
        void GetParent(out IShellItem item);
        void GetDisplayName(uint form, [MarshalAs(UnmanagedType.LPWStr)] out string name);
    }
}
