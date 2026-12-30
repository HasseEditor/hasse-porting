using System.Collections.Concurrent;
using System.Text.RegularExpressions;
using CUE4Parse.FileProvider;
using CUE4Parse.UE4.Assets.Exports;
using CUE4Parse.UE4.Assets.Objects;
using CUE4Parse.UE4.Objects.Core.i18N;
using CUE4Parse.UE4.Objects.UObject;

namespace HassePorting;

/// <summary>One thing the person can bring: its name on the screen, its shelf and the picture the game itself shows for it.</summary>
public sealed record Item(string Id, string Name, string Shelf, string Icon, string English = "", string Of = "");

public static class Read
{
    /// <summary>The object that holds the values of an asset: the class defaults of a blueprint, or the export with the name of the asset.</summary>
    public static UObject? Main(DefaultFileProvider p, string path)
    {
        path = path.EndsWith(".uasset", StringComparison.OrdinalIgnoreCase) ? path : p.FixPath(path.Split('.')[0]);
        if (!p.TryLoadPackage(path, out var package)) return null;
        var all = package.GetExports().ToList();
        var name = path[(path.LastIndexOf('/') + 1)..].Split('.')[0];      // the first export may be only a piece of the asset, as in the bodies of Fortnite
        return all.FirstOrDefault(x => x.Name.StartsWith("Default__")) ?? all.FirstOrDefault(x => x.Name.Equals(name, StringComparison.OrdinalIgnoreCase)) ?? all.FirstOrDefault();
    }

    public static bool Exists(DefaultFileProvider p, string path) => path.Length > 0 && p.Files.ContainsKey(p.FixPath(path.Split('.')[0]) is var x && x.EndsWith(".uasset", StringComparison.OrdinalIgnoreCase) ? x : x + ".uasset");

    public static string Text(UObject? o, string name) => o != null && o.TryGetValue(out FText t, name) ? Regex.Replace(t.Text ?? "", @"\s+", " ").Trim() : "";

    /// <summary>The name as the game was written, so that searching for it in English also works.</summary>
    public static string English(UObject? o, string name) => o != null && o.TryGetValue(out FText t, name) && (t.TextHistory as FTextHistory.Base)?.SourceString is var b && (b ?? (t.TextHistory as FTextHistory.StringTableEntry)?.SourceString) is { } text ? Regex.Replace(text, @"\s+", " ").Trim() : "";

    /// <summary>The path of a reference, whether the game wrote it as a hard or a soft one.</summary>
    public static string Path(IPropertyHolder? o, params string[] names)
    {
        foreach (var n in names)
        {
            if (o == null) break;
            if (o.TryGetValue(out FSoftObjectPath s, n) && !s.AssetPathName.IsNone && s.AssetPathName.Text.Length > 0) return s.AssetPathName.Text;
            if (o.TryGetValue(out FPackageIndex i, n) && !i.IsNull && i.ResolvedObject is { } r) return r.GetPathName();
        }
        return "";
    }

    public static List<string> Paths(IPropertyHolder? o, string name)
    {
        if (o == null) return [];
        // a list of hard references also answers as a list of soft ones, all of them empty
        var soft = o.TryGetValue(out FSoftObjectPath[] s, name) ? s.Select(x => x.AssetPathName.IsNone ? "" : x.AssetPathName.Text ?? "").ToList() : [];
        if (soft.Any(x => x.Length > 0)) return soft;
        if (o.TryGetValue(out FPackageIndex[] i, name) && i.Any(x => x is { IsNull: false })) return i.Select(x => x is { IsNull: false } ? x.ResolvedObject?.GetPathName() ?? "" : "").ToList();
        return soft;
    }
}

public static class Catalog
{
    public static List<Item> Build(Game g)
    {
        var rows = g.Key == "valorant" ? Valorant(g.Files) : Fortnite(g.Files);
        // two things with the same name on the same shelf are told apart by a number
        var seen = new Dictionary<string, int>();
        var result = new List<Item>();
        foreach (var r in rows.OrderBy(x => x.Id, StringComparer.Ordinal))
        {
            var key = r.Shelf + "|" + r.Name.ToLowerInvariant();
            seen[key] = seen.GetValueOrDefault(key) + 1;
            result.Add(seen[key] == 1 ? r : r with { Name = r.Name + " " + seen[key] });
        }
        return result;
    }

