using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using Newtonsoft.Json;

namespace HassePorting;

public static class Commands
{
    static string S(JsonObject m, string k, string other = "") => m[k]?.GetValue<string>() ?? other;

    public static JsonNode Run(Game g, JsonObject m)
    {
        switch (S(m, "cmd"))
        {
            case "open":
                var t = System.Diagnostics.Stopwatch.StartNew();
                g.Open(S(m, "game"), S(m, "paks"), S(m, "tools"), m["keys"]!.AsObject().ToDictionary(x => x.Key, x => x.Value!.GetValue<string>()), m["mappings"]?.GetValue<string>(), S(m, "language", "pt-BR"), m["online"]?.GetValue<string>());
                return new JsonObject { ["files"] = g.Files.Files.Count, ["mounted"] = g.Files.MountedVfs.Count, ["closed"] = g.Files.UnloadedVfs.Count, ["ms"] = t.ElapsedMilliseconds, ["memory"] = GC.GetTotalMemory(false) >> 20, ["online"] = g.Net?.Lists ?? 0 };
            case "online":
                return new JsonObject { ["lists"] = g.Net?.Lists ?? 0, ["asked"] = g.Net?.Asked ?? 0, ["failed"] = g.Net?.Failed ?? 0, ["bytes"] = g.Net?.Bytes ?? 0, ["memory"] = Environment.WorkingSet >> 20, ["names"] = new JsonArray(g.Files.MountedVfs.Where(x => x is CUE4Parse.UE4.IO.IoStoreOnDemandReader).Select(x => (JsonNode) $"{x.Name} {x.FileCount} {x.ReadOrder}").ToArray()) };
            case "files":
                var r = new Regex(S(m, "pattern"), RegexOptions.IgnoreCase | RegexOptions.Compiled);
                var hits = g.Files.Files.Keys.Where(k => r.IsMatch(k)).OrderBy(k => k).ToList();
                return new JsonObject { ["total"] = hits.Count, ["files"] = new JsonArray(hits.Take(m["limit"]?.GetValue<int>() ?? 200).Select(x => (JsonNode)x).ToArray()) };
            case "json":
                return new JsonObject { ["json"] = JsonConvert.SerializeObject(g.Files.LoadPackage(S(m, "id")).GetExports(), Formatting.Indented) };
            case "catalog":
                return new JsonObject { ["items"] = new JsonArray(Catalog.Build(g).Select(x => (JsonNode) new JsonObject { ["id"] = x.Id, ["name"] = x.Name, ["shelf"] = x.Shelf, ["icon"] = x.Icon, ["english"] = x.English, ["of"] = x.Of.Length > 0 ? x.Of : null }).ToArray()), ["away"] = Catalog.Away, ["online"] = g.Net?.Lists ?? 0 };
            case "parts":
                return new JsonObject { ["parts"] = new JsonArray(Compose.Parts(g, S(m, "id")).Parts.Select(x => (JsonNode) new JsonObject { ["mesh"] = x.Mesh, ["materials"] = new JsonArray(x.Materials.Select(y => (JsonNode) y).ToArray()) }).ToArray()) };
            case "icon":
                return new JsonObject { ["done"] = Exporter.Icon(g, S(m, "icon"), S(m, "file")) };
            case "bones":
                return new JsonObject { ["bones"] = new JsonObject(g.Files.SafeLoadPackageObject(S(m, "id")) is CUE4Parse.UE4.Assets.Exports.SkeletalMesh.USkeletalMesh k ? Exporter.Bones(k).Select(x => KeyValuePair.Create(x.Key, (JsonNode?) x.Value.ToString())) : []) };
            case "motions":
                return Motions.Save(g, S(m, "id"), S(m, "folder"));
            case "export":
                return S(m, "id").StartsWith("map|") ? Maps.Run(g, S(m, "id"), S(m, "folder")) : Exporter.Run(g, S(m, "id"), S(m, "folder"));
        }
        throw new PortingException("unknown", "Unknown command.");
    }
}
