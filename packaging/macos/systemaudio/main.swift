// myna-systemaudio – nimmt den Computer-Ton (Systemaudio) auf dem Mac auf.
//
// Ab macOS 14.2: Core-Audio-Tap. Braucht nur die Freigabe „Nur Aufnahme von Systemaudio“,
// keinen Zugriff auf den Bildschirm.
// macOS 13 bis 14.1: ScreenCaptureKit (Freigabe „Bildschirm- & Systemaudioaufnahme“).
//
// Gibt den Ton als 32-Bit-Float, mono, 16 kHz fortlaufend auf stdout aus.
// Statusmeldungen gehen auf stderr ("READY …" / "WARN: …" / "ERROR: …").
// Beendet sich, wenn stdin geschlossen wird oder SIGTERM kommt.
//
// Wird beim Bauen der Mac-Version automatisch kompiliert (siehe .github/workflows/build.yml):
//   swiftc -O -target arm64-apple-macos13.0 -o build/myna-systemaudio main.swift

import AudioToolbox
import AVFoundation
import CoreAudio
import CoreMedia
import Foundation
import ScreenCaptureKit

let stdout = FileHandle.standardOutput
let stderr = FileHandle.standardError
let outRate: Double = 16000

func log(_ s: String) {
    stderr.write((s + "\n").data(using: .utf8)!)
}

struct AudioError: LocalizedError {
    let what: String
    let status: OSStatus
    var errorDescription: String? { "\(what) fehlgeschlagen (OSStatus \(status))" }
}

/// Wandelt Mono-Blöcke mit beliebiger Abtastrate in 16 kHz und schreibt sie auf stdout.
final class Resampler {
    private let inFormat: AVAudioFormat
    private let outFormat: AVAudioFormat
    private let converter: AVAudioConverter?

    init(rate: Double) {
        inFormat = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: rate, channels: 1, interleaved: false)!
        outFormat = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: outRate, channels: 1, interleaved: false)!
        converter = rate == outRate ? nil : AVAudioConverter(from: inFormat, to: outFormat)
    }

    func write(_ mono: [Float]) {
        guard !mono.isEmpty else { return }
        guard let conv = converter else {
            mono.withUnsafeBytes { stdout.write(Data($0)) }
            return
        }
        guard let inBuf = AVAudioPCMBuffer(pcmFormat: inFormat, frameCapacity: AVAudioFrameCount(mono.count)),
              let dst = inBuf.floatChannelData?[0] else { return }
        inBuf.frameLength = AVAudioFrameCount(mono.count)
        for i in 0..<mono.count { dst[i] = mono[i] }
        let cap = AVAudioFrameCount(Double(mono.count) * outRate / inFormat.sampleRate) + 64
        guard let outBuf = AVAudioPCMBuffer(pcmFormat: outFormat, frameCapacity: cap) else { return }
        var given = false
        var err: NSError?
        _ = conv.convert(to: outBuf, error: &err) { _, status in
            if given {
                status.pointee = .noDataNow
                return nil
            }
            given = true
            status.pointee = .haveData
            return inBuf
        }
        let n = Int(outBuf.frameLength)
        if n > 0, let out = outBuf.floatChannelData?[0] {
            stdout.write(Data(bytes: out, count: n * 4))
        }
    }
}

/// Mischt alle Kanäle aller Puffer zu einem Mono-Block.
func mixdown(_ abl: UnsafeMutableAudioBufferListPointer) -> [Float] {
    var mono: [Float] = []
    for i in 0..<abl.count {
        let buf = abl[i]
        guard let data = buf.mData else { continue }
        let ch = max(Int(buf.mNumberChannels), 1)
        let frames = Int(buf.mDataByteSize) / 4 / ch
        if mono.isEmpty { mono = [Float](repeating: 0, count: frames) }
        let p = data.assumingMemoryBound(to: Float.self)
        let n = min(frames, mono.count)
        let scale = 1.0 / Float(ch * abl.count)
        for f in 0..<n {
            var v: Float = 0
            for c in 0..<ch { v += p[f * ch + c] }
            mono[f] += v * scale
        }
    }
    return mono
}

// ---------------------------------------------------------------------------
// Core-Audio-Tap (ab macOS 14.2)
// ---------------------------------------------------------------------------
let unknownID = AudioObjectID(kAudioObjectUnknown)

func address(_ selector: AudioObjectPropertySelector,
             _ scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal) -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(mSelector: selector, mScope: scope, mElement: kAudioObjectPropertyElementMain)
}

