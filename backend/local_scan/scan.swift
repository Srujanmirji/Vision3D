// Vision3D Scan mode: Apple Object Capture (RealityKit PhotogrammetrySession), free on Apple-silicon Macs.
// Usage: vision3d-scan <photo folder> <output folder> [reduced|medium]
// Writes an OBJ with textures into the output folder. One JSON line per event on stdout.
import Foundation
import RealityKit

func emit(_ fields: [String: Any]) {
    if let data = try? JSONSerialization.data(withJSONObject: fields), let line = String(data: data, encoding: .utf8) {
        print(line)
        fflush(stdout)
    }
}

let arguments = CommandLine.arguments
guard arguments.count >= 3 else {
    emit(["error": "usage"])
    exit(2)
}
guard PhotogrammetrySession.isSupported else {
    emit(["error": "unsupported"])
    exit(3)
}
let input = URL(fileURLWithPath: arguments[1], isDirectory: true)
let output = URL(fileURLWithPath: arguments[2], isDirectory: true)
let detail: PhotogrammetrySession.Request.Detail = arguments.count > 3 && arguments[3] == "medium" ? .medium : .reduced

var configuration = PhotogrammetrySession.Configuration()
configuration.featureSensitivity = .high
configuration.sampleOrdering = .unordered
configuration.isObjectMaskingEnabled = true

let session: PhotogrammetrySession
do {
    session = try PhotogrammetrySession(input: input, configuration: configuration)
} catch {
    emit(["error": "input", "detail": "\(error)"])
    exit(4)
}

let finished = DispatchSemaphore(value: 0)
var status: Int32 = 5
Task {
    do {
        for try await message in session.outputs {
            switch message {
            case .requestProgress(_, let fraction):
                emit(["progress": fraction])
            case .requestComplete(_, .modelFile(let url)):
                emit(["ok": true, "output": url.path])
                status = 0
            case .requestError(_, let error):
                emit(["error": "reconstruction", "detail": "\(error)"])
            case .invalidSample(let id, let reason):
                emit(["invalid_sample": id, "reason": reason])
            case .skippedSample(let id):
                emit(["skipped_sample": id])
            case .processingComplete:
                finished.signal()
            default:
                break
            }
        }
    } catch {
        emit(["error": "session", "detail": "\(error)"])
        finished.signal()
    }
}
do {
    try session.process(requests: [.modelFile(url: output, detail: detail)])
} catch {
    emit(["error": "request", "detail": "\(error)"])
    exit(6)
}
finished.wait()
exit(status)
