// Foreground Windows build queue for the standalone CMaNGOS PvP target.
// No network listener, persistent service, user-supplied commands or compiler flags.
using System;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using Microsoft.Win32;

internal static class PvPBuild
{
    const string PublicKey = "@PUBLIC_KEY@";
    static readonly string Root = Environment.CurrentDirectory;
    static readonly string[] Inputs = {
        "pvp_duel.cpp", "Util/GameplayClock.h", "json/json.hpp", "fixture.json", "script.json",
        "Spells/CombatCooldowns.h", "Spells/CombatMath.h", "Spells/CombatProjectile.h",
        "Spells/CombatRage.h", "Spells/SpellEffectDefines.h", "Spells/SpellAuraDefines.h",
        "Spells/SpellTargetDefines.h", "Movement/LinearSegment.h", "playerbot/PvPDuelPosition.h",
        "Spells/CombatFrozen.h", "Combat/CombatTimers.h", "Combat/CombatReach.h"
    };
    static string Digest(string file)
    {
        using (var sha = SHA256.Create())
        using (var stream = File.OpenRead(file))
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }
    static string Run(string dir, string exe, string args, string log)
    {
        File.AppendAllText(log, DateTime.UtcNow.ToString("o") + " Start " + Path.GetFileName(exe) + Environment.NewLine);
        var start = new ProcessStartInfo(exe, args);
        start.WorkingDirectory = dir;
        start.UseShellExecute = false;
        start.RedirectStandardOutput = true;
        start.RedirectStandardError = true;
        using (var child = Process.Start(start))
        {
            var stdout = child.StandardOutput.ReadToEndAsync();
            var stderr = child.StandardError.ReadToEndAsync();
            if (!child.WaitForExit(600000))
            {
                child.Kill();
                throw new TimeoutException(Path.GetFileName(exe));
            }
            File.AppendAllText(log, stdout.Result + stderr.Result);
            if (child.ExitCode != 0)
                throw new Exception(Path.GetFileName(exe) + " returned " + child.ExitCode);
            return stdout.Result;
        }
    }
    static void CompileWindows(string dir, string log)
    {
        string vswhere = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
                                      @"Microsoft Visual Studio\Installer\vswhere.exe");
        string vs = Run(dir, vswhere, "-latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath", log).Trim();
        string setup = Path.Combine(vs, @"Common7\Tools\VsDevCmd.bat");
        if (!Path.IsPathRooted(vs) || !File.Exists(setup))
            throw new FileNotFoundException("Visual Studio x64 C++ developer tools missing");
        // A setup failure must end only this job, never the receiver. Keep
        // paths out of the command string and use a fixed Release target.
        Environment.SetEnvironmentVariable("PVP_VS_SETUP", setup);
        Environment.SetEnvironmentVariable("PVP_JOB_ROOT", dir);
        const string build = "/d /s /c \"call \"%PVP_VS_SETUP%\" -arch=x64 -host_arch=x64 && cd /d \"%PVP_JOB_ROOT%\" && cl.exe /nologo /std:c++17 /MT /O2 /EHsc /DNDEBUG /utf-8 /I. pvp_duel.cpp /Fepvp_duel.exe\"";
        Run(dir, Path.Combine(Environment.SystemDirectory, "cmd.exe"), build, log);
        if (!File.Exists(Path.Combine(dir, "pvp_duel.exe")))
            throw new IOException("Visual Studio exited without producing pvp_duel.exe");
    }
    static bool UbuntuInstalled()
    {
        using (var key = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Lxss"))
        {
            if (key != null)
                foreach (string name in key.GetSubKeyNames())
                    using (var entry = key.OpenSubKey(name))
                        if (entry != null && (string)entry.GetValue("DistributionName") == "Ubuntu-20.04")
                            return true;
        }
        return false;
    }
    static void Build(string job, string id)
    {
        byte[] manifest = File.ReadAllBytes(Path.Combine(job, "inputs.txt"));
        byte[] signature = File.ReadAllBytes(Path.Combine(job, "inputs.sig"));
        using (var rsa = new RSACryptoServiceProvider(new CspParameters(24)))
        {
            rsa.PersistKeyInCsp = false;
            rsa.FromXmlString(PublicKey);
            if (!rsa.VerifyData(manifest, "SHA256", signature))
                throw new InvalidDataException("Invalid build signature");
        }
        string[] lines = Encoding.ASCII.GetString(manifest).TrimEnd().Split('\n');
        if (lines.Length != Inputs.Length + 1 || lines[0] != id)
            throw new InvalidDataException("Invalid input list");
        string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                  "NmangosPvP", id);
        if (Directory.Exists(dir)) throw new IOException("Build ID already used");
        Directory.CreateDirectory(dir);
        for (int i = 0; i < Inputs.Length; ++i)
        {
            string file = Path.Combine(dir, Inputs[i]);
            Directory.CreateDirectory(Path.GetDirectoryName(file));
            File.Copy(Path.Combine(job, Inputs[i]), file);
            if (lines[i + 1] != Digest(file) + " " + Inputs[i])
                throw new InvalidDataException("Input mismatch: " + Inputs[i]);
        }
        string log = Path.Combine(job, "build.log");
        string exe = Path.Combine(dir, "pvp_duel.exe");
        const string replay = "fixture.json script.json --replay 42 ";
        CompileWindows(dir, log);
        Run(dir, exe, replay + "windows.json", log);
        File.Copy(exe, Path.Combine(job, "pvp_duel.exe"));
        File.Copy(Path.Combine(dir, "windows.json"), Path.Combine(job, "windows.json"));
        File.AppendAllText(log, "Windows x64 Release " + Digest(exe) + Environment.NewLine);
        if (!UbuntuInstalled())
        {
            File.AppendAllText(log, "Ubuntu-20.04 unavailable. Linux verification pending." + Environment.NewLine);
            return;
        }
        string wsl = Path.Combine(Environment.SystemDirectory, "wsl.exe");
        const string ubuntu = "-d Ubuntu-20.04 --exec ";
        Run(dir, wsl, ubuntu + "g++ -std=c++17 -O2 -DNDEBUG -I. pvp_duel.cpp -o pvp_duel", log);
        Run(dir, wsl, ubuntu + "./pvp_duel " + replay + "linux.json", log);
        File.Copy(Path.Combine(dir, "linux.json"), Path.Combine(job, "linux.json"));
        File.AppendAllText(log, "Ubuntu-20.04 " + Digest(Path.Combine(dir, "pvp_duel")) + Environment.NewLine);
    }
    static int Main(string[] args)
    {
        if (!Environment.MachineName.Equals("Z7-RA5", StringComparison.OrdinalIgnoreCase)) return 1;
        // An SSH session can own exactly one job and collect its exit status.
        string selected = args.Length == 0 ? null : args[0];
        if (args.Length > 1 || (selected != null && !Regex.IsMatch(selected, "^run-[0-9a-f]{16}$")))
            return 3;
        bool first;
        using (var singleton = new Mutex(true, @"Local\NmangosPvPBuild", out first))
        {
            if (!first) return 2;
            if (selected == null) Console.WriteLine("PvP build and replay queue. Close this window to stop.");
            while (!File.Exists("stop"))
            {
                try
                {
                    if (selected == null) File.WriteAllText("online.txt", DateTime.UtcNow.ToString("o"));
                    foreach (string job in Directory.GetDirectories(Root, "run-*"))
                    {
                        string id = Path.GetFileName(job);
                        if (selected != null && selected != id) continue;
                        string ready = Path.Combine(job, "ready");
                        if (!Regex.IsMatch(id, "^run-[0-9a-f]{16}$") || !File.Exists(ready)) continue;
                        File.Move(ready, Path.Combine(job, "started"));
                        Console.WriteLine("Building " + id);
                        try
                        {
                            Build(job, id);
                            File.WriteAllText(Path.Combine(job, "finished"), DateTime.UtcNow.ToString("o"));
                            Console.WriteLine("Replay saved.");
                            if (selected != null) return 0;
                        }
                        catch (Exception ex)
                        {
                            Console.WriteLine(ex.Message);
                            File.WriteAllText(Path.Combine(job, "failed.txt"), ex.ToString());
                            if (selected != null) return 4;
                        }
                    }
                }
                catch (IOException ex) { Console.WriteLine(ex.Message); }
                if (selected != null) return 5;
                Thread.Sleep(5000);
            }
        }
        return selected == null ? 0 : 5;
    }
}
