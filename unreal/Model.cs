using System.Text;
using CUE4Parse.UE4.Assets.Exports.SkeletalMesh;
using CUE4Parse_Conversion.Dto;

namespace HassePorting;

/// <summary>Writes a skinned mesh as .uemodel, version 7: mesh, materials, bones and weights.</summary>
public static class Model
{
    static void Text(BinaryWriter w, string s) { var b = Encoding.UTF8.GetBytes(s); w.Write(b.Length); w.Write(b); }

    static void Block(BinaryWriter w, string name, int count, Action<BinaryWriter> fill)
    {
        using var m = new MemoryStream();
        using (var inner = new BinaryWriter(m, Encoding.UTF8, true)) fill(inner);
        Text(w, name); w.Write(count); w.Write((int) m.Length); w.Write(m.GetBuffer(), 0, (int) m.Length);
    }

    public static void Save(string file, USkeletalMesh mesh, SkeletalMeshDto dto, Func<int, bool> hidden)
    {
        var lod = dto.LODs[0];
        var sections = lod.Sections.Where(s => !hidden(s.MaterialIndex)).ToArray();
        if (sections.Length == 0) sections = lod.Sections.ToArray();
        var indices = sections.SelectMany(s => lod.Indices.Skip((int) s.FirstIndex).Take((int) s.NumFaces * 3)).ToArray();
        using var w = new BinaryWriter(File.Create(file));
        w.Write(Encoding.ASCII.GetBytes("UEFORMAT"));
        Text(w, "UEMODEL"); w.Write((byte) 7); Text(w, mesh.Name); Text(w, mesh.GetPathName()); w.Write((byte) 0);
        Block(w, "LODS", 1, b =>
        {
            Text(b, "LOD0");
            using var m = new MemoryStream();
            using (var l = new BinaryWriter(m, Encoding.UTF8, true))
            {
                var v = lod.Vertices;
                Block(l, "VERTICES", v.Length, x => { foreach (var k in v) { x.Write(k.Position.X); x.Write(-k.Position.Y); x.Write(k.Position.Z); } });
                Block(l, "NORMALS", v.Length, x =>
                {
                    foreach (var k in v)
                    {
                        var s = MathF.Sqrt(k.Normal.X * k.Normal.X + k.Normal.Y * k.Normal.Y + k.Normal.Z * k.Normal.Z) is var n && n > 1e-6f ? 1 / n : 0;
                        x.Write(k.Normal.W); x.Write(k.Normal.X * s); x.Write(-k.Normal.Y * s); x.Write(k.Normal.Z * s);
                    }
                });
                Block(l, "TEXCOORDS", 1, x => { x.Write(v.Length); foreach (var k in v) { x.Write(k.Uv.U); x.Write(k.Uv.V); } });
                Block(l, "INDICES", indices.Length, x => { foreach (var i in indices) x.Write(i); });
                Block(l, "MATERIALS", sections.Length, x =>
                {
                    var first = 0;
                    foreach (var s in sections) { Text(x, dto.Materials.ElementAtOrDefault(s.MaterialIndex).Name ?? "Material"); Text(x, ""); x.Write(first); x.Write(s.NumFaces); first += (int) s.NumFaces * 3; }
                });
                Block(l, "WEIGHTS", v.Sum(k => k.Influences.Length), x =>
                {
                    for (var i = 0; i < v.Length; i++) foreach (var k in v[i].Influences) { x.Write((short) k.Bone); x.Write(i); x.Write(k.Weight); }
                });
            }
            b.Write((int) m.Length); b.Write(m.GetBuffer(), 0, (int) m.Length);
        });
        Block(w, "SKELETON", 1, b =>
        {
            var info = mesh.ReferenceSkeleton.FinalRefBoneInfo;
            var pose = mesh.ReferenceSkeleton.FinalRefBonePose;
            Block(b, "BONES", info.Length, x =>
            {
                for (var i = 0; i < info.Length; i++)
                {
                    var (t, r) = (pose[i].Translation, pose[i].Rotation);
                    Text(x, info[i].Name.Text); x.Write(info[i].ParentIndex);
                    x.Write(t.X); x.Write(-t.Y); x.Write(t.Z); x.Write(r.X); x.Write(-r.Y); x.Write(r.Z); x.Write(-r.W);
                }
            });
        });
    }
}
