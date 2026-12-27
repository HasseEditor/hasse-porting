using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using CUE4Parse.UE4.Assets.Exports.Animation;
using CUE4Parse_Conversion;
using CUE4Parse_Conversion.Exporters;
using CUE4Parse_Conversion.Options;

namespace HassePorting;

/// <summary>The movements of a character, one .psa each, in the folders the game keeps them.</summary>
public static class Motions
{
    static readonly Regex Skip = new(@"Face|LOD\d|Aim|Montage|Cosmetic|Corrective|_PS_|Subtract|Turn\d|Alt_?\d|Navigation|(Run|Walk|Sprint|Jump|Add|Melee|Dash_?|Slide_?)(NE|NW|SE|SW|E|W|S)(_|$)|(East|West|South|Back)(_|$)", RegexOptions.Compiled);
    static readonly Regex Core = new(@"Idle_|Run(Add)?N|Walk(Add)?N|SprintN|Jump(N|Land)?_LB|Fall|Death|HitReact|Throw|OrbCollect|CrouchIdle|CrouchWalkN", RegexOptions.Compiled);

    // the entrance of the agent, on the screen where the player chooses who to be. Props, cameras and montages stay out
    static readonly Regex Entrance = new(@"/CharSelect/Anims/(?!.*(Montage|_Pose|Camera|_Bomb_|_Compact_|HeroLeaf))CS_[^/]+$", RegexOptions.Compiled | RegexOptions.IgnoreCase);

    // ─────────────────────────────────────────────────────────── Fortnite ──
    const string Player = "/Game/Animation/Game/MainPlayer/";

