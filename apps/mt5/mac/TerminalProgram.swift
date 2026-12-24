import Foundation
import CryptoKit

/// Only the locally compiled EX5 resources are eligible. Preparing a file is
/// independent of attaching a program, changing terminal permissions and arming a session.
enum TerminalProgram: String, CaseIterable {
    case reader="TraceReader"
    case calendar="TraceCalendar"
    case guardEA="TraceGuard"

    var file: String { rawValue+".ex5" }
    var destination: String { self == .guardEA ? "Experts":"Services" }
    var relative: String { "terminal/"+file }
    static var terminalRoot: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(
            "Library/Application Support/net.metaquotes.wine.metatrader5/drive_c/Program Files/MetaTrader 5/MQL5",
            isDirectory:true)
    }
    static func regular(_ url:URL) throws -> Data {
        let info=try FileManager.default.attributesOfItem(atPath:url.path)
        guard url.path==url.standardizedFileURL.path, url.path==url.resolvingSymlinksInPath().path,
              info[.type] as? FileAttributeType == .typeRegular,
              (info[.referenceCount] as? NSNumber)?.intValue==1,
              let count=(info[.size] as? NSNumber)?.intValue,
              count>0 && count<8*1024*1024 else { throw CocoaError(.fileReadNoPermission) }
        let data=try Data(contentsOf:url)
        guard data.count==count else { throw CocoaError(.fileReadCorruptFile) }
        return data
    }
    func verified(_ resources:URL) throws -> Data {
        let receipt=try Self.regular(resources.appendingPathComponent("acceptance.json"))
        let data=try Self.regular(resources.appendingPathComponent(relative))
        let digest=SHA256.hash(data:data).map{String(format:"%02x",$0)}.joined()
        guard let root=try JSONSerialization.jsonObject(with:receipt) as? [String:Any],
              root["compiled"] as? Bool == true,root["terminal_local_only"] as? Bool == true,
              let files=root["files"] as? [String:String],files[relative]==digest else {
            throw CocoaError(.fileReadCorruptFile)
        }
        return data
    }
    func prepare(resources:URL,root:URL) throws -> URL {
        let fileManager=FileManager.default
        let data=try verified(resources)
        let folder=root.appendingPathComponent(destination,isDirectory:true)
        let target=folder.appendingPathComponent(file)
        guard folder.standardizedFileURL.path==folder.path,folder.resolvingSymlinksInPath().path==folder.path,
              try folder.resourceValues(forKeys:[.isDirectoryKey]).isDirectory==true else {
            throw CocoaError(.fileWriteNoPermission)
        }
        if fileManager.fileExists(atPath:target.path) {
            guard try Self.regular(target)==data else { throw CocoaError(.fileWriteFileExists) }
            return target
        }
        let tmp=folder.appendingPathComponent(".TRACE-"+UUID().uuidString+".part")
        try data.write(to:tmp,options:.withoutOverwriting)
        defer { if fileManager.fileExists(atPath:tmp.path) { try? fileManager.removeItem(at:tmp) } }
        guard try Self.regular(tmp)==data else { throw CocoaError(.fileReadCorruptFile) }
        // Never replace an existing file, including a broken link.
        guard renamex_np(tmp.path,target.path,UInt32(RENAME_EXCL))==0 else { throw CocoaError(.fileWriteFileExists) }
        guard try Self.regular(target)==data else { throw CocoaError(.fileReadCorruptFile) }
        return target
    }
}
