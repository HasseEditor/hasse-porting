using System.Numerics;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using CUE4Parse.FileProvider;
using CUE4Parse.UE4.Assets.Exports;
using CUE4Parse.UE4.Assets.Exports.Component;
using CUE4Parse.UE4.Assets.Exports.Component.StaticMesh;
using CUE4Parse.UE4.Assets.Exports.StaticMesh;
using CUE4Parse.UE4.Objects.Core.Math;

namespace HassePorting;

/// <summary>The maps of Valorant. The game already keeps each one split by area, one file for each: that is what the person brings, one area at a time.</summary>
public static class Maps
{
    // what is not a place to stand on: skies, lights, effects, party decorations and leftovers of the making
    static readonly Regex Aside = new(@"vista|vfx|lighting|activations|birthday|skybox|camera|sequence|block(out|mesh)|sign(s|age)$|destruct|deprecated|outdated|working|_hide$|cutcontent|snow|bakerooms|arrivalrooms|characterscale|keyart|^(decals|crystals|saltskirts|murals|basalt|lantern|vegetation|vtol|jumpcourse)", RegexOptions.IgnoreCase);
    // training grounds and modes that are not one of the maps people know
    static readonly Regex NotAMap = new(@"^(AbilityDraft|NPEV2|Poveglia|Duel|HURM|Menu|Init|PregameV2)$|_Copy$", RegexOptions.IgnoreCase);

    /// <summary>{area: its files}. "AtkSpawn_Props" goes with "AtkSpawn".</summary>
    public static SortedDictionary<string, List<string>> Areas(DefaultFileProvider p, string map)
    {
        var found = new SortedDictionary<string, List<string>>(StringComparer.Ordinal);
        var start = "ShooterGame/Content/Maps/" + map + "/";
        var tails = p.Files.Keys.Where(k => k.StartsWith(start, StringComparison.OrdinalIgnoreCase) && k.EndsWith(".umap", StringComparison.OrdinalIgnoreCase))
            .Select(k => (File: k, Tail: Regex.Match(k, @"/[^/]*?_Art_([^/]+)\.umap$", RegexOptions.IgnoreCase).Groups[1].Value))
            .Where(x => x.Tail.Length > 0 && !Aside.IsMatch(x.Tail)).OrderBy(x => x.Tail.Length).ThenBy(x => x.File, StringComparer.Ordinal).ToList();
        foreach (var (file, tail) in tails)
        {
            var home = found.Keys.FirstOrDefault(k => tail.StartsWith(k + "_", StringComparison.OrdinalIgnoreCase) && k.Length > 1) ?? tail;
            if (!found.TryGetValue(home, out var files)) found[home] = files = [];
            files.Add(file);
        }
        return found;
    }

    /// <summary>"AtkPathA" -> "Attack Path A": plain English, so that whoever shows it can translate it.</summary>
    public static string Name(string area)
    {
        var s = area.Replace("_", " ");
        s = Regex.Replace(s, @"(?<=[a-z])(?=[A-Z])|(?<=^[ABC])(?=[A-Z][a-z])|(?<=[A-Z])(?=[A-Z][a-z])", " ");
        s = Regex.Replace(s, @"\bAtk\b", "Attack");
        s = Regex.Replace(s, @"\bDef\b", "Defense");
        s = Regex.Replace(s, @"\s+", " ").Trim();
        return s switch { "A" or "B" or "C" => s + " Site", "Attack" => "Attack Spawn", "Defense" => "Defense Spawn", _ => s };
    }

    public static IEnumerable<Item> List(DefaultFileProvider p)
    {
        foreach (var file in p.Files.Keys.Where(k => Regex.IsMatch(k, @"^ShooterGame/Content/Maps/([^/]+)/\1_PrimaryAsset\.uasset$", RegexOptions.IgnoreCase)).OrderBy(k => k, StringComparer.Ordinal).ToList())
        {
            var map = file.Split('/')[3];
            if (NotAMap.IsMatch(map)) continue;
            List<Item> rows = [];
            try
            {
                var o = Read.Main(p, file);
                var ui = Read.Main(p, Read.Path(o, "UIData"));
                var name = Read.Text(ui, "DisplayName");
                var areas = Areas(p, map);
                if (name.Length == 0 || areas.Count == 0) continue;
                var id = "map|" + map;
                var icon = Read.Path(o, "LevelSplashScreen");
                rows.Add(new Item(id, name, "Maps", icon.Length > 0 ? icon : Read.Path(ui, "ListViewIconTall", "ListViewIcon"), Read.English(ui, "DisplayName")));
                rows.AddRange(areas.Keys.Select(a => new Item(id + "|" + a, name + " | " + Name(a), id, "", name + " " + Name(a), id)));
            }
            catch { continue; }                               // one map that changed its format does not take the others away
            foreach (var r in rows) yield return r;
        }
    }