func defaultOutputDevice() throws -> AudioDeviceID {
    var addr = address(kAudioHardwarePropertyDefaultOutputDevice)
    var dev = unknownID
    var size = UInt32(MemoryLayout<AudioDeviceID>.size)
    let st = AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &dev)
    guard st == noErr, dev != unknownID else { throw AudioError(what: "Standard-Ausgabegerät lesen", status: st) }
    return dev
}

/// Abtastrate, mit der ein Gerät gerade läuft.
func nominalRate(_ dev: AudioDeviceID) -> Double? {
    var addr = address(kAudioDevicePropertyNominalSampleRate)
    var rate: Float64 = 0
    var size = UInt32(MemoryLayout<Float64>.size)
    let st = AudioObjectGetPropertyData(dev, &addr, 0, nil, &size, &rate)
    return st == noErr && rate > 0 ? rate : nil
}

@available(macOS 14.2, *)
final class TapCapture {
    private var tapID = unknownID
    private var aggID = unknownID
    private var procID: AudioDeviceIOProcID?
    private let queue = DispatchQueue(label: "myna.tap")

    func start() throws {
        // Ganzer Computer-Ton als Mono-Mischung; der Ton bleibt für den Nutzer hörbar.
        let desc = CATapDescription(monoGlobalTapButExcludeProcesses: [])
        desc.uuid = UUID()
        desc.muteBehavior = .unmuted
        desc.name = "Myna"
        var st = AudioHardwareCreateProcessTap(desc, &tapID)
        guard st == noErr else { throw AudioError(what: "Core-Audio-Tap anlegen", status: st) }

        var addr = address(kAudioTapPropertyFormat)
        var fmt = AudioStreamBasicDescription()
        var size = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        st = AudioObjectGetPropertyData(tapID, &addr, 0, nil, &size, &fmt)
        guard st == noErr, fmt.mSampleRate > 0 else { throw AudioError(what: "Tap-Format lesen", status: st) }
        guard fmt.mFormatID == AudioFormatID(kAudioFormatLinearPCM),
              fmt.mFormatFlags & AudioFormatFlags(kAudioFormatFlagIsFloat) != 0,
              fmt.mBitsPerChannel == 32 else {
            throw AudioError(what: "Tap-Format (kein 32-Bit-Float)", status: -1)
        }

        // Nur der Tap, bewusst ohne Lautsprecher als Untergerät (so macht es auch Chromium): Sonst öffnete
        // Myna z. B. bei Bluetooth-Kopfhörern das Gerät selbst mit und käme dem Mikrofon in die Quere.
        let agg: [String: Any] = [
            kAudioAggregateDeviceNameKey: "Myna Systemaudio",
            kAudioAggregateDeviceUIDKey: UUID().uuidString,
            kAudioAggregateDeviceIsPrivateKey: true,
            kAudioAggregateDeviceIsStackedKey: false,
            // Unbedingt false: Mit true wartet AudioDeviceStart, bis irgendein Programm Ton abspielt
            // (so steht es in AudioHardware.h) – und so lange bekommt auch das Mikrofon keine Daten
            // (gemessen auf macOS 15). Die Aufnahme soll aber sofort laufen, auch bei Stille.
            kAudioAggregateDeviceTapAutoStartKey: false,
            kAudioAggregateDeviceTapListKey: [[kAudioSubTapDriftCompensationKey: true,
                                               kAudioSubTapUIDKey: desc.uuid.uuidString]],
        ]
        st = AudioHardwareCreateAggregateDevice(agg as CFDictionary, &aggID)
        guard st == noErr else { throw AudioError(what: "Aggregat-Gerät anlegen", status: st) }

        // Löst beim ersten Mal die Abfrage „Systemaudio aufnehmen“ aus und wartet dann auf die Antwort.
        let resampler = Resampler(rate: nominalRate(aggID) ?? fmt.mSampleRate)
        st = AudioDeviceCreateIOProcIDWithBlock(&procID, aggID, queue) { _, input, _, _, _ in
            resampler.write(mixdown(UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: input))))
        }
        guard st == noErr else { throw AudioError(what: "Audio-Verarbeitung anlegen", status: st) }
        st = AudioDeviceStart(aggID, procID)
        guard st == noErr else { throw AudioError(what: "Aufnahme starten", status: st) }
    }

    func stop() {
        if aggID != unknownID {
            AudioDeviceStop(aggID, procID)
            if let p = procID { AudioDeviceDestroyIOProcID(aggID, p) }
            AudioHardwareDestroyAggregateDevice(aggID)
            aggID = unknownID
            procID = nil
        }
        if tapID != unknownID {
            AudioHardwareDestroyProcessTap(tapID)
            tapID = unknownID
        }
    }
}

