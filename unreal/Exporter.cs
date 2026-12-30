using System.Numerics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json.Nodes;
using CUE4Parse.UE4.Assets.Exports;
using CUE4Parse.UE4.Assets.Exports.Material;
using CUE4Parse.UE4.Assets.Exports.SkeletalMesh;
using CUE4Parse.UE4.Assets.Exports.StaticMesh;
using CUE4Parse.UE4.Assets.Exports.Texture;
using CUE4Parse.UE4.Objects.Core.Math;
using CUE4Parse_Conversion;
using CUE4Parse_Conversion.Dto;
using CUE4Parse_Conversion.Options;
using CUE4Parse_Conversion.Textures;
using SkiaSharp;

namespace HassePorting;

public static class Exporter
{
    static readonly ExportOptions Options = new(exportMaterials: false, exportMorphTargets: false, exportHdrTexturesAsHdr: false, pngCompressionLevel: 1);
    static int MaxTexture = 2048;
    const int MostFaces = 340000;                             // a whole area has to stay light enough to move on the screen

    // ─────────────────────────────────────────────────────────── pictures ──
    static SKBitmap? Bitmap(UTexture texture, int max)
    {
        using var raw = texture.Decode(max, Options)?.ToSkBitmap();
        if (raw == null) return null;
        var small = Math.Min(1f, max / (float) Math.Max(raw.Width, raw.Height));
        var info = new SKImageInfo(Math.Max(1, (int) (raw.Width * small)), Math.Max(1, (int) (raw.Height * small)), SKColorType.Rgba8888, SKAlphaType.Unpremul);
        var result = new SKBitmap(info);
        if (raw.ScalePixels(result, SKFilterQuality.Medium)) return result;
        result.Dispose();
        return null;
    }

    /// <summary>A PNG that is fast to write: these files live for a few seconds.</summary>
    static SKData Quick(SKBitmap b)
    {
        using var pixels = b.PeekPixels();
        return pixels.Encode(new SKPngEncoderOptions(SKPngEncoderFilterFlags.Sub, 1));
    }

    public static bool Icon(Game g, string path, string file)
    {
        if (path.Length == 0 || g.Files.SafeLoadPackageObject(path) is not { } o) return false;
        if (o is UMaterialInterface m) o = Textures(m).Color!;
        if (o is not UTexture t) return false;
        using var b = Bitmap(t, 384);
        if (b == null) return false;
        using var data = b.Encode(SKEncodedImageFormat.Webp, 88);
        File.WriteAllBytes(file, data.ToArray());
        return true;
    }

    // ────────────────────────────────────────────────────────── materials ──
    public sealed record Look(UTexture? Color, UTexture? Normal, UTexture? Mask, UTexture? Light, bool Cut, bool Glass, bool Swizzle, Vector4 Tint, Vector3 Glow);

    static UTexture? Find(UMaterialInterface m, CMaterialParams2 p, string[] names, string fallback)
    {
        // what the skin itself changes comes before what it inherits: the parent often has a plain black picture under another name
        for (var x = m as UMaterialInstanceConstant; x != null; x = Above(x))
            foreach (var name in names)
                foreach (var v in x.TextureParameterValues)
                    if (v.Name.Equals(name, StringComparison.OrdinalIgnoreCase) && v.ParameterValue is { IsNull: false } i && i.TryLoad<UTexture>(out var mine)) return mine;
        return p.TryGetTexture2d(out var t, names) || p.TryGetTexture2d(out t, fallback) ? t : null;
    }

    public static Look Textures(UMaterialInterface m)
    {
        var p = new CMaterialParams2();
        m.GetParams(p, EMaterialDepth.AllLayersNoRef);
        var tint = p.TryGetLinearColor(out var c, CMaterialParams2.DiffuseColors[0]) ? new Vector4(c.R, c.G, c.B, 1) : Vector4.One;
        var glow = p.TryGetLinearColor(out var e, CMaterialParams2.EmissiveColors[0]) ? new Vector3(e.R, e.G, e.B) : Vector3.One;
        p.TryGetSwitch(out var swizzle, "SwizzleRoughnessToGreen");
        return new Look(Find(m, p, CMaterialParams2.Diffuse[0], CMaterialParams2.FallbackDiffuse), Find(m, p, CMaterialParams2.Normals[0], CMaterialParams2.FallbackNormals),
            Find(m, p, CMaterialParams2.SpecularMasks[0], CMaterialParams2.FallbackSpecularMasks), Find(m, p, CMaterialParams2.Emissive[0], CMaterialParams2.FallbackEmissive),
            p.BlendMode == EBlendMode.BLEND_Masked, p.IsTranslucent, swizzle, tint, glow);
    }

