using System.Text.RegularExpressions;
using CUE4Parse.FileProvider;
using CUE4Parse.UE4.Assets.Exports;

namespace HassePorting;

/// <summary>A mesh of the item. Materials replaces the mesh's own, slot by slot (empty: keeps it). Bone: where it hangs on the first part.</summary>
public sealed record Part(string Mesh, List<string> Materials, string Bone = "");

/// <summary>Which meshes and materials make up each item, the way the game puts them together.</summary>
public static class Compose
{
    /// <summary>skinned = a character, which keeps its bones.</summary>
    public static (bool Skinned, List<Part> Parts) Parts(Game g, string id) => Parts(g.Files, id);

    public static (bool Skinned, List<Part> Parts) Parts(DefaultFileProvider p, string id)
    {
        var s = id.Split('|');
        if (s.Length < 2) throw new PortingException("model_unknown", "This model is not in the game.");
        var parts = s[0] switch
        {
            "agent" => Agent(p, s[1]) is { } mesh ? [new Part(mesh, [])] : [],
            "skin" => Skin(p, s[1], s.Length > 2 ? int.Parse(s[2]) : 0),
            "charm" => Charm(p, s[1]) is { } mesh ? [mesh] : [],
            _ => Fortnite(p, s[0], Read.Main(p, s[1])),
        };
        if (parts.Count == 0) throw new PortingException("empty", "This item has no visible model.");
        return (s[0] is "agent" or "hero", parts);
    }

    // ─────────────────────────────────────────────────────────── Valorant ──
    /// <summary>The whole body: the one seen by the other players, or the one of the selection screen.</summary>
    public static string? Agent(DefaultFileProvider p, string path)
    {
        var code = path.Split('/')[^2];
        foreach (var tail in new[] { "S0/3P/Models/TP_{0}_S0_Skelmesh", "S0/CharSelect/Models/CS_{0}_S0_Skelmesh" })
        {
            var file = $"ShooterGame/Content/Characters/{code}/" + string.Format(tail, code);
            if (p.Files.ContainsKey(file + ".uasset")) return file + "." + file[(file.LastIndexOf('/') + 1)..];
        }
        return null;
    }

    public static Part? Charm(DefaultFileProvider p, string path)
    {
        var o = Read.Main(p, path);
        var level = Read.Paths(o, "Levels") is { Count: > 0 } l ? Read.Main(p, l[^1]) : o;
        var a = Read.Main(p, Read.Path(level, "CharmAttachment", "TotemAttachment", "Attachment"));
        var mesh = Read.Path(a, "Charm", "Charm Mesh", "SkeletalCharm", "Mesh", "StaticMesh", "SkeletalMesh");
        return mesh.Length > 0 ? new Part(mesh, Read.Paths(a, "MaterialOverrides")) : null;
    }

    /// <summary>The weapon as it comes from the factory: many skins only paint it.</summary>
    static (string Mesh, List<string> Paint, string Magazine, List<string> MagazinePaint) Plain(DefaultFileProvider p, UObject? skin)
    {
        var weapon = Read.Path(skin, "Equippable");
        var gun = Read.Path(Read.Main(p, weapon), "Equippable");
        string mesh = "", magazine = "";
        List<string> paint = [], magazinePaint = [];
        if (gun.Length > 0 && p.TryLoadPackage(p.FixPath(gun.Split('.')[0]), out var package))
            foreach (var o in package.GetExports())
                if (o.Name.StartsWith("WeaponMesh1P") && mesh.Length == 0) (mesh, paint) = (Read.Path(o, "SkeletalMesh", "SkinnedAsset", "SkeletalMeshAsset"), Read.Paths(o, "OverrideMaterials"));
                else if (o.Name.StartsWith("Magazine_1P") && magazine.Length == 0) (magazine, magazinePaint) = (Read.Path(o, "StaticMesh", "SkeletalMesh"), Read.Paths(o, "OverrideMaterials"));
        if (mesh.Length == 0 && weapon.Length > 0)            // one of them does not say it: it is in the usual place
        {
            var folder = p.FixPath(weapon.Split('.')[0]);
            folder = folder[..(folder.LastIndexOf('/') + 1)] + "S0/1P/Models/";
            string Find(string end) => p.Files.Keys.FirstOrDefault(k => k.StartsWith(folder, StringComparison.OrdinalIgnoreCase) && Regex.IsMatch(k, end, RegexOptions.IgnoreCase)) is { } k ? k[..^7] + "." + k[(k.LastIndexOf('/') + 1)..^7] : "";
            mesh = Find(@"/GN_[^/_]+_S\d_Skelmesh\.uasset$");
            magazine = Find(@"/GN_[^/_]+_Magazine_S\d_Staticmesh\.uasset$");
        }
        return (mesh, paint, magazine, magazinePaint);
    }

