// Plaso Studio single-file launcher.
//
// The complete application (GUI, plaso engine, Python runtime, Qt and every
// library) is embedded in this executable as a zip resource. On first start it
// is unpacked once to %LOCALAPPDATA%\PlasoStudio\runtime\<build id>; every later
// start launches the unpacked copy directly. Nothing is installed system-wide,
// no administrator rights are needed and no Python is required on the machine.
//
// Compiled with the C# compiler that ships with the .NET Framework 4.x on every
// Windows 10/11 machine (see build.ps1).

using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("Plaso Studio")]
[assembly: AssemblyProduct("Plaso Studio")]
[assembly: AssemblyDescription("Plaso Studio - plaso timeline workbench")]

namespace PlasoStudioLauncher
{
    static class Program
    {
        const string PayloadName = "payload.zip";
        const string BuildIdName = "build_id.txt";
        const string AppExe = "PlasoStudio.exe";
        const string Marker = ".complete";

        [STAThread]
        static int Main(string[] args)
        {
            string buildId = ReadText(BuildIdName).Trim();
            if (buildId.Length == 0) buildId = "dev";
            string root = Environment.GetEnvironmentVariable("PLASO_STUDIO_RUNTIME");
            if (string.IsNullOrEmpty(root))
                root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                    "PlasoStudio", "runtime");
            string target = Path.Combine(root, buildId);
            string exe = Path.Combine(target, AppExe);
            bool forceRepair = args.Contains("--repair");
            args = args.Where(a => a != "--repair").ToArray();

            if (args.Contains("--unpack-only"))
            {
                // Unpack (or verify) the application without a window and without starting it.
                // Used by the build and CI to test the single-file exe; exit code 0 = ready.
                try
                {
                    if (forceRepair || !File.Exists(Path.Combine(target, Marker)) || !File.Exists(exe))
                        Extract(target, (n, total, name) => { });
                    if (!File.Exists(Path.Combine(target, Marker)) || !File.Exists(exe))
                        throw new InvalidOperationException("the unpacked application is incomplete");
                    File.WriteAllText(Path.Combine(root, "last-unpack.txt"), target, Encoding.UTF8);
                    return 0;
                }
                catch (Exception ex)
                {
                    try { File.WriteAllText(Path.Combine(root, "last-unpack.txt"), "ERROR " + ex.Message, Encoding.UTF8); }
                    catch (Exception) { }
                    return 1;
                }
            }

