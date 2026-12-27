using System.Net;
using System.Text.RegularExpressions;
using CUE4Parse.FileProvider;
using CUE4Parse.UE4.IO;
using CUE4Parse.UE4.VirtualFileSystem;

namespace HassePorting;

/// <summary>
/// Fortnite keeps most of its skins on a public address of its own and brings each one when it is used. The list of these files is installed with
/// the game. This asks for the same files, without any account or key, and keeps them in a folder.
/// </summary>
public sealed class Online(string folder, long limit) : DelegatingHandler(new SocketsHttpHandler { UseCookies = false, AutomaticDecompression = DecompressionMethods.None, MaxConnectionsPerServer = 24 })
{
    public static readonly Uri Host = new("https://download.epicgames.com/");
    public int Lists, Asked, Failed;
    public long Bytes;

    // the maps and the pieces of the creative mode are most of the lists, and nothing in the catalog uses them
    static readonly Regex Leave = new(@"iadcreative|iadshared", RegexOptions.IgnoreCase | RegexOptions.Compiled);

    public void Open(DefaultFileProvider p, string paks)
    {
        p.OnDemandOptions = new IoStoreOnDemandOptions { ChunkHostUri = Host, DownloaderClient = new HttpClient(this) { Timeout = TimeSpan.FromMinutes(5) } };
        Parallel.ForEach(Directory.EnumerateFiles(paks, "*.uondemandtoc").Where(x => !Leave.IsMatch(Path.GetFileName(x))), file =>
        {
            try { p.RegisterVfs(new IoChunkToc(file, p.Versions)); } catch { /* without this list the items in it stay out */ }
        });
        var order = typeof(AbstractVfsReader).GetProperty(nameof(AbstractVfsReader.ReadOrder))!;
        foreach (var x in p.UnloadedVfs.OfType<IoStoreOnDemandReader>()) order.SetValue(x, -1L);      // what is on this computer comes first
    }

    /// <summary>This file is known, and comes from the internet when someone asks for it.</summary>
    public static bool Away(DefaultFileProvider p, string path) => path.Length > 0 && p.Files.TryGetValue(p.FixPath(path.Split('.')[0]) is var x && x.EndsWith(".uasset", StringComparison.OrdinalIgnoreCase) ? x : x + ".uasset", out var f) && f is VfsEntry { Vfs: IoStoreOnDemandReader };

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop)
    {
        var name = Path.GetFileName(request.RequestUri!.AbsolutePath);
        var list = name.EndsWith(".utoc");
        var file = Path.Combine(folder, list ? "lists" : name[..2], name);
        if (File.Exists(file))
        {
            if (list) Interlocked.Increment(ref Lists);
            try { File.SetLastWriteTimeUtc(file, DateTime.UtcNow); return Answer(await File.ReadAllBytesAsync(file, stop)); } catch (IOException) { /* being cleaned: ask again */ }
        }
        for (var turn = 0; ; turn++)
        {
            try
            {
                using var again = new HttpRequestMessage(HttpMethod.Get, request.RequestUri);
                using var r = await base.SendAsync(again, stop);
                if (r.StatusCode is HttpStatusCode.NotFound or HttpStatusCode.Forbidden or HttpStatusCode.Unauthorized) { Interlocked.Increment(ref Failed); return new HttpResponseMessage(r.StatusCode); }
                r.EnsureSuccessStatusCode();
                var data = await r.Content.ReadAsByteArrayAsync(stop);
                if (r.Content.Headers.ContentLength is { } size && size != data.Length) throw new HttpRequestException("cut");
                Interlocked.Increment(ref Asked);
                Interlocked.Add(ref Bytes, data.Length);
                Directory.CreateDirectory(Path.GetDirectoryName(file)!);
                var temp = file + "." + Guid.NewGuid().ToString("N")[..8] + ".tmp";      // whole or nothing: a cut file would break the skin forever
                await File.WriteAllBytesAsync(temp, data, stop);
                try { File.Move(temp, file, true); } catch (IOException) { File.Delete(temp); }
                if (list) Interlocked.Increment(ref Lists);
                return Answer(data);
            }
            catch (Exception e) when (turn < 2 && e is HttpRequestException or IOException) { await Task.Delay(400 * (turn + 1), stop); }
        }
    }

    static HttpResponseMessage Answer(byte[] data) => new(HttpStatusCode.OK) { Content = new ByteArrayContent(data) };

    /// <summary>Keeps the folder small: the oldest files leave first.</summary>
    public void Clean()
    {
        try
        {
            var all = new DirectoryInfo(folder).EnumerateFiles("*", SearchOption.AllDirectories).OrderByDescending(x => x.LastWriteTimeUtc).ToList();
            long sum = 0;
            foreach (var x in all)
            {
                sum += x.Length;
                if (sum > limit || x.Name.EndsWith(".tmp") && x.LastWriteTimeUtc < DateTime.UtcNow.AddHours(-1)) try { x.Delete(); } catch { /* in use */ }
            }
        }
        catch (DirectoryNotFoundException) { }
    }
}
