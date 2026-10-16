using System.Text.Json;
using TuteClass.Application.Services.Assignments.Helpers;
using TuteClass.Application.Services.Assignments.Models.AiContracts;

var folder = Path.GetFullPath(args[0]);
var json = StemVisualContract.JsonOptions;
var request = JsonSerializer.Deserialize<VisualGenerateRequest>(File.ReadAllBytes(Path.Combine(folder, "request.json")), json)!;
var evt = JsonSerializer.Deserialize<VisualCompletedEvent>(File.ReadAllBytes(Path.Combine(folder, "event.json")), json)!;
void Assert(bool ok, string message) { if (!ok) throw new Exception(message); }
Assert(evt.SchemaVersion == 2 && evt.OperationId == request.OperationId && evt.QuestionId == request.QuestionId
    && evt.QuestionVersion == request.QuestionVersion && evt.VisualId == request.VisualId
    && evt.VisualVersion == request.VisualVersion && evt.QuestionSnapshotHash == request.QuestionSnapshotHash
    && evt.SnapshotHashProfile == StemSnapshotProfile.Id, "Wire binding mismatch");
byte[] Read(VisualArtifactRef reference) {
    var bytes = File.ReadAllBytes(Path.Combine(folder, "objects", reference.ObjectKey.Replace('/', Path.DirectorySeparatorChar)));
    Assert(reference.StorageProfileId == "stem-private-v1" && reference.SizeBytes == bytes.LongLength
        && reference.ChecksumSha256 == StemSnapshotProfile.Hash(bytes), "Artifact profile/bytes mismatch");
    return bytes;
}
var manifest = evt.Manifest;
using var stored = JsonDocument.Parse(Read(evt.ManifestRef!));
Assert(StemSnapshotProfile.CanonicalBytes(manifest).SequenceEqual(StemSnapshotProfile.CanonicalBytes(stored.RootElement)), "Stored manifest mismatch");
using var snapshot = JsonDocument.Parse(Read(request.SnapshotArtifactRef!));
var payload = System.Text.Json.Nodes.JsonNode.Parse(snapshot.RootElement.GetRawText())!.AsObject();
payload.Remove("snapshotHash");
Assert(StemSnapshotProfile.CanonicalHash(JsonSerializer.SerializeToElement(payload)) == request.QuestionSnapshotHash, "Snapshot hash differs in C#");
foreach (var name in new[] { "snapshotRef", "problemRef", "requirementRef", "specRef", "reportRef", "auditRef", "sourceRenderRef", "outputRef" }) {
    var reference = manifest.GetProperty(name).Deserialize<VisualArtifactRef>(json)!;
    var bytes = Read(reference);
    if (name is "problemRef" or "requirementRef" or "specRef") {
        using var value = JsonDocument.Parse(bytes);
        Assert(StemSnapshotProfile.CanonicalHash(value.RootElement) == manifest.GetProperty(name[..^3] + "Hash").GetString(), "Canonical artifact mismatch");
    }
    if (name == "outputRef") Assert(reference.MimeType == "image/svg+xml" && reference.ChecksumSha256 == manifest.GetProperty("outputHash").GetString(), "Wrong output");
    if (name == "sourceRenderRef") Assert(reference.MimeType == "application/x-tex" && bytes.Length > 0, "Wrong source audit artifact");
}
Assert(manifest.GetProperty("templateId").GetString() == "right_triangle_two_legs_hypotenuse_v1"
    && manifest.GetProperty("templateVersion").GetString() == "1" && manifest.GetProperty("schemaVersion").GetInt32() == 2, "Template/schema mismatch");
var reports = manifest.GetProperty("verificationReports").EnumerateArray().ToArray();
Assert(reports.Length == 3 && reports.Select(r => r.GetProperty("gateId").GetString()).Distinct().Count() == 3, "Gate inventory mismatch");
foreach (var report in reports) Assert(report.GetProperty("passed").GetBoolean()
    && report.GetProperty("operationId").GetGuid() == request.OperationId
    && report.GetProperty("questionId").GetGuid() == request.QuestionId
    && report.GetProperty("questionVersion").GetInt32() == request.QuestionVersion
    && report.GetProperty("visualId").GetGuid() == request.VisualId
    && report.GetProperty("visualVersion").GetInt32() == request.VisualVersion
    && report.GetProperty("questionSnapshotHash").GetString() == request.QuestionSnapshotHash
    && report.GetProperty("ruleCodes").GetArrayLength() > 0, "Report binding mismatch");
using var fixtures = JsonDocument.Parse(File.ReadAllBytes(args[1]));
foreach (var fixture in fixtures.RootElement.EnumerateArray()) {
    Assert(System.Text.Encoding.UTF8.GetString(StemSnapshotProfile.CanonicalBytes(fixture.GetProperty("input"))) == fixture.GetProperty("canonical").GetString(), "Golden canonical mismatch");
    Assert(StemSnapshotProfile.CanonicalHash(fixture.GetProperty("input")) == fixture.GetProperty("sha256").GetString(), "Golden hash mismatch");
}
Console.WriteLine("PASS: actual Backend v2 DTOs, C# profile/golden vectors, manifest and all persisted artifact checksums");
