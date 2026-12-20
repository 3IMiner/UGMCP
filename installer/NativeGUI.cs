// Native WinForms installer for the NX MCP portable package.
// Yanxiu-style: one EXE detects UG/NX, compiles the GUI bridge, installs the
// custom ribbons/menus, writes install records and wires the DSH bundle.
// No PowerShell is invoked anywhere in this program.
// Build with the .NET Framework 4.x C# compiler shipped with Windows:
//   csc.exe /nologo /target:winexe /out:NX-MCP-安装程序.exe ...
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

internal static class NativeInstaller
{
    private const string Title = "NX MCP 安装程序";
    private const string BundleId = "@local/nx-mcp-portable";
    private const string MenuDirName = "NXMCP";
    private const string PayloadResource = "NxMcpPortablePayload.zip";
    private const string PayloadStamp = "nx-mcp-0.2.0.dev0-v1.1";
    private const string McpServerId = "nx-mcp-portable";
    private static readonly UTF8Encoding Utf8NoBom = new UTF8Encoding(false);
    private static readonly string[] NxProps = { "UGII_BASE_DIR", "INSTALLDIR", "InstallDir", "InstallPath" };
    private static readonly string[] MenuApps =
    {
        "UG_APP_GATEWAY", "UG_APP_MODELING", "UG_APP_DRAFTING", "UG_APP_MANUFACTURING"
    };

    private static string Root;
    private static string BridgeDir;
    private static string BridgeBuild;
    private static string BridgeSource;
    private static string EntryLoader;
    private static string MenuSource;
    private static string BundleDir;
    private static string StateDir;
    private static string WorkspaceDir;
    private static string Records;
    private static string Python;
    private static string Compiler;

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CreateSymbolicLink(string link, string target, int flags);

    [STAThread]
    private static void Main(string[] args)
    {
        InitPaths();

        if (args.Length > 0 && Eq(args[0], "--help"))
        {
            Console.WriteLine("NX MCP 原生安装程序");
            Console.WriteLine("  NX-MCP-Installer.exe                 启动图形安装界面");
            Console.WriteLine("  NX-MCP-Installer.exe --detect         仅列出检测到的 NX 安装");
            Console.WriteLine("  NX-MCP-Installer.exe --install <目录>  静默安装到指定 NX 根目录");
            Console.WriteLine("  NX-MCP-Installer.exe --uninstall <目录> 静默卸载指定 NX 根目录");
            Console.WriteLine("  NX-MCP-Installer.exe --extract        解压内嵌运行时并输出路径");
            return;
        }
        if (args.Length > 0 && Eq(args[0], "--detect"))
        {
            foreach (var root in DetectNx(null)) Console.WriteLine(root);
            return;
        }
        try
        {
            EnsurePayload();
        }
        catch (Exception error)
        {
            if (args.Length == 0)
            {
                MessageBox.Show(error.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }
            throw;
        }
        if (args.Length > 0 && Eq(args[0], "--extract"))
        {
            Console.WriteLine(Root);
            return;
        }

        if (args.Length > 0 && Eq(args[0], "--install") && args.Length > 1)
        {
            ValidatePackage(Console.WriteLine);
            var root = Normalize(string.Join(" ", args, 1, args.Length - 1));
            if (!IsNxRoot(root)) throw new ArgumentException("不是有效的 NX 安装根目录: " + root);
            BuildBridge(root, Console.WriteLine);
            InstallMenus(root, Console.WriteLine);
            UpdateRecords(root, false, Console.WriteLine);
            var selected = new List<string>();
            foreach (var spec in GetClientSpecs()) if (spec.Detected) selected.Add(spec.Id);
            InstallClients(selected, Console.WriteLine);
            Console.WriteLine("安装完成。请重启 NX，并重载/重启对应的 AI 助手。");
            return;
        }
        if (args.Length > 0 && Eq(args[0], "--uninstall") && args.Length > 1)
        {
            var root = Normalize(string.Join(" ", args, 1, args.Length - 1));
            UninstallMenus(root, Console.WriteLine);
            UpdateRecords(root, true, Console.WriteLine);
            UninstallClients(Console.WriteLine);
            Console.WriteLine("卸载完成。请重启 NX 并重载 AI 助手。");
            return;
        }

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new MainForm());
    }

    private static void SetRoot(string root)
    {
        Root = root;
        BridgeDir = Path.Combine(Root, "nx-gui-bridge");
        BridgeBuild = Path.Combine(BridgeDir, "build");
        BridgeSource = Path.Combine(BridgeDir, "NxMcpGuiBridge.cs");
        EntryLoader = Path.Combine(BridgeDir, "EntryLoader.cs");
        MenuSource = Path.Combine(BridgeDir, "menus");
        BundleDir = Path.Combine(Root, "dsh-bundle");
        StateDir = Path.Combine(Root, "state");
        WorkspaceDir = Path.Combine(Root, "workspace");
        Records = Path.Combine(StateDir, "nx-mcp-installs.json");
        Python = Path.Combine(Root, "python.exe");
    }

    private static bool HasLocalPackage()
    {
        return File.Exists(Python) && File.Exists(BridgeSource) && Directory.Exists(MenuSource);
    }

