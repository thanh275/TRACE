import Foundation

/// The host may relay only a stop for a previously confirmed binding. No opening or volume input.
enum Emergency {
    static func send(_ binding:[String:String], root:URL, nonce:String, timestamp:Int) throws {
        guard binding["version"]=="21.1",
              let account=binding["account"],let session=binding["session"],let symbol=binding["symbol"],
              [account,session,nonce].allSatisfy({$0.count==32 && $0.range(of:"^[a-f0-9]{32}$",options:.regularExpression) != nil}),
              symbol.range(of:"^XAUUSD[A-Za-z0-9_.]{0,8}$",options:.regularExpression) != nil,
              !symbol.contains("\n") else { throw CocoaError(.fileWriteInvalidFileName) }
        let path=root.appendingPathComponent("halt.tsv")
        guard root.standardizedFileURL.path==root.resolvingSymlinksInPath().path,
              path.standardizedFileURL.path==path.resolvingSymlinksInPath().path,
              (try? root.resourceValues(forKeys:[.isDirectoryKey]).isDirectory)==true else {
            throw CocoaError(.fileWriteNoPermission)
        }
        let fields=["21.1",account,symbol,session,String(timestamp),"emergency",nonce,"0","0","0"]
        let line=fields.joined(separator:"\t")+"\r\n"
        try Data(line.utf8).write(to:path,options:.atomic)
    }
}