    /// <summary>Which channel holds the metal and which one the roughness, by the ending of the texture's name.</summary>
    static (int Metal, int Rough) Channels(string name, bool swizzle, bool fortnite)
    {
        var end = name[(name.LastIndexOf('_') + 1)..].ToUpperInvariant();
        return end switch
        {
            "MRS" or "MRA" or "MRAO" => (0, 1),
            "MRAE" => (0, 2),
            "ORM" or "ARM" => (2, 1),
            _ => fortnite && !swizzle ? (1, 2) : (2, 1),
        };
    }

    // ────────────────────────────────────────────────────────────── export ──
    public static JsonObject Run(Game g, string id, string folder)
    {
        var (skinned, parts) = Compose.Parts(g, id);
        Directory.CreateDirectory(folder);
        var missing = new List<string>();
        return skinned ? Character(g, parts, folder, missing) : Object(g, parts, folder, missing);
    }

    static JsonObject Answer(IEnumerable<string> files, List<string> missing) => new()
    {
        ["file"] = files.First(), ["parts"] = new JsonArray(files.Skip(1).Select(x => (JsonNode) x).ToArray()), ["missing"] = new JsonArray(missing.Distinct().Select(x => (JsonNode) x).ToArray()),
    };

    static UMaterialInterface? Material(Game g, Part part, MeshMaterialDto[] own, int slot)
    {
        if (slot < part.Materials.Count && part.Materials[slot].Length > 0 && g.Files.SafeLoadPackageObject<UMaterialInterface>(part.Materials[slot]) is { } other) return other;
        return slot < own.Length && own[slot].Material is { IsNull: false } m && m.TryLoad<UMaterialInterface>(out var mine) ? mine : null;
    }