    private static void EnsurePayload()
    {
        if (HasLocalPackage()) return;
        using (Stream payload = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadResource))
        {
            if (payload == null)
            {
                throw new Exception("缺少自带 Python: " + Python +
                    "\r\n请下载完整便携包 NX-MCP-Portable 解压后运行安装器，或使用带嵌入运行时的 NX-MCP-Installer.exe。");
            }
            string baseDir = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrEmpty(baseDir)) baseDir = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            string destination = Path.Combine(baseDir, "NX-MCP-Portable");
            string marker = Path.Combine(destination, ".payload-version");
            bool current = Directory.Exists(destination) &&
                File.Exists(Path.Combine(destination, "python.exe")) &&
                File.Exists(marker) && File.ReadAllText(marker).Trim() == PayloadStamp;
            if (!current)
            {
                if (Directory.Exists(destination)) Directory.Delete(destination, true);
                Directory.CreateDirectory(destination);
                using (var archive = new ZipArchive(payload, ZipArchiveMode.Read))
                {
                    foreach (ZipArchiveEntry entry in archive.Entries)
                    {
                        string relative = entry.FullName.Replace('/', Path.DirectorySeparatorChar);
                        if (relative.EndsWith(Path.DirectorySeparatorChar.ToString())) continue;
                        string target = Path.GetFullPath(Path.Combine(destination, relative));
                        string prefix = destination + Path.DirectorySeparatorChar;
                        if (!target.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) continue;
                        string parent = Path.GetDirectoryName(target);
                        if (!string.IsNullOrEmpty(parent)) Directory.CreateDirectory(parent);
                        entry.ExtractToFile(target, true);
                    }
                }
                File.WriteAllText(marker, PayloadStamp, Utf8NoBom);
            }
            SetRoot(destination);
        }
    }

    private static void InitPaths()
    {
        string root = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location) ?? AppDomain.CurrentDomain.BaseDirectory;
        if (!Directory.Exists(Path.Combine(root, "nx-gui-bridge")) && Directory.Exists(Path.Combine(Directory.GetParent(root).FullName, "nx-gui-bridge")))
            root = Directory.GetParent(root).FullName;
        SetRoot(root);
        var windir = Env("WINDIR");
        if (string.IsNullOrEmpty(windir)) windir = @"C:\Windows";
        Compiler = Path.Combine(windir, @"Microsoft.NET\Framework64\v4.0.30319\csc.exe");
    }

    private sealed class ClientCard : Panel
    {
        private readonly CheckBox check;
        private readonly Label nameLabel;
        private readonly Label stateLabel;
        private readonly PictureBox logo;

        public string ClientId { get; private set; }

        public bool Checked
        {
            get { return check.Checked; }
            set { check.Checked = value; }
        }

        public ClientCard(McpClientSpec spec)
        {
            ClientId = spec.Id;
            Size = new Size(280, 42);
            Margin = new Padding(4, 3, 4, 3);
            BackColor = Color.White;
            Cursor = Cursors.Hand;

            logo = new PictureBox();
            logo.Size = new Size(32, 32);
            logo.Location = new Point(7, 5);
            logo.SizeMode = PictureBoxSizeMode.Zoom;
            logo.BackColor = Color.Transparent;
            logo.Cursor = Cursors.Hand;
            logo.Image = LoadClientIcon(spec);
            logo.Click += Toggle;
            Controls.Add(logo);

            nameLabel = new Label();
            nameLabel.Text = spec.Name;
            nameLabel.AutoSize = false;
            nameLabel.AutoEllipsis = true;
            nameLabel.Location = new Point(44, 4);
            nameLabel.Size = new Size(174, 18);
            nameLabel.Font = new Font("Microsoft YaHei UI", 9F, FontStyle.Bold);
            nameLabel.ForeColor = Color.FromArgb(15, 23, 42);
            nameLabel.BackColor = Color.Transparent;
            nameLabel.Cursor = Cursors.Hand;
            nameLabel.Click += Toggle;
            Controls.Add(nameLabel);

            stateLabel = new Label();
            stateLabel.Text = spec.Detected ? "已检测" : "未检测 · 可手动勾选";
            stateLabel.AutoSize = true;
            stateLabel.Location = new Point(45, 23);
            stateLabel.Font = new Font("Microsoft YaHei UI", 7.5F);
            stateLabel.ForeColor = spec.Detected ? Color.FromArgb(22, 163, 74) : Color.FromArgb(148, 163, 184);
            stateLabel.BackColor = Color.Transparent;
            stateLabel.Cursor = Cursors.Hand;
            stateLabel.Click += Toggle;
            Controls.Add(stateLabel);

            check = new CheckBox();
            check.Text = "接入";
            check.AutoSize = true;
            check.Font = new Font("Microsoft YaHei UI", 8F);
            check.Location = new Point(220, 11);
            check.BackColor = Color.Transparent;
            check.Checked = spec.Detected;
            check.CheckedChanged += delegate { Invalidate(); };
            Controls.Add(check);

            Click += Toggle;
            Paint += delegate(object sender, PaintEventArgs e)
            {
                e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
                var rect = new Rectangle(0, 0, Width - 1, Height - 1);
                using (var path = RoundedPath(rect, 7))
                {
                    using (var fill = new SolidBrush(check.Checked ? Color.FromArgb(239, 246, 255) : Color.FromArgb(248, 250, 252)))
                        e.Graphics.FillPath(fill, path);
                    using (var pen = new Pen(check.Checked ? Color.FromArgb(79, 107, 230) : Color.FromArgb(226, 232, 240), 1f))
                        e.Graphics.DrawPath(pen, path);
                }
            };
        }

        private void Toggle(object sender, EventArgs e)
        {
            check.Checked = !check.Checked;
        }

        private static Image LoadClientIcon(McpClientSpec spec)
        {
            using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("ClientIcons." + spec.Id + ".png"))
            {
                if (stream != null)
                {
                    using (var source = new Bitmap(stream))
                        return new Bitmap(source, new Size(32, 32));
                }
            }
            var fallback = new Bitmap(32, 32);
            using (var g = Graphics.FromImage(fallback))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                using (var path = RoundedPath(new Rectangle(0, 0, 32, 32), 7))
                using (var fill = new SolidBrush(spec.BadgeColor))
                    g.FillPath(fill, path);
                using (var font = new Font("Segoe UI", 8.5F, FontStyle.Bold))
                using (var brush = new SolidBrush(Color.White))
                using (var format = new StringFormat())
                {
                    format.Alignment = StringAlignment.Center;
                    format.LineAlignment = StringAlignment.Center;
                    g.DrawString(spec.Badge, font, brush, new RectangleF(0, 0, 32, 32), format);
                }
            }
            return fallback;
        }

        private static GraphicsPath RoundedPath(Rectangle rect, int radius)
        {
            var path = new GraphicsPath();
            int d = radius * 2;
            path.AddArc(rect.Left, rect.Top, d, d, 180, 90);
            path.AddArc(rect.Right - d, rect.Top, d, d, 270, 90);
            path.AddArc(rect.Right - d, rect.Bottom - d, d, d, 0, 90);
            path.AddArc(rect.Left, rect.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }
    }

    private sealed class MainForm : Form
    {
        private const int AccentR = 79;
        private const int AccentG = 107;
        private const int AccentB = 230;

        private readonly Panel header = new Panel();
        private readonly Label headerTitle = new Label();
        private readonly Label headerBadge = new Label();
        private readonly ComboBox list = new ComboBox();
        private readonly Button browseBtn = new Button();
        private readonly Button installBtn = new Button();
        private readonly Button uninstallBtn = new Button();
        private readonly Button statusBtn = new Button();
        private readonly Button detectBtn = new Button();
        private readonly FlowLayoutPanel clientPanel = new FlowLayoutPanel();
        private readonly Panel footer = new Panel();
        private readonly Label statusLamp = new Label();
        private readonly Label statusLabel = new Label();
        private readonly ProgressBar progress = new ProgressBar();
        private readonly TextBox logBox = new TextBox();
        private bool busy;

        public MainForm()
        {
            Text = Title;
            ClientSize = new Size(640, 650);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            Font = new Font("Microsoft YaHei UI", 9F);
            BackColor = Color.White;
            ForeColor = Color.FromArgb(30, 41, 59);
            Icon = CreateIcon();

            header.Dock = DockStyle.Top;
            header.Height = 48;
            header.BackColor = Color.White;
            header.Padding = new Padding(16, 8, 16, 8);
            headerTitle.Text = Title;
            headerTitle.Font = new Font("Microsoft YaHei UI", 13F, FontStyle.Bold);
            headerTitle.ForeColor = Color.FromArgb(15, 23, 42);
            headerTitle.AutoSize = true;
            headerTitle.Location = new Point(16, 8);
            headerBadge.Text = "NX MCP";
            headerBadge.Font = new Font("Microsoft YaHei UI", 8.5F, FontStyle.Bold);
            headerBadge.ForeColor = Color.White;
            headerBadge.BackColor = Color.FromArgb(AccentR, AccentG, AccentB);
            headerBadge.TextAlign = ContentAlignment.MiddleCenter;
            headerBadge.Size = new Size(58, 20);
            headerBadge.Location = new Point(566, 12);
            header.Controls.Add(headerTitle);
            header.Controls.Add(headerBadge);
            var underline = new Panel { Dock = DockStyle.Bottom, Height = 2, BackColor = Color.FromArgb(226, 232, 240) };
            header.Controls.Add(underline);
            Controls.Add(header);

            var pathLabel = new Label { Text = "NX 安装路径", AutoSize = true, Location = new Point(20, 62) };
            list.DropDownStyle = ComboBoxStyle.DropDown;
            list.AutoCompleteMode = AutoCompleteMode.SuggestAppend;
            list.AutoCompleteSource = AutoCompleteSource.ListItems;
            list.Location = new Point(104, 58);
            list.Width = 428;
            list.Height = 26;
            list.Font = new Font("Microsoft YaHei UI", 9F);
            list.SelectedIndexChanged += (_, __) =>
            {
                if (list.SelectedItem != null) list.Text = (string)list.SelectedItem;
            };
            StyleButton(browseBtn, "浏览", Color.FromArgb(241, 245, 249), Color.FromArgb(51, 65, 85));
            browseBtn.Location = new Point(544, 57);
            browseBtn.Width = 76;
            browseBtn.Height = 28;
            browseBtn.Click += Browse;
            Controls.Add(pathLabel);
            Controls.Add(list);
            Controls.Add(browseBtn);

            StyleButton(detectBtn, "重新检测", Color.FromArgb(239, 246, 255), Color.FromArgb(AccentR, AccentG, AccentB));
            detectBtn.Location = new Point(20, 93);
            detectBtn.Width = 96;
            detectBtn.Height = 28;
            detectBtn.Click += (_, __) => Run(Detect, null);

            StyleButton(installBtn, "安装", Color.FromArgb(AccentR, AccentG, AccentB), Color.White);
            StyleButton(uninstallBtn, "卸载", Color.FromArgb(255, 241, 238), Color.FromArgb(190, 85, 85));
            StyleButton(statusBtn, "状态", Color.FromArgb(241, 245, 249), Color.FromArgb(51, 65, 85));
            installBtn.Location = new Point(124, 93);
            uninstallBtn.Location = new Point(228, 93);
            statusBtn.Location = new Point(332, 93);
            installBtn.Width = uninstallBtn.Width = statusBtn.Width = 96;
            installBtn.Height = uninstallBtn.Height = statusBtn.Height = 28;
            installBtn.Click += (_, __) => RunAction(false);
            uninstallBtn.Click += (_, __) => RunAction(true);
            statusBtn.Click += (_, __) => Run(Status, null);
            Controls.Add(detectBtn);
            Controls.Add(installBtn);
            Controls.Add(uninstallBtn);
            Controls.Add(statusBtn);

            var clientLabel = new Label { Text = "AI 助手 / MCP 客户端（自动检测，可多选）", AutoSize = true, Location = new Point(20, 130), Font = new Font("Microsoft YaHei UI", 9.5F, FontStyle.Bold), ForeColor = Color.FromArgb(15, 23, 42) };
            var hintLabel = new Label { Text = "勾选后点“安装”写入对应 MCP 配置", AutoSize = true, Location = new Point(426, 133), Font = new Font("Microsoft YaHei UI", 8F), ForeColor = Color.FromArgb(100, 116, 139) };
            clientPanel.Location = new Point(20, 150);
            clientPanel.Size = new Size(600, 258);
            clientPanel.FlowDirection = FlowDirection.LeftToRight;
            clientPanel.WrapContents = true;
            clientPanel.AutoScroll = true;
            clientPanel.Padding = new Padding(2, 3, 2, 3);
            clientPanel.BackColor = Color.White;
            Controls.Add(clientLabel);
            Controls.Add(hintLabel);
            Controls.Add(clientPanel);

            logBox.Location = new Point(20, 424);
            logBox.Size = new Size(600, 178);
            logBox.Multiline = true;
            logBox.ReadOnly = true;
            logBox.ScrollBars = ScrollBars.Vertical;
            logBox.BackColor = Color.FromArgb(248, 250, 253);
            logBox.Font = new Font("Microsoft YaHei UI", 9F);
            logBox.BorderStyle = BorderStyle.None;
            Controls.Add(logBox);

            footer.Dock = DockStyle.Bottom;
            footer.Height = 30;
            footer.BackColor = Color.FromArgb(248, 250, 253);
            statusLamp.Text = "●";
            statusLamp.Font = new Font("Microsoft YaHei UI", 11F);
            statusLamp.ForeColor = Color.FromArgb(34, 163, 132);
            statusLamp.AutoSize = true;
            statusLamp.Location = new Point(16, 5);
            statusLabel.Text = "就绪";
            statusLabel.ForeColor = Color.FromArgb(100, 116, 139);
            statusLabel.AutoSize = true;
            statusLabel.Location = new Point(32, 6);
            progress.Dock = DockStyle.Right;
            progress.Width = 110;
            progress.Height = 12;
            progress.MarqueeAnimationSpeed = 40;
            progress.Visible = false;
            footer.Controls.Add(statusLamp);
            footer.Controls.Add(statusLabel);
            footer.Controls.Add(progress);
            Controls.Add(footer);

            Append("准备就绪。安装/卸载前请完全关闭 NX。");
            Detect(Append);
        }

        private static Icon CreateIcon()
        {
            try
            {
                var path = Path.Combine(Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location), "setup", "app-icon.png");
                if (File.Exists(path))
                {
                    using (var bmp = new Bitmap(path))
                        return Icon.FromHandle(bmp.GetHicon());
                }
            }
            catch { }
            return SystemIcons.Application;
        }

        private static void StyleButton(Button button, string text, Color back, Color fore)
        {
            button.Text = text;
            button.FlatStyle = FlatStyle.Flat;
            button.FlatAppearance.BorderSize = 0;
            button.BackColor = back;
            button.ForeColor = fore;
            button.Padding = new Padding(4, 2, 4, 2);
            button.Cursor = Cursors.Hand;
            button.Font = new Font("Microsoft YaHei UI", 9F);
        }

        private void Browse(object sender, EventArgs e)
        {
            using (var dialog = new FolderBrowserDialog { Description = "选择 NX 安装根目录", ShowNewFolderButton = false })
            {
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                list.Text = dialog.SelectedPath;
            }
        }

        private void RunAction(bool uninstall)
        {
            var root = list.Text.Trim();
            if (root.Length == 0 || !IsNxRoot(root))
            {
                MessageBox.Show(this, "请先检测或选择有效的 NX 安装根目录。", Title);
                return;
            }
            var message = uninstall
                ? "确定卸载所选 NX MCP 菜单并撤销 AI 助手接线吗？"
                : "确定安装 NX MCP 到所选版本吗？";
            if (MessageBox.Show(this, message + "\n\n" + root,
                    Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            var selectedClients = SelectedClientIds();

            Run(log =>
            {
                if (!uninstall) ValidatePackage(log);
                if (NxRunning()) throw new Exception("检测到 NX 正在运行，请先完全关闭 NX 再继续。");
                if (!IsNxRoot(root)) throw new Exception("不是有效的 NX 安装根目录: " + root);
                log("=== " + (uninstall ? "卸载" : "安装") + " " + root + " ===");
                if (uninstall)
                {
                    UninstallMenus(root, log);
                }
                else
                {
                    BuildBridge(root, log);
                    InstallMenus(root, log);
                }
                UpdateRecords(root, uninstall, log);
                if (uninstall) UninstallClients(log);
                else InstallClients(selectedClients, log);
                log(uninstall
                    ? "卸载完成。请重启 NX 并重载 AI 助手。"
                    : "安装完成。请重启 NX，并重载/重启对应的 AI 助手。");
            }, null);
        }

        private void Detect(Action<string> log)
        {
            var roots = DetectNx(log);
            var specs = GetClientSpecs();
            if (InvokeRequired)
            {
                BeginInvoke(new Action(() => { FillList(roots); FillClients(specs); }));
            }
            else
            {
                FillList(roots);
                FillClients(specs);
            }
            var names = new List<string>();
            foreach (var spec in specs) if (spec.Detected) names.Add(spec.Name);
            log("检测到 AI 助手/MCP 客户端: " + (names.Count > 0 ? string.Join(", ", names.ToArray()) : "无（可手动勾选）"));
            log("检测完成，共 " + roots.Count + " 个 NX 安装。");
        }

        private void FillClients(List<McpClientSpec> specs)
        {
            clientPanel.SuspendLayout();
            foreach (Control c in clientPanel.Controls) c.Dispose();
            clientPanel.Controls.Clear();
            foreach (var spec in specs)
            {
                clientPanel.Controls.Add(new ClientCard(spec));
            }
            clientPanel.ResumeLayout();
        }

        private List<string> SelectedClientIds()
        {
            var ids = new List<string>();
            foreach (Control c in clientPanel.Controls)
            {
                var card = c as ClientCard;
                if (card != null && card.Checked) ids.Add(card.ClientId);
            }
            return ids;
        }

        private void FillList(List<string> roots)
        {
            var current = list.Text.Trim();
            list.Items.Clear();
            foreach (var root in roots) list.Items.Add(root);
            if (current.Length > 0) list.Text = current;
            else if (list.Items.Count > 0) list.SelectedIndex = 0;
        }

        private void Status(Action<string> log)
        {
            var roots = DetectNx(log);
            if (InvokeRequired) BeginInvoke(new Action(() => FillList(roots)));
            else FillList(roots);
            foreach (var root in roots)
            {
                var installed = Directory.Exists(Path.Combine(root, MenuDirName));
                log(root + "  菜单" + (installed ? "已安装" : "未安装"));
            }
            foreach (var record in ReadRecords())
            {
                var root = Get(record, "NxRoot");
                if (root.Length > 0) log("安装记录: " + root + "  " + Get(record, "InstalledAt"));
            }
            log("DSH profile: " + ProfileDir());
            log("Bundle: " + BundleDir);
            log("Package: " + Root);
        }

        private void Run(Action<Action<string>> worker, Action done)
        {
            if (busy) return;
            busy = true;
            SetControls(false);
            progress.Style = ProgressBarStyle.Marquee;
            progress.Visible = true;
            SetStatus("处理中…", Color.FromArgb(79, 107, 230));
            var thread = new Thread(() =>
            {
                try { worker(Append); }
                catch (Exception ex) { Append("错误: " + ex.Message); }
                finally
                {
                    if (IsHandleCreated && !IsDisposed)
                    {
                        BeginInvoke(new Action(() =>
                        {
                            busy = false;
                            SetControls(true);
                            progress.Style = ProgressBarStyle.Blocks;
                            progress.Value = 100;
                            progress.Visible = false;
                            SetStatus("就绪", Color.FromArgb(34, 163, 132));
                            if (done != null) done();
                        }));
                    }
                }
            });
            thread.IsBackground = true;
            thread.Start();
        }

        private void SetStatus(string text, Color color)
        {
            if (footer.InvokeRequired)
            {
                BeginInvoke(new Action(() => SetStatus(text, color)));
                return;
            }
            statusLabel.Text = text;
            statusLamp.ForeColor = color;
        }

        private void SetControls(bool enabled)
        {
            foreach (var c in new Control[]
            {
                detectBtn, browseBtn, installBtn, uninstallBtn, statusBtn, list, clientPanel
            }) c.Enabled = enabled;
        }

        private void Append(string text)
        {
            if (logBox.InvokeRequired) { BeginInvoke(new Action<string>(Append), text); return; }
            var prefix = text.StartsWith("===") ? "" : "- ";
            logBox.AppendText(prefix + text);
            logBox.AppendText(Environment.NewLine);
        }
    }

    // ------------------------------------------------------------------ NX 检测 ---

    private static List<string> DetectNx(Action<string> log)
    {
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var roots = new List<string>();
        Action<string> add = raw =>
        {
            var full = Normalize(raw);
            if (full.Length == 0 || !IsNxRoot(full) || !seen.Add(full)) return;
            roots.Add(full);
        };

        foreach (var name in new[] { "UGII_BASE_DIR", "UGII_ROOT_DIR", "NX_ROOT" })
        {
            add(EnvTarget(name, EnvironmentVariableTarget.Process));
            add(EnvTarget(name, EnvironmentVariableTarget.Machine));
            add(EnvTarget(name, EnvironmentVariableTarget.User));
        }

        foreach (var view in new[] { RegistryView.Registry64, RegistryView.Registry32 })
        {
            using (var lm = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, view))
            {
                ScanSiemens(lm, @"SOFTWARE\Siemens", add);
                ScanSiemens(lm, @"SOFTWARE\WOW6432Node\Siemens", add);
                ScanUninstall(lm, add);
            }
        }
        using (var cu = RegistryKey.OpenBaseKey(RegistryHive.CurrentUser, RegistryView.Default))
        {
            ScanSiemens(cu, @"SOFTWARE\Siemens", add);
            ScanUninstall(cu, add);
        }

        foreach (var prefix in CommonProgramFolders())
        {
            var siemens = Path.Combine(prefix, "Siemens");
            if (!Directory.Exists(siemens)) continue;
            try
            {
                foreach (var dir in Directory.GetDirectories(siemens, "NX*")) add(dir);
            }
            catch { }
        }

        foreach (var record in ReadRecords())
        {
            var root = Get(record, "NxRoot");
            add(root);
            if (root.Length == 0) continue;
            var cfg = Path.Combine(root, MenuDirName, "startup", "gui-bridge.json");
            if (!File.Exists(cfg)) continue;
            try
            {
                var text = File.ReadAllText(cfg, Utf8NoBom);
                if (!text.Contains("state_dir")) continue;
                var baseDir = Directory.GetParent(Directory.GetParent(Directory.GetParent(cfg).FullName).FullName).FullName;
                add(baseDir);
            }
            catch { }
        }

        if (log != null) log("NX 检测完成：" + roots.Count + " 个候选。");
        return roots;
    }

    private static void ScanSiemens(RegistryKey hive, string path, Action<string> add)
    {
        try
        {
            using (var key = hive.OpenSubKey(path))
            {
                if (key == null) return;
                foreach (var name in key.GetSubKeyNames())
                {
                    if (!name.StartsWith("NX", StringComparison.OrdinalIgnoreCase)) continue;
                    try
                    {
                        using (var sub = key.OpenSubKey(name))
                        {
                            if (sub == null) continue;
                            foreach (var prop in NxProps)
                            {
                                var value = sub.GetValue(prop);
                                if (value != null) add(value.ToString());
                            }
                        }
                        var match = Regex.Match(name, @"NX\s*(\d+)", RegexOptions.IgnoreCase);
                        if (!match.Success) continue;
                        foreach (var prefix in CommonProgramFolders())
                            add(Path.Combine(prefix, "Siemens", "NX" + match.Groups[1].Value));
                    }
                    catch { }
                }
            }
        }
        catch { }
    }

    private static void ScanUninstall(RegistryKey hive, Action<string> add)
    {
        const string path = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall";
        try
        {
            using (var key = hive.OpenSubKey(path))
            {
                if (key == null) return;
                foreach (var name in key.GetSubKeyNames())
                {
                    try
                    {
                        using (var sub = key.OpenSubKey(name))
                        {
                            if (sub == null) continue;
                            var display = sub.GetValue("DisplayName") as string ?? "";
                            if (!display.StartsWith("Siemens NX", StringComparison.OrdinalIgnoreCase) &&
                                !display.StartsWith("UG NX", StringComparison.OrdinalIgnoreCase)) continue;
                            var loc = sub.GetValue("InstallLocation");
                            var dir = sub.GetValue("InstallDir");
                            if (loc != null) add(loc.ToString());
                            if (dir != null) add(dir.ToString());
                        }
                    }
                    catch { }
                }
            }
        }
        catch { }
    }

    private static IEnumerable<string> CommonProgramFolders()
    {
        var list = new List<string>();
        Action<string> add = p =>
        {
            if (string.IsNullOrEmpty(p) || list.Exists(x => Eq(x, p))) return;
            list.Add(p.TrimEnd('\\', '/'));
        };
        add(Env("ProgramFiles"));
        add(Env("ProgramFiles(x86)"));
        add(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles));
        add(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86));
        add(@"C:\Program Files");
        add(@"C:\Program Files (x86)");
        add(@"D:\Program Files");
        add(@"D:\Program Files (x86)");
        return list;
    }

    private static bool IsNxRoot(string path)
    {
        if (path.Length == 0) return false;
        return Directory.Exists(Path.Combine(path, "UGII")) &&
               (File.Exists(Path.Combine(path, "NXBIN", "managed", "NXOpen.dll")) ||
                File.Exists(Path.Combine(path, "UGII", "managed", "NXOpen.dll")));
    }

    private static bool NxRunning()
    {
        foreach (var p in Process.GetProcesses())
        {
            try
            {
                string name = p.ProcessName.ToLowerInvariant();
                if (name == "ugraf" || name == "nx" || name == "run_journal") return true;
            }
            catch { }
        }
        return false;
    }

    // ---------------------------------------------------------- 安装 / 卸载主体 ---

    private static void ValidatePackage(Action<string> log)
    {
        if (!File.Exists(Python)) throw new Exception("缺少自带 Python: " + Python);
        if (!File.Exists(Compiler)) throw new Exception("缺少 .NET Framework 编译器: " + Compiler);
        foreach (var file in new[]
        {
            BridgeSource, EntryLoader,
            Path.Combine(MenuSource, "definitions_nxmcp.btn"),
            Path.Combine(MenuSource, "nxmcp_main_menu.men"),
            Path.Combine(MenuSource, "rbn_nxmcp.rtb")
        })
        {
            if (!File.Exists(file)) throw new Exception("缺少安装包文件: " + file);
        }
        RunChecked(Python, "-c \"import nx_mcp, mcp, pydantic\"", log, "自带 Python 组件校验失败");
        log("安装包校验通过。");
    }

    private static string FindManaged(string nxRoot)
    {
        var a = Path.Combine(nxRoot, "NXBIN", "managed");
        var b = Path.Combine(nxRoot, "UGII", "managed");
        if (File.Exists(Path.Combine(a, "NXOpen.dll"))) return a;
        if (File.Exists(Path.Combine(b, "NXOpen.dll"))) return b;
        throw new Exception("找不到 NXOpen.dll（已尝试 " + a + " 和 " + b + "）");
    }

    private static void BuildBridge(string nxRoot, Action<string> log)
    {
        var managed = FindManaged(nxRoot);
        Directory.CreateDirectory(BridgeBuild);

        var bridgeOut = Path.Combine(BridgeBuild, "NxMcpGuiBridge.dll");
        var args = new StringBuilder();
        args.Append("/nologo /target:library /optimize+ /warn:4 /out:").Append(Q(bridgeOut));
        foreach (var asm in new[] { "NXOpen.dll", "NXOpen.UF.dll", "NXOpenUI.dll", "NXOpen.Utilities.dll" })
        {
            var full = Path.Combine(managed, asm);
            if (File.Exists(full)) args.Append(" /reference:").Append(Q(full));
        }
        args.Append(" /reference:System.Windows.Forms.dll ");
        args.Append(Q(BridgeSource));
        RunChecked(Compiler, args.ToString(), log, "GUI 桥编译失败");
        log("已编译 " + bridgeOut);

        var entries = new[]
        {
            new[] { "NxMcpConnect", "Connect" },
            new[] { "NxMcpDisconnect", "Disconnect" },
            new[] { "NxMcpDetails", "Details" }
        };
        foreach (var entry in entries)
        {
            var name = entry[0];
            var source = Path.Combine(BridgeBuild, name + ".cs");
            WriteUtf8NoBom(source,
                "public class " + name + "\r\n" +
                "{\r\n" +
                "    public static void Main()\r\n" +
                "    {\r\n" +
                "        NxMcpEntryLoader.Invoke(\"" + entry[1] + "\");\r\n" +
                "    }\r\n" +
                "}\r\n");
            var output = Path.Combine(BridgeBuild, name + ".dll");
            var a = "/nologo /target:library /optimize+ /warn:4 /out:" + Q(output) +
                    " " + Q(source) + " " + Q(EntryLoader);
            RunChecked(Compiler, a, log, name + " 按钮 DLL 编译失败");
            log("已编译 " + output);
        }
    }

    private static void InstallMenus(string nxRoot, Action<string> log)
    {
        var custom = Path.Combine(nxRoot, MenuDirName);
        var startup = Path.Combine(custom, "startup");
        var application = Path.Combine(custom, "application");
        Directory.CreateDirectory(startup);
        Directory.CreateDirectory(application);

        log("生成工具栏图标…");
        WriteIcon(Path.Combine(application, "NxMcpConnect.bmp"), GlyphRing, 0, 153, 68);
        WriteIcon(Path.Combine(application, "NxMcpDisconnect.bmp"), GlyphSlash, 205, 60, 60);
        WriteIcon(Path.Combine(application, "NxMcpDetails.bmp"), GlyphInfo, 25, 110, 190);

        log("部署 DLL…");
        var layout = new Dictionary<string, string>
        {
            { "NxMcpGuiBridge.dll", startup },
            { "NxMcpConnect.dll", application },
            { "NxMcpDisconnect.dll", application },
            { "NxMcpDetails.dll", application }
        };
        foreach (var kv in layout)
            CopyIfChanged(Path.Combine(BridgeBuild, kv.Key), Path.Combine(kv.Value, kv.Key), log);

        TryDelete(Path.Combine(application, "NxMcpGuiBridge.dll"));
        foreach (var name in new[] { "NxMcpConnect.dll", "NxMcpDisconnect.dll", "NxMcpDetails.dll" })
            TryDelete(Path.Combine(startup, name));

        foreach (var staged in SafeGetFiles(startup, "*.dll.new"))
        {
            var target = Path.Combine(startup, Path.GetFileNameWithoutExtension(staged));
            var source = Path.Combine(BridgeBuild, Path.GetFileNameWithoutExtension(staged));
            if (!File.Exists(target) || !File.Exists(source)) continue;
            if (!Eq(Hash(staged), Hash(source), false))
            {
                log("忽略未验证的暂存文件: " + staged);
                continue;
            }
            CopyIfChanged(staged, target, log);
            TryDelete(staged);
            log("已安装暂存更新: " + target);
        }

        log("写入 NX 菜单文件（GBK）…");
        WriteGbk(Path.Combine(MenuSource, "definitions_nxmcp.btn"), Path.Combine(startup, "definitions_nxmcp.btn"));
        WriteGbk(Path.Combine(MenuSource, "nxmcp_main_menu.men"), Path.Combine(startup, "nxmcp_main_menu.men"));
        foreach (var app in MenuApps)
        {
            var profileDir = Path.Combine(application, "profiles", app);
            Directory.CreateDirectory(profileDir);
            WriteGbk(Path.Combine(MenuSource, "rbn_nxmcp.rtb"), Path.Combine(profileDir, "rbn_nxmcp.rtb"));
        }

        var config = "{\"state_dir\":" + Json.Quote(StateDir) + ",\"workspace\":" + Json.Quote(WorkspaceDir) + "}";
        WriteUtf8NoBom(Path.Combine(startup, "gui-bridge.json"), config);
        RegisterCustomDir(nxRoot, custom, log);
    }

    private static void UninstallMenus(string nxRoot, Action<string> log)
    {
        var custom = Path.Combine(nxRoot, MenuDirName);
        var dat = Path.Combine(nxRoot, "UGII", "menus", "custom_dirs.dat");
        if (File.Exists(dat))
        {
            var attrs = File.GetAttributes(dat);
            var readOnly = (attrs & FileAttributes.ReadOnly) != 0;
            if (readOnly) File.SetAttributes(dat, attrs & ~FileAttributes.ReadOnly);
            try
            {
                var text = File.ReadAllText(dat);
                var lines = text.Split(new[] { "\r\n", "\n", "\r" }, StringSplitOptions.None);
                var kept = new List<string>();
                foreach (var line in lines)
                    if (!line.Trim().Equals(custom, StringComparison.OrdinalIgnoreCase)) kept.Add(line);
                var updated = string.Join("\r\n", kept.ToArray()) + "\r\n";
                if (!Eq(text, updated, false))
                {
                    WriteUtf8NoBom(dat, updated);
                    log("已从 custom_dirs.dat 移除: " + custom);
                }
            }
            finally
            {
                if (readOnly) File.SetAttributes(dat, File.GetAttributes(dat) | FileAttributes.ReadOnly);
            }
        }

        if (Directory.Exists(custom))
        {
            try
            {
                Directory.Delete(custom, true);
                log("已删除 " + custom);
            }
            catch (Exception ex)
            {
                log("警告：无法完全删除 " + custom + "（NX 可能仍在运行）: " + ex.Message);
            }
        }
        else log("NX 菜单目录不存在，无需删除: " + custom);
    }

    private static void RegisterCustomDir(string nxRoot, string custom, Action<string> log)
    {
        var dat = Path.Combine(nxRoot, "UGII", "menus", "custom_dirs.dat");
        if (!File.Exists(dat)) throw new Exception("找不到 custom_dirs.dat: " + dat);
        var text = File.ReadAllText(dat);
        if (text.IndexOf(custom, StringComparison.OrdinalIgnoreCase) >= 0)
        {
            log("custom_dirs.dat 已登记: " + custom);
            return;
        }

        var backup = dat + ".nxmcp-backup";
        if (!File.Exists(backup)) File.Copy(dat, backup, true);
        log("已备份 custom_dirs.dat → " + backup);

        var attrs = File.GetAttributes(dat);
        var readOnly = (attrs & FileAttributes.ReadOnly) != 0;
        if (readOnly) File.SetAttributes(dat, attrs & ~FileAttributes.ReadOnly);
        try
        {
            var prefix = "";
            var bytes = File.ReadAllBytes(dat);
            if (bytes.Length > 0 && bytes[bytes.Length - 1] != 10 && bytes[bytes.Length - 1] != 13) prefix = "\r\n";
            var append = Encoding.ASCII.GetBytes(prefix + custom + "\r\n");
            using (var fs = new FileStream(dat, FileMode.Append, FileAccess.Write))
                fs.Write(append, 0, append.Length);
            log("已在 custom_dirs.dat 登记: " + custom);
        }
        finally
        {
            if (readOnly) File.SetAttributes(dat, File.GetAttributes(dat) | FileAttributes.ReadOnly);
        }
    }

    // ------------------------------------------------------------ DSH bundle 接线 ---

    private sealed class McpClientSpec
    {
        public string Id;
        public string Name;
        public string Badge;
        public Color BadgeColor;
        public string Kind;
        public string ConfigPath;
        public bool Detected;
    }

    private static List<McpClientSpec> GetClientSpecs()
    {
        string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        string appdata = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        var specs = new List<McpClientSpec>();
        Action<string, string, string, Color, string, string, bool> add = (id, name, badge, color, kind, path, detected) =>
        {
            specs.Add(new McpClientSpec { Id = id, Name = name, Badge = badge, BadgeColor = color, Kind = kind, ConfigPath = path, Detected = detected });
        };
        add("workbuddy", "WorkBuddy", "W", Color.FromArgb(37, 99, 235), "json", Path.Combine(home, ".workbuddy", "mcp.json"),
            Directory.Exists(Path.Combine(home, ".workbuddy")) || Directory.Exists(Path.Combine(appdata, "WorkBuddy")));
        add("codex", "Codex", "CX", Color.FromArgb(16, 163, 127), "toml", Path.Combine(home, ".codex", "config.toml"),
            Directory.Exists(Path.Combine(home, ".codex")));
        add("claude", "Claude Code", "AI", Color.FromArgb(217, 119, 87), "json", Path.Combine(home, ".claude", "mcp.json"),
            Directory.Exists(Path.Combine(home, ".claude")));
        add("codebuddy", "CodeBuddy", "CB", Color.FromArgb(124, 58, 237), "json", Path.Combine(home, ".codebuddy", "mcp.json"),
            Directory.Exists(Path.Combine(home, ".codebuddy")));
        add("dsh", "DeepSeek Harness", "DS", Color.FromArgb(79, 107, 230), "dsh", Path.Combine(ProfileDir(), "package.json"),
            Directory.Exists(Path.Combine(home, ".dsh")));
        add("cursor", "Cursor", "Cu", Color.FromArgb(17, 24, 39), "json", Path.Combine(home, ".cursor", "mcp.json"),
            Directory.Exists(Path.Combine(home, ".cursor")) || Directory.Exists(Path.Combine(appdata, "Cursor")));
        add("claude-desktop", "Claude Desktop", "CD", Color.FromArgb(190, 90, 60), "json", Path.Combine(appdata, "Claude", "claude_desktop_config.json"),
            Directory.Exists(Path.Combine(appdata, "Claude")));
        add("vscode", "VS Code", "VS", Color.FromArgb(0, 122, 204), "json", Path.Combine(appdata, "Code", "User", "mcp.json"),
            Directory.Exists(Path.Combine(appdata, "Code", "User")));
        add("windsurf", "Windsurf", "WS", Color.FromArgb(22, 163, 148), "json", Path.Combine(home, ".codeium", "windsurf", "mcp_config.json"),
            Directory.Exists(Path.Combine(home, ".codeium", "windsurf")) || Directory.Exists(Path.Combine(appdata, "Windsurf")));
        return specs;
    }

    private static string Forward(string path)
    {
        return path.Replace((char)92, (char)47);
    }

    private static void BackupOnce(string path)
    {
        string backup = path + ".nxmcp-backup";
        if (File.Exists(path) && !File.Exists(backup)) File.Copy(path, backup);
    }

    private static void SetJsonServer(Json root)
    {
        var servers = root.GetObject("mcpServers");
        servers.RemoveKey(McpServerId);
        var entry = servers.GetObject(McpServerId);
        entry.Set("command", Forward(Python));
        entry.RemoveKey("args");
        var args = entry.GetArray("args");
        args.Add("-m");
        args.Add("nx_mcp.server");
        entry.RemoveKey("env");
        var env = entry.GetObject("env");
        env.Set("PYTHONIOENCODING", "utf-8");
        env.Set("PYTHONUTF8", "1");
        env.Set("NX_MCP_WORKSPACE", Forward(WorkspaceDir));
        env.Set("NX_MCP_STATE_DIR", Forward(StateDir));
    }

    private static void WriteJsonClient(McpClientSpec spec, Action<string> log)
    {
        string directory = Path.GetDirectoryName(spec.ConfigPath);
        if (!string.IsNullOrEmpty(directory)) Directory.CreateDirectory(directory);
        string text = File.Exists(spec.ConfigPath) ? File.ReadAllText(spec.ConfigPath, Encoding.UTF8) : "";
        Json root = text.Trim().Length == 0 ? Json.Parse("{}") : Json.Parse(text);
        SetJsonServer(root);
        if (File.Exists(spec.ConfigPath)) BackupOnce(spec.ConfigPath);
        WriteUtf8NoBom(spec.ConfigPath, root.ToJson() + ((char)10).ToString());
        log("已写入 " + spec.Name + " MCP 配置: " + spec.ConfigPath);
    }

    private static void RemoveJsonClient(McpClientSpec spec, Action<string> log)
    {
        if (!File.Exists(spec.ConfigPath)) return;
        string text = File.ReadAllText(spec.ConfigPath, Encoding.UTF8);
        if (text.Trim().Length == 0) return;
        try
        {
            Json root = Json.Parse(text);
            var servers = root.GetObject("mcpServers");
            servers.RemoveKey(McpServerId);
            WriteUtf8NoBom(spec.ConfigPath, root.ToJson() + ((char)10).ToString());
            log("已移除 " + spec.Name + " MCP 配置: " + spec.ConfigPath);
        }
        catch (Exception error) { log("警告：无法更新 " + spec.Name + " 配置: " + error.Message); }
    }

    private static string TomlString(string value)
    {
        return ((char)34).ToString() + value + ((char)34).ToString();
    }

    private static string[] TomlLines(string text)
    {
        string nl = ((char)10).ToString();
        return text.Replace(((char)13).ToString() + nl, nl).Split(new char[] { (char)10 }, StringSplitOptions.None);
    }

    private static bool IsOurTomlHeader(string trimmed)
    {
        return trimmed == "[mcp_servers." + McpServerId + "]" ||
               trimmed == "[mcp_servers." + McpServerId + ".env]";
    }

    private static void WriteTomlClient(McpClientSpec spec, Action<string> log)
    {
        string nl = ((char)10).ToString();
        var kept = new List<string>();
        bool inside = false;
        if (File.Exists(spec.ConfigPath))
        {
            foreach (var line in TomlLines(File.ReadAllText(spec.ConfigPath, Encoding.UTF8)))
            {
                string trimmed = line.Trim();
                if (trimmed.StartsWith("[") && trimmed.EndsWith("]"))
                {
                    inside = IsOurTomlHeader(trimmed);
                    if (inside) continue;
                }
                if (!inside) kept.Add(line);
            }
        }
        while (kept.Count > 0 && kept[kept.Count - 1].Trim().Length == 0) kept.RemoveAt(kept.Count - 1);
        var text = new StringBuilder();
        if (kept.Count > 0)
        {
            text.Append(string.Join(nl, kept.ToArray()));
            text.Append(nl).Append(nl);
        }
        text.Append("[mcp_servers." + McpServerId + "]").Append(nl);
        text.Append("command = " + TomlString(Forward(Python))).Append(nl);
        text.Append("args = [" + TomlString("-m") + ", " + TomlString("nx_mcp.server") + "]").Append(nl);
        text.Append("tool_timeout_sec = 300").Append(nl).Append(nl);
        text.Append("[mcp_servers." + McpServerId + ".env]").Append(nl);
        text.Append("PYTHONIOENCODING = " + TomlString("utf-8")).Append(nl);
        text.Append("PYTHONUTF8 = " + TomlString("1")).Append(nl);
        text.Append("NX_MCP_WORKSPACE = " + TomlString(Forward(WorkspaceDir))).Append(nl);
        text.Append("NX_MCP_STATE_DIR = " + TomlString(Forward(StateDir))).Append(nl);
        string directory = Path.GetDirectoryName(spec.ConfigPath);
        if (!string.IsNullOrEmpty(directory)) Directory.CreateDirectory(directory);
        if (File.Exists(spec.ConfigPath)) BackupOnce(spec.ConfigPath);
        WriteUtf8NoBom(spec.ConfigPath, text.ToString());
        log("已写入 " + spec.Name + " MCP 配置: " + spec.ConfigPath);
    }

    private static void RemoveTomlClient(McpClientSpec spec, Action<string> log)
    {
        if (!File.Exists(spec.ConfigPath)) return;
        string nl = ((char)10).ToString();
        var kept = new List<string>();
        bool inside = false;
        bool removed = false;
        foreach (var line in TomlLines(File.ReadAllText(spec.ConfigPath, Encoding.UTF8)))
        {
            string trimmed = line.Trim();
            if (trimmed.StartsWith("[") && trimmed.EndsWith("]"))
            {
                inside = IsOurTomlHeader(trimmed);
                if (inside) { removed = true; continue; }
            }
            if (!inside) kept.Add(line);
        }
        if (!removed) return;
        while (kept.Count > 0 && kept[kept.Count - 1].Trim().Length == 0) kept.RemoveAt(kept.Count - 1);
        WriteUtf8NoBom(spec.ConfigPath, kept.Count > 0 ? string.Join(nl, kept.ToArray()) + nl : "");
        log("已移除 " + spec.Name + " MCP 配置: " + spec.ConfigPath);
    }

    private static void InstallClients(List<string> selected, Action<string> log)
    {
        var selectedSet = new HashSet<string>(selected, StringComparer.OrdinalIgnoreCase);
        foreach (var spec in GetClientSpecs())
        {
            if (!selectedSet.Contains(spec.Id)) continue;
            try
            {
                if (spec.Kind == "dsh") { WireDsh(false, log); continue; }
                if (spec.Kind == "toml") WriteTomlClient(spec, log);
                else WriteJsonClient(spec, log);
            }
            catch (Exception error)
            {
                log("警告：" + spec.Name + " 配置写入失败: " + error.Message);
            }
        }
        if (selectedSet.Count == 0) log("未选择 AI 助手客户端；仅安装 NX 菜单与桥。");
    }

    private static void UninstallClients(Action<string> log)
    {
        foreach (var spec in GetClientSpecs())
        {
            try
            {
                if (spec.Kind == "dsh") { WireDsh(true, log); continue; }
                if (spec.Kind == "toml") RemoveTomlClient(spec, log);
                else RemoveJsonClient(spec, log);
            }
            catch (Exception error)
            {
                log("警告：" + spec.Name + " 配置清理失败: " + error.Message);
            }
        }
    }

    private static void WriteDshBundleFiles(Action<string> log)
    {
        var pkg = Json.Parse("{\"private\":true}");
        pkg.Set("name", BundleId);
        pkg.Set("version", "0.2.0-dev0");
        pkg.Set("type", "module");
        pkg.Set("description", "Siemens NX MCP server for DSH (26 CAD tools via local NX bridge)");
        var exports = pkg.GetObject("exports");
        exports.Set("./locale/*.json", "./locale/*.json");
        exports.Set("./icon", "./icon.png");
        var files = pkg.GetArray("files");
        files.Add("cordis.patch.yml");
        files.Add("locale/*.json");
        files.Add("icon.png");
        files.Add("README.md");
        pkg.GetObject("dsh").GetObject("bundle").Set("patch", "./cordis.patch.yml");
        WriteUtf8NoBom(Path.Combine(BundleDir, "package.json"), pkg.ToJson() + ((char)10).ToString());

        string localeDir = Path.Combine(BundleDir, "locale");
        Directory.CreateDirectory(localeDir);
        var en = Json.Parse("{}");
        var enMeta = en.GetObject("meta");
        enMeta.Set("title", "Siemens NX MCP");
        enMeta.Set("description", "Connect Siemens NX through the local NX MCP bridge: create, inspect and measure CAD models with 26 tools.");
        WriteUtf8NoBom(Path.Combine(localeDir, "en.json"), en.ToJson() + ((char)10).ToString());
        var zh = Json.Parse("{}");
        var zhMeta = zh.GetObject("meta");
        zhMeta.Set("title", "Siemens NX MCP");
        zhMeta.Set("description", "通过本地 NX MCP 桥连接 Siemens NX，使用 26 个工具创建、查询与测量 CAD 模型。");
        WriteUtf8NoBom(Path.Combine(localeDir, "zh.json"), zh.ToJson() + ((char)10).ToString());
        WriteUtf8NoBom(Path.Combine(BundleDir, "README.md"),
            "# Siemens NX MCP for DSH\n\nConnects DSH to a local Siemens NX MCP bridge (26 CAD tools).\n");
        WriteDshIcon(Path.Combine(BundleDir, "icon.png"));
    }

    private static void WriteDshIcon(string destination)
    {
        string source = Path.Combine(Root, "setup", "nxmcp-icon.png");
        if (File.Exists(source)) { File.Copy(source, destination, true); return; }
        using (var bmp = new Bitmap(64, 64))
        {
            using (var g = Graphics.FromImage(bmp))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                using (var fill = new SolidBrush(Color.FromArgb(79, 107, 230))) g.FillRectangle(fill, 0, 0, 64, 64);
                using (var font = new Font("Segoe UI", 18F, FontStyle.Bold))
                using (var brush = new SolidBrush(Color.White))
                using (var format = new StringFormat())
                {
                    format.Alignment = StringAlignment.Center;
                    format.LineAlignment = StringAlignment.Center;
                    g.DrawString("NX", font, brush, new RectangleF(0, 0, 64, 64), format);
                }
            }
            bmp.Save(destination, ImageFormat.Png);
        }
    }

    private static string FindOnPath(string name)
    {
        string path = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (var raw in path.Split(';'))
        {
            string dir = raw.Trim().Trim((char)34);
            if (dir.Length == 0) continue;
            try
            {
                string candidate = Path.Combine(dir, name);
                if (File.Exists(candidate)) return candidate;
            }
            catch { }
        }
        return null;
    }

    private static void SyncDshProfileInstall(Action<string> log)
    {
        string profileName = Env("DSH_PROFILE");
        if (string.IsNullOrEmpty(profileName)) profileName = "desktop";
        string dsh = FindOnPath("dsh.cmd");
        if (dsh == null) dsh = FindOnPath("dsh.exe");
        if (dsh == null) dsh = FindOnPath("dsh.bat");
        if (dsh == null)
        {
            log("未找到 dsh CLI；请重启 DSH 或运行: dsh plugin --profile " + profileName + " install");
            return;
        }
        var result = RunProcess("cmd.exe", "/c " + Q(dsh) + " plugin --profile " + Q(profileName) + " install", log);
        if (result.Code != 0)
            log("警告：dsh plugin install 退出码 " + result.Code + "；请手动执行 dsh plugin --profile " + profileName + " install");
        else
            log("已通过 dsh CLI 同步 profile 依赖");
    }

    private static void WireDsh(bool remove, Action<string> log)
    {
        Directory.CreateDirectory(BundleDir);
        var py = Python.Replace('\\', '/');
        var ws = WorkspaceDir.Replace('\\', '/');
        var st = StateDir.Replace('\\', '/');
        var patch =
            "- insert:\r\n" +
            "    - id: nx-mcp-portable\r\n" +
            "      name: '@deepseek-ai/dsh-mcp-client'\r\n" +
            "      config:\r\n" +
            "        serverName: nx-mcp-portable\r\n" +
            "        transport: stdio\r\n" +
            "        command: '" + py + "'\r\n" +
            "        args: ['-m', 'nx_mcp.server']\r\n" +
            "        env:\r\n" +
            "          PYTHONIOENCODING: 'utf-8'\r\n" +
            "          PYTHONUTF8: '1'\r\n" +
            "          NX_MCP_WORKSPACE: '" + ws + "'\r\n" +
            "          NX_MCP_STATE_DIR: '" + st + "'\r\n" +
            "        failOnStartupError: false\r\n";
        WriteUtf8NoBom(Path.Combine(BundleDir, "cordis.patch.yml"), patch);
        WriteDshBundleFiles(log);

        var profile = ProfileDir();
        var packageJson = Path.Combine(profile, "package.json");
        if (!File.Exists(packageJson))
        {
            log("未找到 DSH profile，跳过接线: " + profile);
            return;
        }
        try
        {
            var data = Json.Parse(File.ReadAllText(packageJson, Encoding.UTF8));
            var deps = data.GetObject("dependencies");
            var bundles = data.GetObject("dsh").GetObject("profile").GetArray("bundles");
            var module = Path.Combine(profile, "node_modules", "@local", "nx-mcp-portable");

            if (remove)
            {
                deps.RemoveKey(BundleId);
                bundles.RemoveValue(BundleId);
                WriteUtf8NoBom(packageJson, data.ToJson());
                if (Directory.Exists(module) || File.Exists(module))
                {
                    try
                    {
                        if ((File.GetAttributes(module) & FileAttributes.ReparsePoint) != 0)
                            Directory.Delete(module, false);
                        else if (Directory.Exists(module)) Directory.Delete(module, true);
                        else File.Delete(module);
                        log("已移除 DSH bundle 链接: " + module);
                    }
                    catch (Exception ex) { log("警告：无法移除 " + module + ": " + ex.Message); }
                }
                log("已撤销 DSH 接线: " + profile);
                SyncDshProfileInstall(log);
                return;
            }

            deps.Set(BundleId, "link:" + BundleDir.Replace('\\', '/'));
            bundles.Add(BundleId);
            WriteUtf8NoBom(packageJson, data.ToJson());

            Directory.CreateDirectory(Path.GetDirectoryName(module));
            if (!Directory.Exists(module) && !File.Exists(module))
            {
                if (CreateSymbolicLink(module, BundleDir, 2))
                {
                    log("已创建 DSH bundle 符号链接: " + module);
                }
                else
                {
                    var junction = RunProcess("cmd.exe", "/c mklink /J " + Q(module) + " " + Q(BundleDir), log);
                    if (junction.Code == 0)
                    {
                        log("已创建 DSH bundle 目录联接: " + module);
                    }
                    else
                    {
                        CopyTree(BundleDir, module);
                        log("符号链接不可用，已复制 bundle 到: " + module);
                    }
                }
            }
            log("已接入 DSH profile: " + profile);
            SyncDshProfileInstall(log);
        }
        catch (Exception ex)
        {
            log("DSH profile 更新失败: " + ex.Message);
        }
    }

    private static string ProfileDir()
    {
        var custom = Env("DSH_PROFILE_DIR");
        if (!string.IsNullOrEmpty(custom)) return custom;
        var name = Env("DSH_PROFILE");
        if (string.IsNullOrEmpty(name)) name = "desktop";
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".dsh", "profiles", name);
    }

    // -------------------------------------------------------------- 安装记录 ---

    private static void UpdateRecords(string root, bool remove, Action<string> log)
    {
        var records = ReadRecords();
        if (remove)
        {
            records.RemoveAll(r => Eq(Get(r, "NxRoot"), root));
            log("已移除安装记录: " + root);
        }
        else if (!records.Exists(r => Eq(Get(r, "NxRoot"), root)))
        {
            var rec = new Dictionary<string, string>();
            rec["NxRoot"] = root;
            rec["Package"] = Root;
            rec["InstalledAt"] = DateTime.Now.ToString("o");
            records.Add(rec);
            log("已写入安装记录: " + root);
        }
        WriteRecords(records);
    }

    private static List<Dictionary<string, string>> ReadRecords()
    {
        var result = new List<Dictionary<string, string>>();
        if (!File.Exists(Records)) return result;
        try { result = Json.ParseArrayRecords(File.ReadAllText(Records, Encoding.UTF8)); }
        catch { }
        return result;
    }

    private static void WriteRecords(List<Dictionary<string, string>> records)
    {
        Directory.CreateDirectory(StateDir);
        var sb = new StringBuilder("[\n");
        for (var i = 0; i < records.Count; i++)
        {
            sb.Append("  {\n");
            var n = 0;
            foreach (var kv in records[i])
            {
                sb.Append("    ").Append(Json.Quote(kv.Key)).Append(": ")
                  .Append(Json.Quote(kv.Value ?? ""));
                sb.Append(++n < records[i].Count ? "," : "");
                sb.Append('\n');
            }
            sb.Append("  }").Append(i + 1 < records.Count ? "," : "").Append('\n');
        }
        sb.Append("]\n");
        WriteUtf8NoBom(Records, sb.ToString());
    }

    // ------------------------------------------------------------------ 工具 ---

    private static bool Eq(string a, string b) { return string.Equals(a, b, StringComparison.OrdinalIgnoreCase); }
    private static bool Eq(string a, string b, bool ordinal) { return ordinal ? a == b : Eq(a, b); }
    private static string Env(string name) { return Environment.GetEnvironmentVariable(name) ?? ""; }
    private static string EnvTarget(string name, EnvironmentVariableTarget target)
    {
        return Environment.GetEnvironmentVariable(name, target) ?? "";
    }

    private static string Normalize(string path)
    {
        if (string.IsNullOrWhiteSpace(path)) return "";
        try { return Path.GetFullPath(path.Trim()).TrimEnd('\\', '/'); }
        catch { return ""; }
    }

    private static string Get(Dictionary<string, string> rec, string key)
    {
        string value;
        return rec != null && rec.TryGetValue(key, out value) ? value ?? "" : "";
    }

    private static string Q(string s)
    {
        return "\"" + (s ?? "").Replace("\"", "\\\"") + "\"";
    }

    private static void WriteUtf8NoBom(string path, string text)
    {
        var dir = Path.GetDirectoryName(path);
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        File.WriteAllText(path, text, Utf8NoBom);
    }

    private static void WriteGbk(string source, string target)
    {
        var text = File.ReadAllText(source, Utf8NoBom);
        File.WriteAllText(target, text, Encoding.GetEncoding(936));
    }

    private static string[] SafeGetFiles(string dir, string pattern)
    {
        try { return Directory.GetFiles(dir, pattern); }
        catch { return new string[0]; }
    }

    private static string Hash(string path)
    {
        using (var sha = SHA256.Create())
        using (var fs = File.OpenRead(path))
            return BitConverter.ToString(sha.ComputeHash(fs)).Replace("-", "");
    }

    private static void CopyIfChanged(string source, string target, Action<string> log)
    {
        if (!File.Exists(source)) throw new Exception("缺少文件: " + source);
        if (File.Exists(target) && Eq(Hash(source), Hash(target), false))
        {
            log("  已是最新: " + target);
            return;
        }
        try { File.Copy(source, target, true); }
        catch (Exception ex)
        {
            throw new Exception("无法替换 " + target + "。请完全关闭 NX 后重试。原始错误: " + ex.Message);
        }
        log("  已复制: " + target);
    }

    private static void TryDelete(string path)
    {
        try { if (File.Exists(path)) File.Delete(path); }
        catch { }
    }

    private static void CopyTree(string source, string target)
    {
        Directory.CreateDirectory(target);
        foreach (var file in Directory.GetFiles(source))
            File.Copy(file, Path.Combine(target, Path.GetFileName(file)), true);
        foreach (var dir in Directory.GetDirectories(source))
            CopyTree(dir, Path.Combine(target, Path.GetFileName(dir)));
    }

    private struct ProcResult
    {
        public int Code;
        public string Output;
    }

    private static ProcResult RunProcess(string file, string arguments, Action<string> log)
    {
        var psi = new ProcessStartInfo(file)
        {
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
            WorkingDirectory = Root,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        psi.Arguments = arguments;
        var output = new StringBuilder();
        var proc = Process.Start(psi);
        if (proc == null) throw new Exception("无法启动进程: " + file);
        proc.OutputDataReceived += (_, e) =>
        {
            if (e.Data == null) return;
            output.AppendLine(e.Data);
            if (log != null) log(e.Data);
        };
        proc.ErrorDataReceived += (_, e) =>
        {
            if (e.Data == null) return;
            output.AppendLine(e.Data);
            if (log != null) log(e.Data);
        };
        proc.BeginOutputReadLine();
        proc.BeginErrorReadLine();
        proc.WaitForExit();
        proc.WaitForExit(1000);
        return new ProcResult { Code = proc.ExitCode, Output = output.ToString().TrimEnd() };
    }

    private static void RunChecked(string file, string arguments, Action<string> log, string error)
    {
        var result = RunProcess(file, arguments, log);
        if (result.Code != 0)
            throw new Exception(error + "（退出码 " + result.Code + "）\n" + Tail(result.Output, 1200));
    }

    private static string Tail(string text, int max)
    {
        if (string.IsNullOrEmpty(text)) return "";
        return text.Length <= max ? text : text.Substring(text.Length - max);
    }

    // ---------------------------------------------------------------- 图标生成 ---

    private static bool GlyphRing(int x, int y)
    {
        var d = Math.Sqrt(Math.Pow(x - 15.5, 2) + Math.Pow(y - 15.5, 2));
        return (d <= 9.5 && d >= 6.0) || d <= 3.0;
    }

    private static bool GlyphSlash(int x, int y)
    {
        var d = Math.Sqrt(Math.Pow(x - 15.5, 2) + Math.Pow(y - 15.5, 2));
        return (d <= 9.5 && d >= 6.0) ||
               (Math.Abs((x - 15.5) + (y - 15.5)) <= 1.6 && d <= 11.0);
    }

    private static bool GlyphInfo(int x, int y)
    {
        var dot = Math.Sqrt(Math.Pow(x - 15.5, 2) + Math.Pow(y - 9.0, 2)) <= 2.2;
        var bar = Math.Abs(x - 15.5) <= 1.8 && y >= 13 && y <= 23;
        return dot || bar;
    }

    private static void WriteIcon(string path, Func<int, int, bool> glyph, int r, int g, int b)
    {
        using (var bitmap = new Bitmap(32, 32, PixelFormat.Format32bppArgb))
        {
            const double radius = 6.0;
            for (var y = 0; y < 32; y++)
            {
                for (var x = 0; x < 32; x++)
                {
                    var dx = Math.Max(0, Math.Abs(x - 15.5) - (15.5 - radius));
                    var dy = Math.Max(0, Math.Abs(y - 15.5) - (15.5 - radius));
                    var inside = Math.Sqrt(dx * dx + dy * dy) <= radius;
                    if (!inside)
                    {
                        bitmap.SetPixel(x, y, Color.Transparent);
                        continue;
                    }
                    bitmap.SetPixel(x, y, glyph(x, y)
                        ? Color.White
                        : Color.FromArgb(r, g, b));
                }
            }
            bitmap.Save(path, ImageFormat.Bmp);
        }
    }

    // ------------------------------------------------------------- 轻量 JSON ---

    private sealed class Json
    {
        private readonly Dictionary<string, object> map = new Dictionary<string, object>();
        private readonly List<object> array = new List<object>();
        private bool isArray;
        private bool scalar;
        private bool scalarQuoted;
        private string scalarValue = "";

        private Json() { }
        private Json(bool asArray) { isArray = asArray; }

        public static Json Parse(string text)
        {
            var i = 0;
            return ParseValue(text, ref i);
        }

        private static Json ParseValue(string s, ref int i)
        {
            Skip(s, ref i);
            if (i >= s.Length) return new Json();
            if (s[i] == '{') return ParseObject(s, ref i);
            if (s[i] == '[') return ParseArray(s, ref i);
            if (s[i] == '"') return Scalar(Unquote(s, ref i), true);
            var start = i;
            while (i < s.Length && s[i] != ',' && s[i] != '}' && s[i] != ']') i++;
            return Scalar(s.Substring(start, i - start).Trim(), false);
        }

        private static Json Scalar(string value, bool quoted)
        {
            var j = new Json { scalar = true, scalarValue = value ?? "", scalarQuoted = quoted };
            return j;
        }

        private static Json ParseObject(string s, ref int i)
        {
            var result = new Json();
            i++;
            while (i < s.Length)
            {
                Skip(s, ref i);
                if (i >= s.Length || s[i] == '}') { i++; break; }
                if (s[i] == ',') { i++; continue; }
                var key = Unquote(s, ref i);
                Skip(s, ref i);
                if (i < s.Length && s[i] == ':') i++;
                result.map[key] = ParseValue(s, ref i);
            }
            return result;
        }

        private static Json ParseArray(string s, ref int i)
        {
            var result = new Json(true);
            i++;
            while (i < s.Length)
            {
                Skip(s, ref i);
                if (i >= s.Length || s[i] == ']') { i++; break; }
                if (s[i] == ',') { i++; continue; }
                result.array.Add(ParseValue(s, ref i));
            }
            return result;
        }

        private static void Skip(string s, ref int i)
        {
            while (i < s.Length && char.IsWhiteSpace(s[i])) i++;
        }

        private static string Unquote(string s, ref int i)
        {
            Skip(s, ref i);
            if (i >= s.Length || s[i] != '"') return "";
            i++;
            var sb = new StringBuilder();
            while (i < s.Length && s[i] != '"')
            {
                if (s[i] == '\\' && i + 1 < s.Length)
                {
                    i++;
                    switch (s[i])
                    {
                        case 'n': sb.Append('\n'); break;
                        case 'r': sb.Append('\r'); break;
                        case 't': sb.Append('\t'); break;
                        case 'b': sb.Append('\b'); break;
                        case 'f': sb.Append('\f'); break;
                        case 'u':
                            if (i + 4 < s.Length)
                            {
                                sb.Append((char)Convert.ToInt32(s.Substring(i + 1, 4), 16));
                                i += 4;
                            }
                            break;
                        default: sb.Append(s[i]); break;
                    }
                }
                else sb.Append(s[i]);
                i++;
            }
            if (i < s.Length) i++;
            return sb.ToString();
        }

        public Json GetObject(string key)
        {
            object value;
            var j = map.TryGetValue(key, out value) ? value as Json : null;
            if (j != null && !j.isArray && !j.scalar) return j;
            j = new Json();
            map[key] = j;
            return j;
        }

        public Json GetArray(string key)
        {
            object value;
            var j = map.TryGetValue(key, out value) ? value as Json : null;
            if (j != null && j.isArray) return j;
            j = new Json(true);
            map[key] = j;
            return j;
        }

        public void Set(string key, string value) { map[key] = Scalar(value, true); }
        public void RemoveKey(string key) { map.Remove(key); }

        public void Add(string value)
        {
            if (!isArray) { isArray = true; scalar = false; map.Clear(); }
            array.Add(Scalar(value, true));
        }

        public void RemoveValue(string value)
        {
            for (var i = array.Count - 1; i >= 0; i--)
            {
                var j = array[i] as Json;
                if (j != null && j.scalar && j.scalarValue == value) array.RemoveAt(i);
            }
        }

        public bool IsScalar { get { return scalar; } }
        public string ScalarValue { get { return scalarValue; } }

        public string ToJson()
        {
            if (isArray)
            {
                var parts = new List<string>();
                foreach (var o in array)
                {
                    var j = o as Json;
                    parts.Add(j != null ? j.ToJson() : "null");
                }
                return "[" + string.Join(",", parts.ToArray()) + "]";
            }
            if (scalar) return scalarQuoted ? Quote(scalarValue) : (scalarValue.Length == 0 ? "null" : scalarValue);
            var entries = new List<string>();
            foreach (var kv in map)
            {
                var j = kv.Value as Json;
                entries.Add(Quote(kv.Key) + ":" + (j != null ? j.ToJson() : "null"));
            }
            return "{" + string.Join(",", entries.ToArray()) + "}";
        }

        public static List<Dictionary<string, string>> ParseArrayRecords(string text)
        {
            var result = new List<Dictionary<string, string>>();
            var i = 0;
            var root = ParseValue(text, ref i);
            foreach (var o in root.array)
            {
                var rec = o as Json;
                if (rec == null) continue;
                var dict = new Dictionary<string, string>();
                foreach (var kv in rec.map)
                {
                    var value = kv.Value as Json;
                    dict[kv.Key] = value != null && value.scalar ? value.scalarValue : "";
                }
                if (dict.ContainsKey("NxRoot")) result.Add(dict);
            }
            return result;
        }

        public static string Quote(string s)
        {
            if (s == null) s = "";
            var sb = new StringBuilder("\"");
            foreach (var c in s)
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default: sb.Append(c); break;
                }
            }
            return sb.Append('"').ToString();
        }
    }
}