// ---------------------------------------------------------------------------
// ScreenCaptureKit (macOS 13 bis 14.1, oder falls der Tap nicht klappt)
// ---------------------------------------------------------------------------
final class Capture: NSObject, SCStreamOutput, SCStreamDelegate {
    private var stream: SCStream?
    private let audioQueue = DispatchQueue(label: "myna.audio")
    private let screenQueue = DispatchQueue(label: "myna.screen")

    func start() async throws {
        // Löst beim ersten Mal die Abfrage der Berechtigung „Bildschirm- & Systemaudioaufnahme“ aus.
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let display = content.displays.first else {
            throw NSError(domain: "myna", code: 3,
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
                let mono = mixdown(abl)
                if !mono.isEmpty { mono.withUnsafeBytes { stdout.write(Data($0)) } }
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

let capture = Capture()
var keepAlive: AnyObject?

/// Tap und Aggregat-Gerät abbauen, bevor das Programm endet (wie Apples Beispiele/AudioCap),
/// damit in CoreAudio nichts zurückbleibt. Läuft immer auf der Haupt-Queue.
func finish() -> Never {
    if keepAlive == nil {
        _exit(0)    // Start läuft noch (z. B. fragt macOS nach der Freigabe): nicht darauf warten
    }
    if #available(macOS 14.2, *) {
        (keepAlive as? TapCapture)?.stop()
    }
    exit(0)
}

// SIGTERM nicht direkt im Signal-Handler beenden (dort ist kaum etwas erlaubt), sondern
// geordnet über die Haupt-Queue.
signal(SIGTERM, SIG_IGN)
let termSource = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
termSource.setEventHandler { finish() }
termSource.resume()
// Hauptprogramm weg (Ausgabe-Pipe zu): sofort enden. _exit ist im Signal-Handler erlaubt;
// das private Aggregat-Gerät räumt macOS mit dem Prozess ab.
signal(SIGPIPE) { _ in _exit(0) }

/// Kopfhörer eingesteckt, anderer Lautsprecher gewählt: Tap neu aufbauen, denn Takt und Abtastrate
/// gehören noch zum alten Gerät. Läuft auf der Haupt-Queue, kommt also finish() nicht in die Quere.
@available(macOS 14.2, *)
func followOutputDevice(_ tap: TapCapture) {
    var addr = address(kAudioHardwarePropertyDefaultOutputDevice)
    var current = try? defaultOutputDevice()
    AudioObjectAddPropertyListenerBlock(AudioObjectID(kAudioObjectSystemObject), &addr, .main) { _, _ in
        guard let dev = try? defaultOutputDevice(), dev != current else { return }
        current = dev
        log("INFO: anderer Lautsprecher – Aufnahme des Computer-Tons wird neu aufgebaut")
        tap.stop()
        do {
            try tap.start()
        } catch {
            log("WARN: \(error.localizedDescription)")
            exit(5)     // Myna startet das Hilfsprogramm neu
        }
    }
}

func startScreenCaptureKit() {
    Task {
        do {
            try await capture.start()
            DispatchQueue.main.async { keepAlive = capture }
            log("READY screencapturekit")
        } catch {
            log("ERROR: \(error.localizedDescription)")
            exit(2)
        }
    }
}

// Neben der Haupt-Queue starten: Fragt macOS nach der Freigabe, wartet Core Audio auf die Antwort.
// Beenden lässt sich das Programm trotzdem jederzeit.
DispatchQueue.global(qos: .userInitiated).async {
    if #available(macOS 14.2, *) {
        let tap = TapCapture()
        do {
            try tap.start()
            DispatchQueue.main.async {
                keepAlive = tap
                followOutputDevice(tap)
            }
            log("READY tap")
            return
        } catch {
            tap.stop()
            log("WARN: \(error.localizedDescription) – versuche ScreenCaptureKit")
        }
    }
    startScreenCaptureKit()
}

// Beenden, sobald das Hauptprogramm stdin schließt
DispatchQueue.global().async {
    while readLine() != nil {}
    DispatchQueue.main.async { finish() }
}
dispatchMain()