    /// <summary>A character keeps its bones: one .uemodel per part, with the textures and one .mat per material beside them.</summary>
    static JsonObject Character(Game g, List<Part> parts, string folder, List<string> missing)
    {
        var files = new List<string>();
        var saved = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var part in parts)
        {
            if (g.Files.SafeLoadPackageObject(part.Mesh) is not USkeletalMesh mesh) { missing.Add(part.Mesh); continue; }
            var target = Path.Combine(folder, mesh.Name + ".uemodel");
            for (var n = 2; files.Contains(target, StringComparer.OrdinalIgnoreCase); n++) target = Path.Combine(folder, mesh.Name + "_" + n + ".uemodel");      // the body and the face may have the same name
            var own = mesh.SkeletalMaterials.Select(x => new MeshMaterialDto(x)).ToArray();
            using (var dto = new SkeletalMeshDto(mesh, Options))
            {
                if (dto.LODs.Count == 0) { missing.Add(part.Mesh); continue; }
                Model.Save(target, mesh, dto, i => Outline(g, Material(g, part, own, i)));
            }
            files.Add(target);
            for (var i = 0; i < own.Length; i++)
            {
                if (Material(g, part, own, i) is not { } m) continue;
                var look = Textures(m);
                var text = new StringBuilder();
                void Line(string key, UTexture? t)
                {
                    if (t == null) return;
                    if (saved.Add(t.Name)) { using var b = Bitmap(t, MaxTexture); if (b == null) return; using var d = Quick(b); File.WriteAllBytes(Path.Combine(folder, t.Name + ".png"), d.ToArray()); }
                    text.Append(key).Append('=').Append(t.Name).Append('\n');
                }
                Line("Diffuse", look.Color);
                Line("Normal", look.Normal);
                Line("Other[0]", look.Mask);
                Line("Emissive", look.Light);
                text.Append("Cut=").Append(look.Cut ? 1 : 0).Append("\nGlass=").Append(look.Glass ? 1 : 0).Append("\nSwizzle=").Append(look.Swizzle ? 1 : 0).Append('\n');
                File.WriteAllText(Path.Combine(folder, own[i].Name + ".mat"), text.ToString());
            }
        }
        if (files.Count == 0) throw new PortingException("empty", "This item has no visible model.");
        return Answer(files, missing);
    }

    /// <summary>Everything else becomes one .glb, already put together and with the textures inside.</summary>
    static JsonObject Object(Game g, List<Part> parts, string folder, List<string> missing)
    {
        var glb = new Glb();
        var looks = new Dictionary<string, int>();
        Dictionary<string, FTransform>? bones = null;
        foreach (var part in parts)
        {
            var o = g.Files.SafeLoadPackageObject(part.Mesh);
            var place = FTransform.Identity;
            if (part.Bone.Length > 0 && bones != null)
            {
                var bone = bones.Keys.FirstOrDefault(x => x.Equals(part.Bone, StringComparison.OrdinalIgnoreCase)) ?? bones.Keys.FirstOrDefault(x => x.StartsWith(part.Bone.Split('_')[0], StringComparison.OrdinalIgnoreCase));
                if (bone != null) place = bones[bone];
                // a silencer goes over the barrel of some guns and ahead of the tip of others: the end of both has to meet
                if (part.Bone == "Muzzle" && bones.TryGetValue("Barrel", out var barrel) && o is USkeletalMesh tube && Bones(tube).TryGetValue("Muzzle", out var tip)
                    && MathF.Abs(barrel.Translation.X + tip.Translation.X - place.Translation.X) < 8) place = barrel;
            }
            if (o is USkeletalMesh sk)
            {
                using var dto = new SkeletalMeshDto(sk, Options);
                bones ??= Bones(sk);
                if (dto.LODs.Count > 0) Add(g, glb, looks, part, dto.Materials, dto.LODs[0], place, missing);
            }
            else if (o is UStaticMesh st)
            {
                using var dto = new StaticMeshDto(st, Options);
                bones ??= [];
                if (dto.LODs.Count > 0) Add(g, glb, looks, part, dto.Materials, dto.LODs[0], place, missing);
            }
            else missing.Add(part.Mesh);
        }
        if (glb.Empty) throw new PortingException("empty", "This item has no visible model.");
        var file = Path.Combine(folder, "model.glb");
        glb.Save(file);
        return Answer([file], missing);
    }

    /// <summary>One area of a map: every piece where the game puts it, joined by material. Large areas use the lighter versions the game itself keeps of its heaviest pieces.</summary>
    public static JsonObject Place(Game g, List<Maps.Piece> pieces, string folder, List<string> missing)
    {
        Directory.CreateDirectory(folder);
        var (glb, looks, joined) = (new Glb(), new Dictionary<string, int>(), new SortedDictionary<int, (List<float> Data, List<uint> Index)>());
        MaxTexture = 1024;
        try
        {
            var kinds = pieces.GroupBy(x => x.Mesh.GetPathName()).ToList();
            var ready = new List<(IGrouping<string, Maps.Piece> Group, StaticMeshDto Dto)>();
            foreach (var k in kinds)
                try { var d = new StaticMeshDto(k.First().Mesh, Options); if (d.LODs.Count > 0) ready.Add((k, d)); else d.Dispose(); } catch (Exception e) when (e is not OutOfMemoryException) { missing.Add(k.Key); }
            var level = new int[ready.Count];
            long Cost(int i, int l) => ready[i].Dto.LODs[l].Sections.Sum(x => (long) x.NumFaces) * ready[i].Group.Count();
            var total = Enumerable.Range(0, ready.Count).Sum(i => Cost(i, 0));
            while (total > MostFaces)
            {
                var i = Enumerable.Range(0, ready.Count).Where(x => level[x] + 1 < ready[x].Dto.LODs.Count).OrderByDescending(x => Cost(x, level[x]) - Cost(x, level[x] + 1)).FirstOrDefault(-1);
                if (i < 0 || Cost(i, level[i]) <= Cost(i, level[i] + 1)) break;
                total -= Cost(i, level[i]) - Cost(i, ++level[i]);
            }
            for (var i = 0; i < ready.Count; i++)
                foreach (var x in ready[i].Group) Add(g, glb, looks, new Part("", x.Paint), ready[i].Dto.Materials, ready[i].Dto.LODs[level[i]], x.Place, missing, joined, x.Colors?.ElementAtOrDefault(level[i]));
            foreach (var (_, d) in ready) d.Dispose();
        }
        finally { MaxTexture = 2048; }
        Vector3 min = new(float.MaxValue), max = new(float.MinValue);
        foreach (var (look, (data, index)) in joined)
        {
            for (var i = 0; i < data.Count; i += 8) { var v = new Vector3(data[i], data[i + 1], data[i + 2]); min = Vector3.Min(min, v); max = Vector3.Max(max, v); }
            glb.Mesh(CollectionsMarshal.AsSpan(data), [.. index], look);
        }
        if (glb.Empty) throw new PortingException("empty", "This area has no visible model.");
        var file = Path.Combine(folder, "model.glb");
        glb.Save(file);
        var answer = Answer([file], missing);
        answer["boxes"] = new JsonArray(new JsonArray(new JsonArray(min.X, min.Y, min.Z), new JsonArray(max.X, max.Y, max.Z)));
        answer["pieces"] = pieces.Count;
        answer["faces"] = joined.Values.Sum(x => x.Index.Count / 3);
        return answer;
    }

    internal static Dictionary<string, FTransform> Bones(USkeletalMesh mesh)
    {
        var info = mesh.ReferenceSkeleton.FinalRefBoneInfo;
        var pose = mesh.ReferenceSkeleton.FinalRefBonePose;
        var world = new FTransform[info.Length];
        var result = new Dictionary<string, FTransform>(StringComparer.OrdinalIgnoreCase);
        for (var i = 0; i < info.Length; i++)
        {
            world[i] = info[i].ParentIndex >= 0 ? pose[i] * world[info[i].ParentIndex] : pose[i];
            result[info[i].Name.Text] = world[i];
        }
        return result;
    }

    static void Add<T>(Game g, Glb glb, Dictionary<string, int> looks, Part part, MeshMaterialDto[] own, MeshLodDto<T> lod, FTransform place, List<string> missing, SortedDictionary<int, (List<float> Data, List<uint> Index)>? joined = null, FColor[]? painted = null) where T : struct, IMeshVertex
    {
        var size = place.Scale3D;                             // a stretched or mirrored piece takes its normals along
        static float Over(float v) => MathF.Abs(v) < 1e-6f ? 1 : 1 / v;
        foreach (var section in lod.Sections)
        {
            if (section.NumFaces <= 0) continue;
            var m = Material(g, part, own, section.MaterialIndex);
            var name = m?.Name ?? own.ElementAtOrDefault(section.MaterialIndex).Name ?? "Material";
            var corners = Enumerable.Range((int) section.FirstIndex, (int) section.NumFaces * 3).Select(i => lod.Indices[i]).ToArray();
            // the ground and the walls of a map mix two materials, and the color of each corner says how much of each one
            var colors = painted?.Length == lod.Vertices.Length ? painted : lod.VertexColors is { Length: > 0 } c && c[0].Colors.Length == lod.Vertices.Length ? c[0].Colors : null;
            if (joined != null && colors != null && m != null && Second(m))
            {
                bool Other(int i) => colors[corners[i]].R + colors[corners[i + 1]].R + colors[corners[i + 2]].R < 383;
                var both = Enumerable.Range(0, corners.Length / 3).ToLookup(i => Other(i * 3));
                foreach (var other in new[] { false, true })
                    Fill(m, name + (other ? " B" : ""), both[other].SelectMany(i => new[] { corners[i * 3], corners[i * 3 + 1], corners[i * 3 + 2] }).ToArray(), other);
            }
            else Fill(m, name, corners, false);
        }

        void Fill(UMaterialInterface? m, string name, uint[] corners, bool other)
        {
            if (corners.Length == 0) return;
            if (!looks.TryGetValue(name, out var look)) looks[name] = look = Paint(g, glb, m, name, missing, joined != null, other);
            if (look < 0) return;
            var map = new Dictionary<uint, int>();
            var data = new List<float>();
            var index = new uint[corners.Length];
            double side = 0;
            for (var i = 0; i < index.Length; i++)
            {
                var v = corners[i];
                if (!map.TryGetValue(v, out var at))
                {
                    map[v] = at = map.Count;
                    var x = lod.Vertices[v];
                    var q = place.TransformPosition(x.Position);
                    var n = place.TransformVectorNoScale(new FVector(x.Normal.X * Over(size.X), x.Normal.Y * Over(size.Y), x.Normal.Z * Over(size.Z)));
                    var l = MathF.Sqrt(n.X * n.X + n.Y * n.Y + n.Z * n.Z);
                    if (l < 1e-6f) { n = new FVector(0, 0, 1); l = 1; }
                    data.AddRange([q.X * .01f, q.Z * .01f, q.Y * .01f, n.X / l, n.Z / l, n.Y / l, x.Uv.U, x.Uv.V]);      // centimetres and Z up -> metres and Y up
                }
                index[i] = (uint) at;
            }
            for (var i = 0; i < index.Length; i += 3)
            {
                Vector3 P(uint k, int o) => new(data[(int) k * 8 + o], data[(int) k * 8 + o + 1], data[(int) k * 8 + o + 2]);
                side += Vector3.Dot(Vector3.Cross(P(index[i + 1], 0) - P(index[i], 0), P(index[i + 2], 0) - P(index[i], 0)), P(index[i], 3));
            }
            if (side < 0) for (var i = 0; i < index.Length; i += 3) (index[i + 1], index[i + 2]) = (index[i + 2], index[i + 1]);
            if (joined == null) { glb.Mesh(CollectionsMarshal.AsSpan(data), index, look); return; }
            if (!joined.TryGetValue(look, out var all)) joined[look] = all = ([], []);
            var first = (uint) (all.Data.Count / 8);
            all.Data.AddRange(data);
            all.Index.AddRange(index.Select(i => i + first));
        }
    }

    /// <summary>The drawn ones wear a black shell turned inside out: the game shows only its edge, and anywhere else it covers the whole body.</summary>
    static bool Outline(Game g, UMaterialInterface? m)
    {
        if (g.Key != "fortnite") return false;
        for (var (x, turn) = (m, 0); x != null && turn < 6; turn++)
        {
            if (x.Name.Contains("Outline", StringComparison.OrdinalIgnoreCase)) return true;
            x = x is UMaterialInstanceConstant { Parent: { IsNull: false } up } && up.TryLoad<UMaterialInterface>(out var above) ? above : null;
        }
        return false;
    }

    static bool Second(UMaterialInterface m) => Layer(m, true).Color != null;

    /// <summary>The first or the second of the two materials that a wall or a ground mixes, and the color the map gives it.</summary>
    static (UTexture? Color, UTexture? Normal, UTexture? Mask, Vector3 Tint) Layer(UMaterialInterface m, bool other)
    {
        UTexture? Picture(string name)
        {
            for (var x = m as UMaterialInstanceConstant; x != null; x = Above(x))
                foreach (var v in x.TextureParameterValues)
                    if (v.Name.Equals(name, StringComparison.OrdinalIgnoreCase) && v.ParameterValue is { IsNull: false } i && i.TryLoad<UTexture>(out var t)) return t;
            return null;
        }
        Vector3? Tone(string name)
        {
            for (var x = m as UMaterialInstanceConstant; x != null; x = Above(x))
                foreach (var v in x.VectorParameterValues)
                    if (v.Name.Equals(name, StringComparison.OrdinalIgnoreCase) && v.ParameterValue is { } c) return new Vector3(c.R, c.G, c.B);
            return null;
        }
        var end = other ? "B" : "A";
        var color = Picture("Diffuse " + end);
        return (color, Picture("Texture " + end + " Normal"), Picture("MRA " + end), (color != null || other ? Tone("Layer " + end + " Tint") : Tone("DiffuseColor") ?? Tone("Color mult")) ?? Vector3.One);
    }

    static int Paint(Game g, Glb glb, UMaterialInterface? m, string name, List<string> missing, bool area = false, bool other = false)
    {
        if (System.Text.RegularExpressions.Regex.IsMatch(name, "worldgridmaterial|hidden_?geo|invisible|collision", System.Text.RegularExpressions.RegexOptions.IgnoreCase) || Outline(g, m)) return -1;
        if (m == null) { missing.Add(name); return glb.Material(name, null, null, null, null, new Vector4(.6f, .6f, .62f, 1), Vector3.Zero, "OPAQUE"); }
        var look = Textures(m);
        var tint = Vector3.One;
        if (area)
        {
            var l = Layer(m, other);
            tint = l.Tint;
            if (l.Color != null) look = look with { Color = l.Color, Normal = l.Normal ?? (other ? null : look.Normal), Mask = l.Mask ?? (other ? null : look.Mask) };
        }
        var tones = new byte[3][];
        for (var k = 0; k < 3; k++)
            tones[k] = Enumerable.Range(0, 256).Select(v => (byte) Math.Clamp(MathF.Pow(MathF.Pow(v / 255f, 2.2f) * MathF.Max(0, k == 0 ? tint.X : k == 1 ? tint.Y : tint.Z), 1 / 2.2f) * 255 + .5f, 0, 255)).ToArray();
        byte[]? Png(UTexture? t, Func<byte, byte, byte, byte, (byte, byte, byte, byte)>? each)
        {
            if (t == null) return null;
            using var b = Bitmap(t, MaxTexture);
            if (b == null) return null;
            if (t == look.Color) Regions(m, b);
            if (each != null)
            {
                var s = b.GetPixelSpan();
                var w = MemoryMarshal.CreateSpan(ref MemoryMarshal.GetReference(s), s.Length);
                for (var i = 0; i + 3 < w.Length; i += 4) (w[i], w[i + 1], w[i + 2], w[i + 3]) = each(w[i], w[i + 1], w[i + 2], w[i + 3]);
            }
            using var d = Quick(b);
            return d.ToArray();
        }
        var cut = look.Cut || look.Glass;
        var (metal, rough) = Channels(look.Mask?.Name ?? "", look.Swizzle, g.Key == "fortnite");
        byte Pick(int c, byte r, byte gg, byte bb) => c == 0 ? r : c == 1 ? gg : bb;
        return glb.Material(name,
            Png(look.Color, (r, gg, b, a) => tint == Vector3.One ? (r, gg, b, cut ? a : (byte) 255) : (tones[0][r], tones[1][gg], tones[2][b], cut ? a : (byte) 255)),
            Png(look.Normal, (r, gg, _, _) => (r, (byte) (255 - gg), Up(r, gg), 255)),
            Png(look.Mask, (r, gg, b, _) => (255, Pick(rough, r, gg, b), Pick(metal, r, gg, b), 255)),
            g.Key == "fortnite" ? Png(look.Light, (r, gg, b, _) => (r, gg, b, 255)) : null,
            look.Color == null ? look.Tint : Vector4.One, look.Light != null && g.Key == "fortnite" ? Vector3.One : Vector3.Zero, look.Glass ? "BLEND" : look.Cut ? "MASK" : "OPAQUE");
    }

    /// <summary>Some skins keep only a map of regions (pure red, green, blue and black) and the paint of each one apart: a colour or a gradient.</summary>
    static void Regions(UMaterialInterface m, SKBitmap map)
    {
        Vector3? Tone(string name)
        {
            for (var x = m as UMaterialInstanceConstant; x != null; x = Above(x))
                foreach (var v in x.VectorParameterValues)
                    if (v.Name.Equals(name, StringComparison.OrdinalIgnoreCase) && v.ParameterValue is { } c) return new Vector3(c.R, c.G, c.B);
            return null;
        }
        UTexture? Ramp(string name)
        {
            for (var x = m as UMaterialInstanceConstant; x != null; x = Above(x))
                foreach (var v in x.TextureParameterValues)
                    if (v.Name.Equals(name, StringComparison.OrdinalIgnoreCase) && v.ParameterValue is { IsNull: false } i && i.TryLoad<UTexture>(out var r)) return r;
            return null;
        }
        var tones = new[] { Tone("Red Color"), Tone("Green Color"), Tone("Blue Color") };
        var gray = Ramp("Grayscale Gradient");
        var ramps = gray == null ? [null, null, null] : new[] { Ramp("Gradient Red Mask"), Ramp("Gradient Green Mask"), Ramp("Gradient Blue Mask") };
        if (tones.All(x => x == null) && ramps.All(x => x == null)) return;
        var s = map.GetPixelSpan();
        var w = MemoryMarshal.CreateSpan(ref MemoryMarshal.GetReference(s), s.Length);
        int seen = 0, pure = 0, lit = 0;
        for (var i = 0; i + 3 < w.Length; i += 4 * 97)
        {
            int high = Math.Max(w[i], Math.Max(w[i + 1], w[i + 2])), low = Math.Min(w[i], Math.Min(w[i + 1], w[i + 2])), mid = w[i] + w[i + 1] + w[i + 2] - high - low;
            seen++;
            if (high > 200 && mid < 60) { pure++; lit++; } else if (high < 24) pure++;
        }
        if (ramps.All(x => x == null) && (pure < seen * .8 || lit < seen * .1)) return;      // an ordinary picture
        using var place = gray == null ? null : Bitmap(gray, MaxTexture);
        var rows = new SKColor[3][];
        for (var k = 0; k < 3; k++)
        {
            using var r = ramps[k] == null ? null : Bitmap(ramps[k]!, 256);
            if (r != null && place != null) rows[k] = Enumerable.Range(0, 256).Select(x => r.GetPixel(x * (r.Width - 1) / 255, r.Height / 2)).ToArray();
        }
        static float Line(byte v) => v <= 10 ? v / 255f / 12.92f : MathF.Pow((v / 255f + .055f) / 1.055f, 2.4f);
        static byte Curve(float v) => (byte) Math.Clamp((v <= .0031308f ? v * 12.92f : 1.055f * MathF.Pow(v, 1 / 2.4f) - .055f) * 255 + .5f, 0, 255);
        var line = Enumerable.Range(0, 256).Select(x => Line((byte) x)).ToArray();
        var ground = Tone("Base Color") ?? Vector3.Zero;
        var spots = place == null ? default : place.GetPixelSpan();
        for (int y = 0, i = 0; y < map.Height; y++)
            for (var x = 0; x < map.Width; x++, i += 4)
            {
                var at = place == null ? 0 : spots[(y * place.Height / map.Height * place.Width + x * place.Width / map.Width) * 4];
                var sum = Vector3.Zero;
                var left = 1f;
                for (var k = 0; k < 3; k++)
                {
                    var share = line[w[i + k]];
                    if (share <= 0) continue;
                    left -= share;
                    var c = rows[k] is { } row ? new Vector3(line[row[at].Red], line[row[at].Green], line[row[at].Blue]) : tones[k] ?? Vector3.One;
                    sum += share * c;
                }
                sum += MathF.Max(0, left) * ground;
                (w[i], w[i + 1], w[i + 2]) = (Curve(sum.X), Curve(sum.Y), Curve(sum.Z));
            }
    }

    static UMaterialInstanceConstant? Above(UMaterialInstanceConstant x) => x.Parent is { IsNull: false } up && up.TryLoad<UMaterialInstanceConstant>(out var above) ? above : null;

    /// <summary>Two-channel normal maps come without the third one.</summary>
    static byte Up(byte r, byte g)
    {
        float x = r / 127.5f - 1, y = g / 127.5f - 1;
        return (byte) Math.Clamp((MathF.Sqrt(MathF.Max(0, 1 - x * x - y * y)) + 1) * 127.5f, 0, 255);
    }
}

