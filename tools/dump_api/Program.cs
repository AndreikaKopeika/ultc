// Writes ultc/api.json.gz: every method, field and enum the shipped game really has.
//
//   dotnet run --project tools/dump_api -- <MelonLoader/Il2CppAssemblies> ultc/api.json.gz
//
// Interop assemblies also contain wrappers for methods that were stripped from the game.
// A wrapper is real only if its body loads a NativeMethodInfoPtr_* (or, for a field, a
// NativeFieldInfoPtr_*), so that is what decides whether a member is listed.
using System.Collections.Immutable;
using System.IO.Compression;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using System.Text.Json;

string[] assemblies =
{
    "Assembly-CSharp", "Il2CppSLZ.Marrow", "Il2CppSLZ.Marrow.VoidLogic.Core", "Il2CppSLZ.Marrow.VoidLogic.Engine",
    "Il2CppUltEvents", "Unity.TextMeshPro", "UnityEngine.UI", "UnityEngine.CoreModule", "UnityEngine.PhysicsModule",
    "UnityEngine.AudioModule", "UnityEngine.AnimationModule", "UnityEngine.ParticleSystemModule", "UnityEngine.VideoModule",
    "UnityEngine.TextRenderingModule", "UnityEngine.UIModule", "UnityEngine.AIModule", "UnityEngine.DirectorModule",
    "UnityEngine.VehiclesModule", "UnityEngine.ClothModule", "Unity.XR.Interaction.Toolkit", "Il2CppNewtonsoft.Json",
};
string[] systemTypes =
{
    "System.Object", "System.String", "System.Single", "System.Int32", "System.Boolean", "System.Convert", "System.Math",
    "System.Type", "System.Array", "System.Enum", "System.DateTime", "System.TimeSpan", "System.Random", "System.StringComparison",
};

var types = new SortedDictionary<string, object>(StringComparer.Ordinal);
foreach (var name in assemblies) Read(name, null);
Read("Il2Cppmscorlib", systemTypes);
Read("Il2CppSystem", new[] { "System.Text.RegularExpressions.Regex" });
using (var gz = new GZipStream(File.Create(args[1]), CompressionLevel.SmallestSize))
    JsonSerializer.Serialize(gz, types);
Console.WriteLine($"{types.Count} types, {new FileInfo(args[1]).Length / 1024} KB");

void Read(string assembly, string[] only)
{
    using var pe = new PEReader(File.OpenRead(Path.Combine(args[0], assembly + ".dll")));
    var md = pe.GetMetadataReader();
    var names = new Names();
    foreach (var handle in md.TypeDefinitions)
    {
        var type = md.GetTypeDefinition(handle);
        var full = names.GetTypeFromDefinition(md, handle, 0);
        if (full.Contains('<') || full.Contains('`') || full.Contains("__") || type.GetGenericParameters().Count > 0) continue;
        if (only != null && !only.Contains(full)) continue;

        var entry = new SortedDictionary<string, object>(StringComparer.Ordinal) { ["asm"] = Names.Assembly(assembly) };
        var baseName = type.BaseType.IsNil ? "" : names.Handle(md, type.BaseType);
        if (baseName == "System.Enum")
        {
            var values = new SortedDictionary<string, object>(StringComparer.Ordinal);
            foreach (var fh in type.GetFields())
            {
                var field = md.GetFieldDefinition(fh);
                if (field.GetDefaultValue().IsNil) continue;
                var constant = md.GetConstant(field.GetDefaultValue());
                values[md.GetString(field.Name)] = md.GetBlobReader(constant.Value).ReadConstant(constant.TypeCode);
            }
            entry["enum"] = values;
            types[full] = entry;
            continue;
        }

        var methods = new SortedDictionary<string, List<string>>(StringComparer.Ordinal);
        var statics = new SortedDictionary<string, List<string>>(StringComparer.Ordinal);
        var fields = new SortedDictionary<string, string>(StringComparer.Ordinal);
        var unbindable = new SortedSet<string>(StringComparer.Ordinal);      // generic, ref or pointer signatures
        foreach (var mh in type.GetMethods())
        {
            var method = md.GetMethodDefinition(mh);
            var name = md.GetString(method.Name);
            if (name[0] == '.' || method.RelativeVirtualAddress == 0) continue;
            if (method.GetGenericParameters().Count > 0) { unbindable.Add(name); continue; }
            var source = NativePointer(md, pe.GetMethodBody(method.RelativeVirtualAddress).GetILBytes());
            if (source == null) continue;
            var sig = method.DecodeSignature(names, null);
            if (sig.ParameterTypes.Add(sig.ReturnType).Any(t => t.Contains('&') || t.Contains('*') || t.Contains('<') || t.Contains('?')))
            {
                unbindable.Add(name);
                continue;
            }
            if (source == "field")
            {
                if (name.StartsWith("get_") && sig.ParameterTypes.Length == 0) fields[name[4..]] = sig.ReturnType;
                continue;
            }
            var table = (method.Attributes & MethodAttributes.Static) != 0 ? statics : methods;
            if (!table.TryGetValue(name, out var overloads)) table[name] = overloads = new List<string>();
            overloads.Add(string.Join("|", sig.ParameterTypes.Insert(0, sig.ReturnType)));
        }
        if (methods.Count + statics.Count + fields.Count == 0 && baseName is "System.Object" or "System.ValueType" or "") continue;
        if (baseName != "" && !baseName.StartsWith("Il2CppInterop")) entry["base"] = baseName;
        if (methods.Count > 0) entry["methods"] = methods;
        if (statics.Count > 0) entry["statics"] = statics;
        if (fields.Count > 0) entry["fields"] = fields;
        unbindable.ExceptWith(methods.Keys);
        unbindable.ExceptWith(statics.Keys);
        if (unbindable.Count > 0) entry["unbindable"] = unbindable;
        types.TryAdd(full, entry);
    }
}