    /// <summary>What a Fortnite character can do, by name, in list.json: nothing is brought yet. Each one comes with its own id, "emote|...".</summary>
    static JsonObject Emotes(Game g, string id, string folder)
    {
        if (!id.StartsWith("hero|")) return new JsonObject { ["motions"] = 0 };
        var p = g.Files;
        var hero = Read.Main(p, id[5..]);
        var woman = hero?.GetOrDefault("Gender", new CUE4Parse.UE4.Objects.UObject.FName()).Text?.EndsWith("Female") == true;
        var list = new List<(string Kind, string Path, string Name, string English)>();
        void Basic(string kind, string path) { if (Read.Exists(p, path)) list.Add((kind, path, "", "")); }
        Basic("own", Read.Path(hero, "FrontendAnimMontageIdleOverride"));
        var menu = Player + "Menu/BR/";
        foreach (var x in woman ? new[] { "Female_Commando_Idle_01", "Female_Commando_Idle_02", "Female_LobbyIdle_HandOnHip_L" } : ["Male_commando_Idle_1", "Male_commando_Idle_2", "Male_LobbyIdle_HandsDownWide"]) Basic("idle", menu + x);
        Basic("run", Player + "Locomotion/Medium/Male/Sprint/Sprint_Default");
        Basic("jog", Player + "Locomotion/Medium/Male/Jog/AssaultRifleRelaxed/M_Jog_ARRelaxed_N_Core");
        var bag = new System.Collections.Concurrent.ConcurrentBag<(string, string, string, string)>();
        Parallel.ForEach(p.Files.Keys.Where(k => k.Contains("/Cosmetics/Dances/", StringComparison.OrdinalIgnoreCase) && k.EndsWith(".uasset") && Regex.IsMatch(k, @"/(EID_|Emote_)[^/]*$", RegexOptions.IgnoreCase)).Distinct(), new ParallelOptions { MaxDegreeOfParallelism = Math.Max(2, Environment.ProcessorCount / 2) }, path =>
        {
            try
            {
                var o = Read.Main(p, path);
                var name = Read.Text(o, "ItemName");
                if (name.Length == 0 || Regex.IsMatch(name, @"^(TBD|null|\?+|Random)$", RegexOptions.IgnoreCase)) return;
                var move = woman ? Read.Path(o, "AnimationFemaleOverride", "Animation") : Read.Path(o, "Animation");
                if (Read.Exists(p, move)) bag.Add(("emote", move, name, Read.English(o, "ItemName")));
            }
            catch { /* one bad emote is left out */ }
        });
        list.AddRange(bag.GroupBy(x => x.Item2).Select(x => x.MinBy(y => y.Item3, StringComparer.Ordinal)).OrderBy(x => x.Item3, StringComparer.OrdinalIgnoreCase));
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "list.json"), new JsonArray(list.Select(x => (JsonNode) new JsonObject { ["kind"] = x.Kind, ["id"] = "emote|" + x.Path, ["name"] = x.Name, ["english"] = x.English }).ToArray()).ToJsonString());
        return new JsonObject { ["motions"] = list.Count, ["code"] = "fortnite" };
    }

    /// <summary>One movement, as a .psa. A montage is a queue of movements: the longest one is the emote, the others are how it starts and ends.</summary>
    static JsonObject Emote(Game g, string path, string folder)
    {
        var o = g.Files.SafeLoadPackageObject(path.Contains('.') ? path : path + "." + path[(path.LastIndexOf('/') + 1)..]);
        if (o is UAnimMontage m)
        {
            var body = m.SlotAnimTracks.Where(x => !x.SlotName.Text.Contains("Fac", StringComparison.OrdinalIgnoreCase)).SelectMany(x => x.AnimTrack.AnimSegments ?? []).ToList();
            o = body.OrderByDescending(x => (x.AnimEndTime - x.AnimStartTime) * Math.Max(1, x.LoopingCount)).Select(x => x.AnimReference is { IsNull: false } r && r.TryLoad(out var y) ? y : null).FirstOrDefault(x => x is UAnimSequence);
        }
        if (o is not UAnimSequence a) throw new PortingException("empty", "This movement has nothing to show.");
        var temp = Path.Combine(folder, "_" + Guid.NewGuid().ToString("N")[..8]);
        try
        {
            var session = new ExportSession();
            session.Add(new AnimationExporter(a));
            session.RunAsync(temp, new ExportOptions(meshFormat: EMeshFormat.ActorX, exportMaterials: false)).GetAwaiter().GetResult();
            var made = Directory.EnumerateFiles(temp, "*.psa", SearchOption.AllDirectories).FirstOrDefault() ?? throw new PortingException("empty", "This movement has nothing to show.");
            var target = Path.Combine(folder, Path.GetFileNameWithoutExtension(path.Split('.')[0].Split('/')[^1]) + ".psa");
            File.Move(made, target, true);
            return new JsonObject { ["motions"] = 1, ["code"] = "fortnite", ["file"] = target };
        }
        finally { if (Directory.Exists(temp)) Directory.Delete(temp, true); }
    }

    public static JsonObject Save(Game g, string id, string folder)
    {
        if (g.Key == "fortnite") return id.StartsWith("emote|") ? Emote(g, id[6..], folder) : Emotes(g, id, folder);
        if (g.Key != "valorant" || !id.StartsWith("agent|")) return new JsonObject { ["motions"] = 0 };
        var code = id.Split('/')[^2];
        var count = 0;
        foreach (var (from, to, mine) in new[]
        {
            ($"ShooterGame/Content/Characters/{code}/", $"Characters/{code}/", true),
            ("ShooterGame/Content/Characters/_Core/", "Characters/_Core/", false),
            ("ShooterGame/Content/Equippables/Melee/S0/", "WEAPON/Melee/S0/", false),
        })
        {
            var done = Path.Combine(folder, to, mine ? "ok2" : "ok");       // 2: with the entrance
            if (File.Exists(done)) continue;                  // the shared ones are written once
            var session = new ExportSession { MaxDegreeOfParallelism = Math.Max(2, Environment.ProcessorCount / 2) };
            foreach (var path in g.Files.Files.Keys.Where(k => k.StartsWith(from, StringComparison.OrdinalIgnoreCase) && k.EndsWith(".uasset")))
            {
                var name = path[(path.LastIndexOf('/') + 1)..^7];
                if (!(mine && Entrance.IsMatch(path[..^7])) && (!name.StartsWith("TP_") || !path.Contains("/3P/") || Skip.IsMatch(name) || !mine && to.StartsWith("Characters") && !Core.IsMatch(name))) continue;
                try { if (g.Files.SafeLoadPackageObject<UAnimSequence>(path[..^7] + "." + name) is { } a) session.Add(new AnimationExporter(a)); } catch { /* one bad movement is left out */ }
            }
            var temp = Path.Combine(folder, "_temp");
            session.RunAsync(temp, new ExportOptions(meshFormat: EMeshFormat.ActorX, exportMaterials: false)).GetAwaiter().GetResult();
            var made = Path.Combine(temp, from.Replace('/', Path.DirectorySeparatorChar));
            if (Directory.Exists(made))
                foreach (var file in Directory.EnumerateFiles(made, "*.psa", SearchOption.AllDirectories))
                {
                    var target = Path.Combine(folder, to, Path.GetRelativePath(made, file));
                    Directory.CreateDirectory(Path.GetDirectoryName(target)!);
                    File.Move(file, target, true);
                    count++;
                }
            if (Directory.Exists(temp)) Directory.Delete(temp, true);
            Directory.CreateDirectory(Path.GetDirectoryName(done)!);
            File.WriteAllText(done, "");
        }
        return new JsonObject { ["motions"] = count, ["code"] = code };
    }
}