/// <summary>Writes a .glb (glTF 2.0) with everything inside.</summary>
public sealed class Glb
{
    readonly MemoryStream _bin = new();
    readonly JsonArray _views = [], _access = [], _prims = [], _materials = [], _images = [], _textures = [];
    public bool Empty => _prims.Count == 0;

    int View(ReadOnlySpan<byte> data, int? target)
    {
        while (_bin.Length % 4 != 0) _bin.WriteByte(0);
        var v = new JsonObject { ["buffer"] = 0, ["byteOffset"] = _bin.Length, ["byteLength"] = data.Length };
        if (target is { } t) v["target"] = t;
        _bin.Write(data);
        _views.Add((JsonNode) v);
        return _views.Count - 1;
    }

    int? Image(byte[]? png)
    {
        if (png == null) return null;
        _images.Add((JsonNode) new JsonObject { ["bufferView"] = View(png, null), ["mimeType"] = "image/png" });
        _textures.Add((JsonNode) new JsonObject { ["source"] = _images.Count - 1 });
        return _textures.Count - 1;
    }

    public int Material(string name, byte[]? color, byte[]? normal, byte[]? mask, byte[]? light, Vector4 tint, Vector3 glow, string alpha)
    {
        var pbr = new JsonObject { ["baseColorFactor"] = new JsonArray(tint.X, tint.Y, tint.Z, tint.W), ["metallicFactor"] = mask != null ? 1 : 0, ["roughnessFactor"] = mask != null ? 1 : .55 };
        if (Image(color) is { } c) pbr["baseColorTexture"] = new JsonObject { ["index"] = c };
        if (Image(mask) is { } k) pbr["metallicRoughnessTexture"] = new JsonObject { ["index"] = k };
        var m = new JsonObject { ["name"] = name, ["pbrMetallicRoughness"] = pbr, ["alphaMode"] = alpha };
        if (alpha == "MASK") m["alphaCutoff"] = .33;
        if (alpha != "OPAQUE") m["doubleSided"] = true;
        if (Image(normal) is { } n) m["normalTexture"] = new JsonObject { ["index"] = n };
        if (Image(light) is { } l) { m["emissiveTexture"] = new JsonObject { ["index"] = l }; m["emissiveFactor"] = new JsonArray(glow.X, glow.Y, glow.Z); }
        _materials.Add((JsonNode) m);
        return _materials.Count - 1;
    }

