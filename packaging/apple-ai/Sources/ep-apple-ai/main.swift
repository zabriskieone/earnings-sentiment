// ep-apple-ai: the EarningsPulse engine's bridge to Apple's on-device model.
//
//   ep-apple-ai --check          -> {"available": true} or {"available": false, "reason": "..."}
//   ep-apple-ai < request.json   -> {"text": "..."} or {"error": "..."}
//
// request.json: {"instructions": "...", "prompt": "...", "maxTokens": 900}
// Nothing leaves the Mac: the model runs on device.
import Foundation
import FoundationModels

struct Request: Decodable {
    let instructions: String
    let prompt: String
    let maxTokens: Int?
}

func emit(_ object: [String: Any]) {
    if let data = try? JSONSerialization.data(withJSONObject: object) {
        FileHandle.standardOutput.write(data)
    }
}

let model = SystemLanguageModel.default

if CommandLine.arguments.contains("--check") {
    switch model.availability {
    case .available:
        emit(["available": true])
    case .unavailable(let reason):
        emit(["available": false, "reason": String(describing: reason)])
    @unknown default:
        emit(["available": false, "reason": "unknown"])
    }
    exit(0)
}

do {
    let input = FileHandle.standardInput.readDataToEndOfFile()
    let request = try JSONDecoder().decode(Request.self, from: input)
    guard case .available = model.availability else {
        emit(["error": "unavailable"])
        exit(2)
    }
    let session = LanguageModelSession(model: model, instructions: request.instructions)
    let options = GenerationOptions(temperature: 0.2, maximumResponseTokens: request.maxTokens ?? 900)
    let response = try await session.respond(to: request.prompt, options: options)
    emit(["text": response.content])
} catch {
    emit(["error": String(describing: error)])
    exit(1)
}
