import CoreAudio
import Foundation
func get<T>(_ o: AudioObjectID, _ s: AudioObjectPropertySelector, _ sc: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal, _ zero: T) -> [T] {
    var a = AudioObjectPropertyAddress(mSelector: s, mScope: sc, mElement: 0); var n: UInt32 = 0
    guard AudioObjectGetPropertyDataSize(o, &a, 0, nil, &n) == noErr, n > 0 else { return [] }
    var v = [T](repeating: zero, count: Int(n) / MemoryLayout<T>.size)
    AudioObjectGetPropertyData(o, &a, 0, nil, &n, &v); return v
}
let sys = AudioObjectID(kAudioObjectSystemObject)
let outs = get(sys, kAudioHardwarePropertyDevices, kAudioObjectPropertyScopeGlobal, AudioObjectID(0)).filter {
    !get($0, kAudioDevicePropertyStreams, kAudioObjectPropertyScopeOutput, AudioObjectID(0)).isEmpty }
let cur = get(sys, kAudioHardwarePropertyDefaultOutputDevice, kAudioObjectPropertyScopeGlobal, AudioObjectID(0)).first ?? 0
for o in outs { print("Ausgang", o, "Rate", get(o, kAudioDevicePropertyNominalSampleRate, kAudioObjectPropertyScopeGlobal, Float64(0)), o == cur ? "<- Standard" : "") }
if CommandLine.arguments.contains("wechseln"), var next = outs.first(where: { $0 != cur }) {
    var a = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDefaultOutputDevice, mScope: kAudioObjectPropertyScopeGlobal, mElement: 0)
    print("wechsle auf", next, AudioObjectSetPropertyData(sys, &a, 0, nil, 4, &next))
}
