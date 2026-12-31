// Windows .NET Framework console worker. Only the bundled offline duel may run.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

public class PvPWorker
{
    public class Settings
    {
        public string host, computer, key;
        public int port;
        public long expires;
        public string[] hashes;
    }

    public class Job
    {
        public string id;
        public int seed, rounds;
    }

    public class Response
    {
        public string nonce, ack;
        public Job job;
    }

    public class Receipt
    {
        public string id = "", output = "";
    }

    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static readonly string[] Files = { "pvp_duel.exe", "pvp-sub.json", "gurubashi.json" };
    static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
    static string PathOf(string name) { return Path.Combine(Root, name); }
    static string Hex(byte[] bytes) { return BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant(); }

    static void Verify(Settings cfg)
    {
        using (var hash = SHA256.Create())
            for (int i = 0; i < Files.Length; ++i)
                using (var input = File.OpenRead(PathOf(Files[i])))
                    if (Hex(hash.ComputeHash(input)) != cfg.hashes[i])
                        throw new InvalidDataException("File changed: " + Files[i]);
    }

    static string Sign(Settings cfg, string text)
    {
        var key = Enumerable.Range(0, 32).Select(i => Convert.ToByte(cfg.key.Substring(i * 2, 2), 16)).ToArray();
        using (var mac = new HMACSHA256(key))
            return Hex(mac.ComputeHash(Encoding.UTF8.GetBytes(text)));
    }

    static Response Poll(Settings cfg, Receipt last)
    {
        string nonce = Guid.NewGuid().ToString("N");
        var message = new { nonce, computer = Environment.MachineName, cfg.hashes, last.id, last.output };
        string body = Json.Serialize(message);
        var request = (HttpWebRequest)WebRequest.Create("http://" + IPAddress.Parse(cfg.host) + ":" + cfg.port + "/batch");
        request.Method = "POST";
        request.Proxy = null;
        request.AllowAutoRedirect = false;
        request.Timeout = request.ReadWriteTimeout = 6000;
        request.Headers["X-Mac"] = Sign(cfg, "worker:" + body);
        byte[] data = Encoding.UTF8.GetBytes(body);
        request.ContentLength = data.Length;
        using (var stream = request.GetRequestStream()) stream.Write(data, 0, data.Length);
        using (var response = request.GetResponse())
        {
            if (response.ContentLength < 1 || response.ContentLength > 1024)
                throw new InvalidDataException("Unexpected response size");
            using (var reader = new StreamReader(response.GetResponseStream()))
            {
                string text = reader.ReadToEnd();
                if (Sign(cfg, "host:" + text) != response.Headers["X-Mac"])
                    throw new InvalidDataException("Invalid host signature");
                var reply = Json.Deserialize<Response>(text);
                if (reply.nonce != nonce || reply.ack != last.id)
                    throw new InvalidDataException("Unmatched response");
                return reply;
            }
        }
    }

    static string Run(Settings cfg, Job job)
    {
        if (job.rounds < 1 || job.rounds > 1000 || job.seed < 0 || job.seed > 2000000000)
            throw new InvalidDataException("Batch out of range");
        Verify(cfg);
        var start = new ProcessStartInfo(PathOf(Files[0]),
            "pvp-sub.json gurubashi.json " + job.rounds + " " + job.seed);
        start.WorkingDirectory = Root;
        start.UseShellExecute = false;
        start.RedirectStandardOutput = true;
        using (var child = Process.Start(start))
        {
            var output = child.StandardOutput.ReadToEndAsync();
            if (!child.WaitForExit(60000))
            {
                child.Kill();
                return "Batch timeout";
            }
            if (child.ExitCode != 0) return "Batch exit " + child.ExitCode;
            return output.Result;
        }
    }

    static void Work()
    {
        var cfg = Json.Deserialize<Settings>(File.ReadAllText(PathOf("config.json")));
        if (!Environment.MachineName.Equals(cfg.computer, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Please launch on " + cfg.computer);
        Verify(cfg);
        Console.WriteLine("PvP offline subset verification. Close this window to stop.");
        Console.WriteLine("Coordinator: " + cfg.host + "   Worker: " + Environment.MachineName);
        string path = PathOf("pending.json");
        Receipt last = File.Exists(path) ? Json.Deserialize<Receipt>(File.ReadAllText(path)) : new Receipt();
        bool connected = false;
        while ((DateTime.UtcNow.Ticks - 621355968000000000L) / 10000000L < cfg.expires)
        {
            Response reply;
            try { reply = Poll(cfg, last); }
            catch (WebException e)
            {
                Console.WriteLine("Retry in 10s: " + e.Message);
                connected = false;
                Thread.Sleep(10000);
                continue;
            }
            if (!connected) Console.WriteLine("Connected. Waiting for batches.");
            connected = true;
            if (last.id != "")
            {
                File.Copy(path, PathOf("last.json"), true);
                File.Delete(path);
                Console.WriteLine("Receipt confirmed: " + last.id);
                last = new Receipt();
            }
            if (reply.job == null) { Thread.Sleep(5000); continue; }
            Console.WriteLine("Verifying " + reply.job.rounds + " duels, seed " + reply.job.seed);
            last = new Receipt { id = reply.job.id, output = Run(cfg, reply.job) };
            File.WriteAllText(path + ".tmp", Json.Serialize(last));
            File.Move(path + ".tmp", path);
        }
        Console.WriteLine("Session expired.");
    }

    public static int Main()
    {
        try
        {
            using (var mutex = new Mutex(false, @"Local\GurubashiPvPWorker"))
            {
                if (!mutex.WaitOne(0)) throw new InvalidOperationException("Worker already running.");
                Work();
            }
            return 0;
        }
        catch (Exception e)
        {
            Console.WriteLine(e.Message);
            Console.WriteLine("Press Enter to exit.");
            Console.ReadLine();
            return 1;
        }
    }
}
