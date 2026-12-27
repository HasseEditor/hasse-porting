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

    public static JsonObject Save(Game g, string id, string folder)
    {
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