    static List<string> Match(DefaultFileProvider p, string pattern)
    {
        var r = new Regex(pattern, RegexOptions.IgnoreCase | RegexOptions.Compiled);
        return p.Files.Keys.Where(k => k.EndsWith(".uasset", StringComparison.OrdinalIgnoreCase) && r.IsMatch(k)).ToList();
    }

    static void Each(IEnumerable<string> paths, Action<string> work) =>
        Parallel.ForEach(paths, new ParallelOptions { MaxDegreeOfParallelism = Math.Max(2, Environment.ProcessorCount / 2) }, path => { try { work(path); } catch { /* one bad asset does not take the list down */ } });

    // ─────────────────────────────────────────────────────────── Valorant ──
    static ConcurrentBag<Item> Valorant(DefaultFileProvider p)
    {
        var bag = new ConcurrentBag<Item>();
        Each(Match(p, @"^ShooterGame/Content/Characters/([^/]+)/\1_PrimaryAsset\.uasset$"), path =>
        {
            var o = Read.Main(p, path);
            if (o == null || !o.GetOrDefault("bIsPlayableCharacter", false)) return;
            var ui = Read.Main(p, Read.Path(o, "UIData"));
            var name = Read.Text(ui, "DisplayName");
            if (name.Length > 0 && Compose.Agent(p, path) != null) bag.Add(new Item("agent|" + path, name, "Agents", Read.Path(ui, "DisplayIcon"), Read.English(ui, "DisplayName")));
        });
        var weapons = new ConcurrentDictionary<string, string>();
        string Weapon(string path) => path.Length == 0 ? "" : weapons.GetOrAdd(path, x => Read.Text(Read.Main(p, Read.Path(Read.Main(p, x), "UIData")), "DisplayName"));
        Each(Match(p, @"^ShooterGame/Content/Equippables/(Guns|Melee)/(?!.*/(Levels|Chromas|Attachments)/).*_PrimaryAsset\.uasset$"), path =>
        {
            var o = Read.Main(p, path);
            if (o == null || path.Contains("/Random/") || Read.Paths(o, "Levels").Count == 0) return;
            var ui = Read.Main(p, Read.Path(o, "UIData"));
            var name = Read.Text(ui, "DisplayName");
            if (name.Length == 0) return;
            try { if (!Read.Exists(p, Compose.Parts(p, "skin|" + path + "|0").Parts[0].Mesh)) return; } catch (PortingException) { return; }
            var melee = path.Contains("/Melee/");
            var shelf = melee ? "Knives" : Weapon(Read.Path(o, "Equippable"));
            if (shelf.Length == 0) shelf = "Weapons";
            var chromas = Read.Paths(o, "Chromas");
            for (var i = 0; i < Math.Max(1, chromas.Count); i++)
            {
                var c = i < chromas.Count ? Read.Main(p, Read.Path(Read.Main(p, chromas[i]), "UIData")) : null;
                var icon = Read.Path(c, "FullRender", "DisplayIcon");
                if (icon.Length == 0 && i == 0) icon = Read.Path(ui, "DisplayIcon");
                if (icon.Length == 0) icon = Read.Path(Read.Main(p, Read.Path(Read.Main(p, Read.Paths(o, "Levels")[0]), "UIData")), "DisplayIcon");
                var n = i == 0 ? name : Regex.Match(Read.Text(c, "DisplayName"), @"\(([^)]*)\)\s*$") is { Success: true } m ? name + " (" + m.Groups[1].Value + ")" : name;
                bag.Add(new Item("skin|" + path + "|" + i, n, shelf, icon, Read.English(ui, "DisplayName")));
            }
        });
        foreach (var (folder, shelf) in new[] { ("Buddies", "Charms"), ("Totems", "Totems") })
            Each(Match(p, @"^ShooterGame/Content/Equippables/" + folder + @"/(?!.*_Lv\d).*_PrimaryAsset\.uasset$"), path =>
            {
                var o = Read.Main(p, path);
                var ui = Read.Main(p, Read.Path(o, "UIData"));
                var name = Read.Text(ui, "DisplayName");
                if (name.Length > 0 && Compose.Charm(p, path) != null) bag.Add(new Item("charm|" + path, name, shelf, Read.Path(ui, "DisplayIcon"), Read.English(ui, "DisplayName")));
            });
        foreach (var x in Maps.List(p)) bag.Add(x);
        return bag;
    }