    public void Mesh(ReadOnlySpan<float> data, uint[] index, int material)
    {
        var n = data.Length / 8;
        float[] a = new float[n * 3], b = new float[n * 3], u = new float[n * 2];
        Vector3 min = new(float.MaxValue), max = new(float.MinValue);
        for (var i = 0; i < n; i++)
        {
            for (var k = 0; k < 3; k++) { a[i * 3 + k] = data[i * 8 + k]; b[i * 3 + k] = data[i * 8 + 3 + k]; }
            u[i * 2] = data[i * 8 + 6]; u[i * 2 + 1] = data[i * 8 + 7];
            var p = new Vector3(a[i * 3], a[i * 3 + 1], a[i * 3 + 2]);
            min = Vector3.Min(min, p); max = Vector3.Max(max, p);
        }
        int Accessor(int view, int type, int count, string kind, bool box)
        {
            var x = new JsonObject { ["bufferView"] = view, ["componentType"] = type, ["count"] = count, ["type"] = kind };
            if (box) { x["min"] = new JsonArray(min.X, min.Y, min.Z); x["max"] = new JsonArray(max.X, max.Y, max.Z); }
            _access.Add((JsonNode) x);
            return _access.Count - 1;
        }
        _prims.Add((JsonNode) new JsonObject
        {
            ["attributes"] = new JsonObject
            {
                ["POSITION"] = Accessor(View(MemoryMarshal.AsBytes<float>(a), 34962), 5126, n, "VEC3", true),
                ["NORMAL"] = Accessor(View(MemoryMarshal.AsBytes<float>(b), 34962), 5126, n, "VEC3", false),
                ["TEXCOORD_0"] = Accessor(View(MemoryMarshal.AsBytes<float>(u), 34962), 5126, n, "VEC2", false),
            },
            ["indices"] = Accessor(View(MemoryMarshal.AsBytes<uint>(index), 34963), 5125, index.Length, "SCALAR", false),
            ["material"] = material,
        });
    }

