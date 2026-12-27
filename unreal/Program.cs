// hp-unreal: reads the packages of an installed Unreal Engine game. One JSON message per line on standard input and output.
using System.Text.Json;
using System.Text.Json.Nodes;
using HassePorting;
using Serilog;

Log.Logger = Serilog.Core.Logger.None;
var output = Console.OpenStandardOutput();
var input = new StreamReader(Console.OpenStandardInput(), new System.Text.UTF8Encoding(false));
Console.SetOut(TextWriter.Null);                     // nothing but the protocol goes to standard output
var game = new Game();
while (input.ReadLine() is { } line)
{
    if (string.IsNullOrWhiteSpace(line)) continue;
    JsonNode reply;
    try
    {
        var m = JsonNode.Parse(line)!.AsObject();
        reply = Commands.Run(game, m);
    }
    catch (PortingException ex) { reply = new JsonObject { ["error"] = ex.Code, ["message"] = ex.Message }; }
    catch (Exception ex)
    {
        var e = ex is AggregateException { InnerException: { } inner } ? inner : ex;
        reply = new JsonObject { ["error"] = "internal", ["message"] = e.GetType().Name + ": " + e.Message + "\n" + (Environment.GetEnvironmentVariable("HP_DEBUG") is null ? "" : e.StackTrace) };
    }
    var bytes = JsonSerializer.SerializeToUtf8Bytes(reply, Json.Options);
    output.Write(bytes);
    output.WriteByte((byte)'\n');
    output.Flush();
}

namespace HassePorting
{
    public sealed class PortingException(string code, string message) : Exception(message) { public string Code { get; } = code; }

    public static class Json
    {
        public static readonly JsonSerializerOptions Options = new() { Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping };
    }
}