    // ────────────────────────────────────────────────────────────── export ──
    public sealed record Piece(UStaticMesh Mesh, List<string> Paint, FTransform Place, FColor[]?[]? Colors = null);      // Colors: painted by hand on this one piece, for each level of detail

    static bool Hidden(UObject? o) => o != null && (!o.GetOrDefault("bVisible", true) || o.GetOrDefault("bHiddenInGame", false) || o.GetOrDefault("bHidden", false));

    /// <summary>The list of fields of the game sometimes comes with one or two missing in the repeated pieces, and everything after them is read out of place.
    /// When none of them says which mesh it shows, the count is moved until they do.</summary>
    static List<UObject> Things(Game g, string file)
    {
        List<UObject> Load() => g.Files.TryLoadPackage(file, out var package) ? package.GetExports().ToList() : [];
        static (int All, int Good) Count(List<UObject> list)
        {
            var many = list.OfType<UInstancedStaticMeshComponent>().ToList();
            return (many.Count, many.Count(x => !x.GetStaticMesh().IsNull && x.PerInstanceSMData is { Length: > 0 }));
        }
        var best = Load();
        var (all, good) = Count(best);
        if (all == 0 || good * 2 >= all || g.Files.MappingsForGame?.Types.TryGetValue("InstancedStaticMeshComponent", out var fields) != true || fields == null) return best;
        var (first, kept) = (fields.PropertyCount, fields.PropertyCount);
        foreach (var step in new[] { 1, 2, 3, 4, -1, -2 })
        {
            fields.PropertyCount = first + step;
            var list = Load();
            if (Count(list).Good is var now && now > good) (best, good, kept) = (list, now, first + step);
            if (good == all) break;
        }
        fields.PropertyCount = kept;
        return best;
    }

    public static List<Piece> Pieces(Game g, string file, List<string> missing)
    {
        var result = new List<Piece>();
        var things = Things(g, file);
        if (things.Count == 0) { missing.Add(file); return result; }
        foreach (var o in things)
        {
            if (o is not UStaticMeshComponent c || Hidden(c) || Hidden(c.Outer?.Object?.Value)) continue;
            try
            {
                if (c.GetLoadedStaticMesh() is not { } mesh) { missing.Add(c.Outer?.Name.Text ?? c.Name); continue; }
                if (Regex.IsMatch(mesh.Name, @"collision|blocker|_vol(ume)?$|^(cube|plane|sphere|cylinder)$|skybox|skydome|killz|godray|lightshaft|fogsheet|fog_?card", RegexOptions.IgnoreCase)) continue;
                var paint = Read.Paths(c, "OverrideMaterials");
                var place = c.GetAbsoluteTransform();
                if (c is UInstancedStaticMeshComponent { PerInstanceSMData: { Length: > 0 } many })
                    result.AddRange(many.Select(x => new Piece(mesh, paint, x.TransformData * place)));
                else if (c is not UInstancedStaticMeshComponent) result.Add(new Piece(mesh, paint, place, c.LODData?.Select(x => x.OverrideVertexColors?.Data).ToArray()));
            }
            catch (Exception e) when (e is not OutOfMemoryException) { missing.Add(c.Name); }
        }
        return result;
    }

    public static JsonObject Run(Game g, string id, string folder)
    {
        var s = id.Split('|');
        if (s.Length < 3 || !Areas(g.Files, s[1]).TryGetValue(s[2], out var files)) throw new PortingException("model_unknown", "This area is not in the game.");
        var missing = new List<string>();
        var pieces = files.SelectMany(f => Pieces(g, f, missing)).ToList();
        if (pieces.Count == 0) throw new PortingException("empty", "This area has no visible model.");
        return Exporter.Place(g, pieces, folder, missing);
    }
}
