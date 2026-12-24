import Foundation
import CryptoKit
@main
struct TestEmergency {
    static func main() throws {
        let root=FileManager.default.temporaryDirectory.resolvingSymlinksInPath().appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at:root,withIntermediateDirectories:false)
        defer { try? FileManager.default.removeItem(at:root) }
        var b=["account":String(repeating:"a",count:32),"symbol":"XAUUSD","session":String(repeating:"f",count:32),"version":"21.1"]
        let nonce=String(repeating:"b",count:32)
        try Emergency.send(b,root:root,nonce:nonce,timestamp:1234)
        let url=root.appendingPathComponent("halt.tsv")
        let value=try String(contentsOf:url,encoding:.utf8)
        precondition(value.split(separator:"\t").count==10 && value.contains("\temergency\t"+nonce))
        for bad in ["XAUUSD\topen","EURUSD","XAUUSD/other","XAUUSD\n"] {
            b["symbol"]=bad
            do {
                try Emergency.send(b,root:root,nonce:nonce,timestamp:1235)
                fatalError("unexpected stop binding")
            } catch {}
        }
        let actual=try String(contentsOf:url,encoding:.utf8)
        precondition(actual==value)
        print("Native emergency channel OK")
        let files=FileManager.default
        let resources=root.appendingPathComponent("resources")
        let mt5=root.appendingPathComponent("MQL5")
        try files.createDirectory(at:resources.appendingPathComponent("terminal"),withIntermediateDirectories:true)
        for program in TerminalProgram.allCases {
            let folder=mt5.appendingPathComponent(program.destination)
            try files.createDirectory(at:folder,withIntermediateDirectories:true)
            let source=resources.appendingPathComponent(program.relative)
            let data=Data(("Fictitious "+program.file).utf8)
            let hash=SHA256.hash(data:data).map{String(format:"%02x",$0)}.joined()
            let receipt:[String:Any]=["compiled":true,"terminal_local_only":true,"files":[program.relative:hash]]
            try JSONSerialization.data(withJSONObject:receipt).write(to:resources.appendingPathComponent("acceptance.json"))
            try data.write(to:source)
            let target=try program.prepare(resources:resources,root:mt5)
            let duplicate=try program.prepare(resources:resources,root:mt5)
            precondition(target==duplicate && target.lastPathComponent==program.file)
            let other=Data("other".utf8)
            try other.write(to:target)
            do { _=try program.prepare(resources:resources,root:mt5);fatalError("replaced a different file") } catch {}
            let untouched=try Data(contentsOf:target)
            precondition(untouched==other)
            try files.removeItem(at:target)
            try files.createSymbolicLink(at:target,withDestinationURL:source)
            do { _=try program.prepare(resources:resources,root:mt5);fatalError("followed a symbolic link") } catch {}
            try files.removeItem(at:target)
            try other.write(to:source)
            do { _=try program.prepare(resources:resources,root:mt5);fatalError("invalid receipt") } catch {}
            precondition(!files.fileExists(atPath:target.path))
        }
        print("EX5 preparation OK, \(TerminalProgram.allCases.count) fictitious files, scoped copies and refusal cases")
    }
}