    static List<Part> Skin(DefaultFileProvider p, string path, int chroma)
    {
        var o = Read.Main(p, path);
        UObject? skin = null, first = null;
        foreach (var level in Read.Paths(o, "Levels"))
            if (Read.Main(p, Read.Path(Read.Main(p, level), "SkinAttachment")) is { } s)
            {
                first ??= s;
                if (Read.Path(s, "Weapon 1P Cosmetic", "Weapon 1P", "NewMesh", "Weapon 3P", "3p Mesh").Length > 0) { skin = s; break; }
            }
        var own = skin != null;
        skin ??= first;
        if (skin == null) return [];
        var chromas = Read.Paths(o, "Chromas");
        var c = chroma > 0 && chroma < chromas.Count ? Read.Main(p, Read.Path(Read.Main(p, chromas[chroma]), "EquippableSkinChroma")) : null;
        List<string> Paint(string mine, string skins) => Read.Paths(c, mine) is { Count: > 0 } x ? x : Read.Paths(skin, skins);
        var magazine = Read.Path(skin, "Magazine 1P", "Magazine 3P");
        var magazinePaint = Paint("1pMagazine MaterialOverrides", "1pMagazine MaterialOverrides");
        // some come in two: the gun and what goes over it. When one of them is only the plain base that carries the movement, the other is the whole gun
        var (body, over) = (Read.Path(skin, "Weapon 1P"), Read.Path(skin, "Weapon 1P Cosmetic"));
        static bool Base(string x) => Regex.IsMatch(x, @"_base_?mesh_[^/]*$", RegexOptions.IgnoreCase);
        if (over.Length > 0 && (body.Length == 0 || Base(body))) (body, over) = (over, "");
        static string Gun(string x) => Regex.Match(x, @"/GN_([^/_]+)_[^/]*$").Groups[1].Value;
        if (over == body || Base(over) || Gun(over) != Gun(body)) over = "";
        var mesh = body.Length > 0 ? body : Read.Path(skin, "NewMesh", "Weapon 3P", "3p Mesh");
        var paint = Paint("MaterialOverrides", "1p MaterialOverrides");
        if (!own || magazine.Length == 0 && magazinePaint.Count > 0)
        {
            var plain = Plain(p, o);
            if (!own) (mesh, paint) = (plain.Mesh, paint.Count > 0 ? paint : plain.Paint);
            if (magazine.Length == 0) (magazine, magazinePaint) = (plain.Magazine, magazinePaint.Count > 0 ? magazinePaint : plain.MagazinePaint);
        }
        if (mesh.Length == 0) return [];
        var result = new List<Part> { new(mesh, paint) };
        if (own && over.Length > 0) result.Add(new Part(over, []));
        if (magazine.Length > 0) result.Add(new Part(magazine, magazinePaint, "Magazine_Main"));
        // the scope, the sight and the silencer are items of their own: without them a sniper comes with a hole on top
        var mine = Attachments(p, o);
        var colored = chroma > 0 && chroma < chromas.Count ? Attachments(p, Read.Main(p, chromas[chroma])) : [];
        foreach (var (kind, item) in mine)
        {
            var muzzle = kind.Contains("Muzzle", StringComparison.OrdinalIgnoreCase);
            var layers = new[] { colored.GetValueOrDefault(kind), item, Read.Main(p, kind) };      // the color, the skin, the one from the factory
            string[] meshes = muzzle ? ["1p Mesh", "3p Mesh"] : ["1pReflexMesh", "3pReflexMesh"], paints = muzzle ? ["1p MaterialOverrides", "MaterialOverrides"] : ["MaterialOverrides", "1p MaterialOverrides"];
            var piece = layers.Select(x => Read.Path(x, meshes)).FirstOrDefault(x => x.Length > 0) ?? (muzzle ? Silencer : RedDot);
            var dress = layers.SelectMany(x => paints.Select(n => Read.Paths(x, n))).FirstOrDefault(x => x.Count > 0) ?? [];
            result.Add(new Part(piece, dress, muzzle ? "Muzzle" : "Reflex"));
        }
        return result;
    }

    const string Silencer = "/Game/Equippables/Guns/Attachments/Silencer/S0/1P/Models/GN_Silencer_S0_Skelmesh.GN_Silencer_S0_Skelmesh";
    const string RedDot = "/Game/Equippables/Guns/Attachments/RedDot/S0/1P/Models/GN_RedDot_S0_Skelmesh.GN_RedDot_S0_Skelmesh";