    // ─────────────────────────────────────────────────────────── Fortnite ──
    static readonly (string Pattern, string Shelf, string Kind)[] FortniteShelves =
    [
        (@"/Cosmetics/Characters/(CID_|Character_)[^/]*\.uasset$", "Characters", "hero"),
        (@"/Cosmetics/Backpacks/(BID_|Backpack_)[^/]*\.uasset$", "Backpacks", "pack"),
        (@"/Cosmetics/Pickaxes/[^/]*\.uasset$", "Pickaxes", "pickaxe"),
        (@"/Cosmetics/Gliders/[^/]*\.uasset$", "Gliders", "glider"),
        (@"/WID_(?!Harvest)(?!.*(Juno|Sprout|NPC|_AI_|Creative|Test))[^/]*\.uasset$", "Weapons", "gun"),
    ];

    /// <summary>The picture of a Fortnite item is inside one of the entries of its DataList.</summary>
    static string FortniteIcon(UObject o)
    {
        if (o.TryGetValue(out FInstancedStruct[] list, "DataList"))
            foreach (var entry in list)
                if (Read.Path(entry.NonConstStruct, "LargeIcon", "Icon") is { Length: > 0 } icon) return icon;
        return Read.Path(o, "LargePreviewImage", "SmallPreviewImage");
    }

    static int away;
    /// <summary>Items the game knows about whose files are not on this computer.</summary>
    public static int Away => away;

    static ConcurrentBag<Item> Fortnite(DefaultFileProvider p)
    {
        away = 0;
        var bag = new ConcurrentBag<Item>();
        foreach (var (pattern, shelf, kind) in FortniteShelves)
        {
            Each(Match(p, pattern).OrderBy(x => x, StringComparer.Ordinal), path =>
            {
                var o = Read.Main(p, path);
                var name = Read.Text(o, "ItemName");
                if (o == null || name.Length == 0 || Regex.IsMatch(name, @"^(TBD|null|\?+|Random)$", RegexOptions.IgnoreCase)) return;
                var icon = FortniteIcon(o);
                if (icon.Length == 0 || icon.Contains("DisguiseKit")) return;      // the disguises are all the same box
                if (icon.Contains("Placeholder", StringComparison.OrdinalIgnoreCase)) icon = "";      // the game has no picture of it yet: whoever shows it takes one
                // a skin whose pieces are on the internet enters by its list, without bringing thousands of files now
                if ((kind switch { "hero" => Read.Paths(o, "BaseCharacterParts"), "pack" => Read.Paths(o, "CharacterParts"), "pickaxe" => [Read.Path(o, "WeaponDefinition")], _ => [] }) is { Count: > 0 } pieces && pieces.Any(x => Online.Away(p, x)) && pieces.All(x => Read.Exists(p, x)))
                {
                    bag.Add(new Item(kind + "|" + path, name, shelf, icon, Read.English(o, "ItemName")));
                    return;
                }
                var parts = Compose.Fortnite(p, kind, o);
                if (parts.Count == 0 || parts.Any(x => !Read.Exists(p, x.Mesh) || x.Materials.Any(y => y.Length > 0 && !Read.Exists(p, y)))) { if (kind != "gun") Interlocked.Increment(ref away); return; }      // the game downloads most skins only when they are used
                bag.Add(new Item(kind + "|" + path, name, shelf, icon, Read.English(o, "ItemName")));
            });
        }
        // one per weapon, not one per rarity, and always the same one
        var guns = bag.Where(x => x.Shelf == "Weapons").GroupBy(x => x.Name + x.Icon).Select(x => x.MinBy(y => y.Id, StringComparer.Ordinal)!);
        return new ConcurrentBag<Item>(bag.Where(x => x.Shelf != "Weapons").Concat(guns));
    }
}
