using CUE4Parse.Compression;
using CUE4Parse.Encryption.Aes;
using CUE4Parse.FileProvider;
using CUE4Parse.MappingsProvider.Usmap;
using CUE4Parse.UE4.Assets.Exports;
using CUE4Parse.UE4.Objects.Core.Misc;
using CUE4Parse.UE4.Versions;

namespace HassePorting;

public sealed class Game
{
    public DefaultFileProvider? Provider;
    public string Key = "";
    public Online? Net;

    public DefaultFileProvider Files => Provider ?? throw new PortingException("closed", "No game is open.");

    public void Open(string key, string paks, string tools, IReadOnlyDictionary<string, string> keys, string? mappings, string language, string? online = null)
    {
        Provider?.Dispose();
        Provider = null;
        Directory.CreateDirectory(tools);
        ZlibHelper.Initialize(Path.Combine(tools, ZlibHelper.DllName));
        OodleHelper.Initialize(Path.Combine(tools, OodleHelper.OodleFileName));
        PropertyUtil.SearchPropertyInTemplate = true;
        var version = key switch { "valorant" => EGame.GAME_Valorant, "fortnite" => EGame.GAME_UE6_LATEST, _ => throw new PortingException("game_unknown", "Unknown game: " + key) };
        var p = new DefaultFileProvider(new DirectoryInfo(paks), SearchOption.TopDirectoryOnly, new VersionContainer(version), StringComparer.OrdinalIgnoreCase);
        if (!string.IsNullOrEmpty(mappings)) p.MappingsContainer = new FileUsmapTypeMappingsProvider(mappings);
        Net = null;
        if (key == "fortnite" && !string.IsNullOrEmpty(online))
        {
            Net = new Online(online, 3L << 30);
            Net.Clean();
        }
        p.Initialize();
        Net?.Open(p, paks);
        p.SubmitKeys(keys.Select(k => new KeyValuePair<FGuid, FAesKey>(k.Key.Length == 0 ? new FGuid() : new FGuid(k.Key), new FAesKey(k.Value))).ToList());
        p.PostMount();
        if (p.Files.Count < 1000)
        {
            p.Dispose();
            throw new PortingException("locked", "The files of this game could not be opened. The game may have been updated.");
        }
        p.LoadVirtualPaths();
        try { p.ChangeCulture(language); } catch { /* the game may not have this language: the names stay in English */ }
        Provider = p;
        Key = key;
    }
}