static string NativePointer(MetadataReader md, byte[] il)
{
    for (int i = 0; i + 4 < il.Length; i++)
    {
        if (il[i] != 0x7E) continue;                              // ldsfld <token>
        int token = BitConverter.ToInt32(il, i + 1), row = token & 0xFFFFFF;
        string field;
        if (token >> 24 == 0x0A && row <= md.GetTableRowCount(TableIndex.MemberRef))
            field = md.GetString(md.GetMemberReference(MetadataTokens.MemberReferenceHandle(row)).Name);
        else if (token >> 24 == 0x04 && row <= md.GetTableRowCount(TableIndex.Field))
            field = md.GetString(md.GetFieldDefinition(MetadataTokens.FieldDefinitionHandle(row)).Name);
        else continue;
        if (field.StartsWith("NativeMethodInfoPtr_")) return "method";
        if (field.StartsWith("NativeFieldInfoPtr_")) return "field";
    }
    return null;
}

/// Decodes signatures into the names the types have inside the game.
class Names : ISignatureTypeProvider<string, object>
{
    public static string Assembly(string name) =>
        name.StartsWith("Il2Cpp") ? name[6..] : name;

    static string Clean(string ns, string name)
    {
        if (ns == "Il2Cpp") ns = "";
        else if (ns.StartsWith("Il2Cpp") && !ns.StartsWith("Il2CppInterop")) ns = ns[6..];
        return ns == "" ? name : ns + "." + name;
    }

    public string Handle(MetadataReader md, EntityHandle h) => h.Kind switch
    {
        HandleKind.TypeDefinition => GetTypeFromDefinition(md, (TypeDefinitionHandle)h, 0),
        HandleKind.TypeReference => GetTypeFromReference(md, (TypeReferenceHandle)h, 0),
        HandleKind.TypeSpecification => md.GetTypeSpecification((TypeSpecificationHandle)h).DecodeSignature(this, null),
        _ => "?",
    };

    public string GetTypeFromDefinition(MetadataReader md, TypeDefinitionHandle h, byte kind)
    {
        var t = md.GetTypeDefinition(h);
        if (!t.GetDeclaringType().IsNil)
            return GetTypeFromDefinition(md, t.GetDeclaringType(), 0) + "+" + md.GetString(t.Name);
        return Clean(md.GetString(t.Namespace), md.GetString(t.Name));
    }

    public string GetTypeFromReference(MetadataReader md, TypeReferenceHandle h, byte kind)
    {
        var t = md.GetTypeReference(h);
        if (t.ResolutionScope.Kind == HandleKind.TypeReference)
            return GetTypeFromReference(md, (TypeReferenceHandle)t.ResolutionScope, 0) + "+" + md.GetString(t.Name);
        return Clean(md.GetString(t.Namespace), md.GetString(t.Name));
    }

    public string GetPrimitiveType(PrimitiveTypeCode c) => "System." + c;
    public string GetGenericInstantiation(string type, ImmutableArray<string> a) =>
        type.EndsWith("Il2CppReferenceArray`1") || type.EndsWith("Il2CppStructArray`1") ? a[0] + "[]" : type + "<" + string.Join(",", a) + ">";
    public string GetSZArrayType(string t) => t + "[]";
    public string GetArrayType(string t, ArrayShape s) => t + "?";
    public string GetByReferenceType(string t) => t + "&";
    public string GetPointerType(string t) => t + "*";
    public string GetFunctionPointerType(MethodSignature<string> s) => "?";
    public string GetGenericMethodParameter(object c, int i) => "?";
    public string GetGenericTypeParameter(object c, int i) => "?";
    public string GetModifiedType(string m, string t, bool r) => t;
    public string GetPinnedType(string t) => t;
    public string GetTypeFromSpecification(MetadataReader r, object c, TypeSpecificationHandle h, byte k) => "?";
}