    public void Save(string file)
    {
        while (_bin.Length % 4 != 0) _bin.WriteByte(0);
        var root = new JsonObject
        {
            ["asset"] = new JsonObject { ["version"] = "2.0", ["generator"] = "Hasse Porting" }, ["scene"] = 0, ["scenes"] = new JsonArray(new JsonObject { ["nodes"] = new JsonArray(0) }),
            ["nodes"] = new JsonArray(new JsonObject { ["mesh"] = 0 }), ["meshes"] = new JsonArray(new JsonObject { ["primitives"] = _prims }), ["materials"] = _materials,
            ["accessors"] = _access, ["bufferViews"] = _views, ["buffers"] = new JsonArray(new JsonObject { ["byteLength"] = _bin.Length }),
        };
        if (_images.Count > 0) { root["images"] = _images; root["textures"] = _textures; }
        var json = Encoding.UTF8.GetBytes(root.ToJsonString());
        var pad = (4 - json.Length % 4) % 4;
        using var f = new BinaryWriter(File.Create(file));
        f.Write(0x46546C67u); f.Write(2u); f.Write((uint) (12 + 8 + json.Length + pad + 8 + _bin.Length));
        f.Write((uint) (json.Length + pad)); f.Write(0x4E4F534Au); f.Write(json); for (var i = 0; i < pad; i++) f.Write((byte) ' ');
        f.Write((uint) _bin.Length); f.Write(0x004E4942u); f.Write(_bin.GetBuffer(), 0, (int) _bin.Length);
    }
}