            if (forceRepair || !File.Exists(Path.Combine(target, Marker)) || !File.Exists(exe))
            {
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                var form = new ExtractForm(target);
                Application.Run(form);
                if (form.Error != null)
                {
                    MessageBox.Show("Plaso Studio could not be prepared:\n\n" + form.Error +
                                    "\n\nFolder: " + target, "Plaso Studio", MessageBoxButtons.OK,
                                    MessageBoxIcon.Error);
                    return 1;
                }
            }
            try
            {
                var psi = new ProcessStartInfo(exe, JoinArgs(args))
                {
                    UseShellExecute = false,
                    WorkingDirectory = target,
                };
                Process.Start(psi);
                return 0;
            }
            catch (Exception ex)
            {
                MessageBox.Show("Could not start Plaso Studio:\n\n" + ex.Message + "\n\nTry starting with --repair.",
                                "Plaso Studio", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }

        static string ReadText(string name)
        {
            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
            {
                if (s == null) return "";
                using (var r = new StreamReader(s, Encoding.UTF8)) return r.ReadToEnd();
            }
        }

        static string JoinArgs(string[] args)
        {
            var sb = new StringBuilder();
            foreach (var a in args)
            {
                if (sb.Length > 0) sb.Append(' ');
                if (a.Length > 0 && a.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) { sb.Append(a); continue; }
                sb.Append('"');
                int slashes = 0;
                foreach (char c in a)
                {
                    if (c == '\\') { slashes++; continue; }
                    if (c == '"') { sb.Append('\\', slashes * 2 + 1); sb.Append('"'); slashes = 0; continue; }
                    sb.Append('\\', slashes); slashes = 0; sb.Append(c);
                }
                sb.Append('\\', slashes * 2);
                sb.Append('"');
            }
            return sb.ToString();
        }

        // Unpacks into "<target>.tmp-<pid>" and renames it into place, so an
        // interrupted first start never leaves a half-written application behind.
        internal static void Extract(string target, Action<int, int, string> progress)
        {
            string parent = Path.GetDirectoryName(target);
            Directory.CreateDirectory(parent);
            string tmp = target + ".tmp-" + Process.GetCurrentProcess().Id;
            if (Directory.Exists(tmp)) Directory.Delete(tmp, true);
            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadName))
            {
                if (s == null) throw new InvalidOperationException("This launcher contains no application payload.");
                using (var zip = new ZipArchive(s, ZipArchiveMode.Read))
                {
                    int total = zip.Entries.Count, n = 0;
                    string full = Path.GetFullPath(tmp) + Path.DirectorySeparatorChar;
                    foreach (var e in zip.Entries)
                    {
                        string dest = Path.GetFullPath(Path.Combine(tmp, e.FullName));
                        if (!dest.StartsWith(full, StringComparison.OrdinalIgnoreCase))
                            throw new InvalidDataException("Bad path in payload: " + e.FullName);
                        if (e.FullName.EndsWith("/"))
                            Directory.CreateDirectory(dest);
                        else
                        {
                            Directory.CreateDirectory(Path.GetDirectoryName(dest));
                            using (var src = e.Open())
                            using (var dst = File.Create(dest)) src.CopyTo(dst, 1 << 20);
                        }
                        n++;
                        if (n % 25 == 0 || n == total) progress(n, total, e.Name);
                    }
                }
            }
            File.WriteAllText(Path.Combine(tmp, Marker), DateTime.UtcNow.ToString("o"));
            if (Directory.Exists(target))
            {
                // Repair or upgrade of a broken copy: move it aside first.
                string old = target + ".old-" + DateTime.UtcNow.Ticks;
                Directory.Move(target, old);
                try { Directory.Delete(old, true); } catch { /* files in use - left for later */ }
            }
            Directory.Move(tmp, target);
        }
    }

    class ExtractForm : Form
    {
        readonly string target;
        readonly ProgressBar bar;
        readonly Label status;
        public string Error;

        public ExtractForm(string target)
        {
            this.target = target;
            Text = "Plaso Studio";
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(460, 150);
            BackColor = Color.FromArgb(14, 19, 29);
            ForeColor = Color.FromArgb(231, 236, 246);
            Font = new Font("Segoe UI", 9.5f);
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
            var title = new Label
            {
                Text = "Preparing Plaso Studio",
                Font = new Font("Segoe UI Semibold", 13f),
                AutoSize = true,
                Location = new Point(22, 18),
            };
            var sub = new Label
            {
                Text = "First start only - unpacking plaso and its libraries. This takes about a minute.",
                ForeColor = Color.FromArgb(141, 153, 176),
                AutoSize = false,
                Size = new Size(416, 22),
                Location = new Point(22, 52),
            };
            bar = new ProgressBar { Location = new Point(22, 82), Size = new Size(416, 14), Style = ProgressBarStyle.Continuous };
            status = new Label
            {
                ForeColor = Color.FromArgb(93, 106, 131),
                AutoSize = false,
                AutoEllipsis = true,
                Size = new Size(416, 20),
                Location = new Point(22, 106),
            };
            Controls.AddRange(new Control[] { title, sub, bar, status });
            Shown += (s, e) => new Thread(Work) { IsBackground = true }.Start();
        }

        void Work()
        {
            try
            {
                Program.Extract(target, (n, total, name) => BeginInvoke((Action)(() =>
                {
                    bar.Maximum = total;
                    bar.Value = Math.Min(n, total);
                    status.Text = string.Format("{0:N0} of {1:N0} files   {2}", n, total, name);
                })));
            }
            catch (Exception ex)
            {
                Error = ex.Message;
            }
            BeginInvoke((Action)Close);
        }
    }
}
