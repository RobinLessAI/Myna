// mitschrift-systemaudio – nimmt den Computer-Ton (Systemaudio) auf dem Mac auf.
//
// Nutzt ScreenCaptureKit (ab macOS 13). Gibt den Ton als 32-Bit-Float, mono, 16 kHz
// fortlaufend auf stdout aus. Statusmeldungen gehen auf stderr ("READY" / "ERROR: …").
// Beendet sich, wenn stdin geschlossen wird oder SIGTERM kommt.
//
// Wird beim Bauen der Mac-Version automatisch kompiliert (siehe .github/workflows/build.yml):
//   swiftc -O -target arm64-apple-macos13.0 -o build/mitschrift-systemaudio main.swift

import AVFoundation
import CoreMedia
import Foundation
import ScreenCaptureKit

let stdout = FileHandle.standardOutput
let stderr = FileHandle.standardError

func log(_ s: String) {
    stderr.write((s + "\n").data(using: .utf8)!)
}

final class Capture: NSObject, SCStreamOutput, SCStreamDelegate {
    private var stream: SCStream?
    private let audioQueue = DispatchQueue(label: "mitschrift.audio")
    private let screenQueue = DispatchQueue(label: "mitschrift.screen")

    func start() async throws {
        // Löst beim ersten Mal die Abfrage der Berechtigung „Bildschirm- & Systemaudioaufnahme“ aus.
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let display = content.displays.first else {
            throw NSError(domain: "mitschrift", code: 3,
                          userInfo: [NSLocalizedDescriptionKey: "Kein Bildschirm gefunden"])
        }
        let filter = SCContentFilter(display: display, excludingApplications: [], exceptingWindows: [])
        let cfg = SCStreamConfiguration()
        cfg.capturesAudio = true
        cfg.excludesCurrentProcessAudio = true
        cfg.sampleRate = 16000
        cfg.channelCount = 1
        // Bild wird nicht gebraucht: so klein und selten wie möglich
        cfg.width = 2
        cfg.height = 2
        cfg.minimumFrameInterval = CMTime(value: 1, timescale: 1)
        let s = SCStream(filter: filter, configuration: cfg, delegate: self)
        try s.addStreamOutput(self, type: .audio, sampleHandlerQueue: audioQueue)
        try s.addStreamOutput(self, type: .screen, sampleHandlerQueue: screenQueue)
        try await s.startCapture()
        stream = s
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer,
                of type: SCStreamOutputType) {
        guard type == .audio, sampleBuffer.isValid else { return }
        let frames = sampleBuffer.numSamples
        guard frames > 0 else { return }
        do {
            try sampleBuffer.withAudioBufferList { abl, _ in
                var mono = [Float](repeating: 0, count: frames)
                let buffers = abl.count
                guard buffers > 0 else { return }
                for buf in abl {
                    guard let data = buf.mData else { continue }
                    let ch = max(Int(buf.mNumberChannels), 1)
                    let p = data.assumingMemoryBound(to: Float.self)
                    let n = min(frames, Int(buf.mDataByteSize) / 4 / ch)
                    let scale = 1.0 / Float(ch * buffers)
                    for f in 0..<n {
                        var v: Float = 0
                        for c in 0..<ch { v += p[f * ch + c] }
                        mono[f] += v * scale
                    }
                }
                mono.withUnsafeBytes { stdout.write(Data($0)) }
            }
        } catch {
            log("WARN: \(error.localizedDescription)")
        }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        log("ERROR: \(error.localizedDescription)")
        exit(4)
    }
}

signal(SIGTERM) { _ in exit(0) }
signal(SIGPIPE) { _ in exit(0) }

let capture = Capture()
Task {
    do {
        try await capture.start()
        log("READY")
    } catch {
        log("ERROR: \(error.localizedDescription)")
        exit(2)
    }
}
// Beenden, sobald das Hauptprogramm stdin schließt
DispatchQueue.global().async {
    while readLine() != nil {}
    exit(0)
}
dispatchMain()