    /// <summary>{the kind of attachment: the one this skin (or color) puts in its place}</summary>
    static Dictionary<string, UObject?> Attachments(DefaultFileProvider p, UObject? o)
    {
        var found = new Dictionary<string, UObject?>();
        if (o != null && o.TryGetValue(out CUE4Parse.UE4.Assets.Objects.UScriptMap map, "AttachmentOverrides"))
            foreach (var (k, v) in map.Properties)
                if (Soft(k?.GenericValue) is { Length: > 0 } kind && !found.Keys.Any(x => x.Contains("Muzzle") == kind.Contains("Muzzle")))
                    found[kind] = Read.Main(p, Soft(v?.GenericValue));
        return found;
    }

    static string Soft(object? value) => value switch
    {
        CUE4Parse.UE4.Objects.UObject.FSoftObjectPath s => s.AssetPathName.Text,
        CUE4Parse.UE4.Objects.UObject.FPackageIndex { IsNull: false } i => i.ResolvedObject?.GetPathName() ?? "",
        CUE4Parse.UE4.Assets.Objects.FScriptStruct { StructType: CUE4Parse.UE4.Objects.UObject.FSoftObjectPath s } => s.AssetPathName.Text,
        _ => value?.ToString() ?? "",
    };

    // ─────────────────────────────────────────────────────────── Fortnite ──
    public static List<Part> Fortnite(DefaultFileProvider p, string kind, UObject? o)
    {
        if (o == null) return [];
        switch (kind)
        {
            case "hero": return CharacterParts(p, Read.Paths(o, "BaseCharacterParts") is { Count: > 0 } b ? b : OldParts(p, o));
            case "pack": return CharacterParts(p, Read.Paths(o, "CharacterParts"));
            case "glider": return Read.Path(o, "SkeletalMesh", "StaticMesh") is { Length: > 0 } g ? [new Part(g, Overrides(o))] : [];
            case "pickaxe": o = Read.Main(p, Read.Path(o, "WeaponDefinition")); break;
        }
        var right = Read.Path(o, "WeaponMeshOverride");
        if (right.Length == 0) right = InData(o, "PickupSkeletalMesh");
        if (right.Length == 0) right = InData(o, "PickupStaticMesh");
        return right.Length > 0 ? [new Part(right, Overrides(o))] : [];
    }

    static string InData(UObject? o, string name)
    {
        if (o != null && o.TryGetValue(out CUE4Parse.UE4.Assets.Objects.FInstancedStruct[] list, "DataList"))
            foreach (var entry in list)
                if (Read.Path(entry.NonConstStruct, name) is { Length: > 0 } mesh) return mesh;
        return "";
    }

    static List<string> OldParts(DefaultFileProvider p, UObject o)
    {
        var hero = Read.Main(p, Read.Path(o, "HeroDefinition"));
        return Read.Paths(hero, "Specializations") is { Count: > 0 } s ? Read.Paths(Read.Main(p, s[0]), "CharacterParts") : [];
    }

    static List<Part> CharacterParts(DefaultFileProvider p, List<string> paths)
    {
        var result = new List<(int Order, Part Part)>();
        foreach (var path in paths)
        {
            var o = Read.Main(p, path);
            var mesh = Read.Path(o, "SkeletalMesh");
            if (o == null || mesh.Length == 0) continue;
            var body = o.GetOrDefault("CharacterPartType", new CUE4Parse.UE4.Objects.UObject.FName("Head")).Text.EndsWith("Body");
            result.Add((body ? 0 : 1, new Part(mesh, Overrides(o), Read.Main(p, path) is { } x ? Socket(x) : "")));
        }
        return result.OrderBy(x => x.Order).Select(x => x.Part).ToList();
    }

    static string Socket(UObject o) =>
        o.TryGetValue(out UObject extra, "AdditionalData") && !extra.GetOrDefault("bAttachToSocket", true) ? "" : extra?.GetOrDefault("AttachSocketName", new CUE4Parse.UE4.Objects.UObject.FName()).Text is { } s && s != "None" ? s : "";

    /// <summary>Fortnite says the slot of each replaced material.</summary>
    static List<string> Overrides(UObject? o)
    {
        var result = new List<string>();
        if (o != null && o.TryGetValue(out CUE4Parse.UE4.Assets.Objects.FStructFallback[] list, "MaterialOverrides"))
            foreach (var x in list)
            {
                var i = x.GetOrDefault("MaterialOverrideIndex", 0);
                while (result.Count <= i && i < 64) result.Add("");
                if (i < result.Count) result[i] = Read.Path(x, "OverrideMaterial");
            }
        return result;
    }
}
