import Foundation

// Invoke the installed official CLI only for a user-requested packet.
// No developer API keys, project configuration, web search or writable project.
enum ChatLogin {
    static func execute(_ packet:String,chat:Bool=false) throws -> Object {
        let fm=FileManager.default
        let executable="/opt/homebrew/bin/codex"
        guard fm.isExecutableFile(atPath:executable) else{return ["status":"missing"]}
        let dir=fm.temporaryDirectory.appendingPathComponent("trace-"+UUID().uuidString,isDirectory:true)
        try fm.createDirectory(at:dir,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])
        defer{try? fm.removeItem(at:dir)}
        func task(_ args:[String])->Process{
            let p=Process()
            p.executableURL=URL(fileURLWithPath:executable)
            p.environment=["HOME":fm.homeDirectoryForCurrentUser.path,"PATH":"/opt/homebrew/bin:/usr/bin:/bin","LANG":"en_US.UTF-8","TMPDIR":dir.path]
            p.arguments=args
            p.currentDirectoryURL=dir
            p.standardInput=FileHandle.nullDevice
            p.standardOutput=FileHandle.nullDevice
            p.standardError=FileHandle.nullDevice
            return p
        }
        func run(_ p:Process,seconds:Int,write:(() throws->Void)?=nil)throws->Bool{
            let done=DispatchSemaphore(value:0)
            p.terminationHandler={_ in done.signal()}
            try p.run()
            defer{if p.isRunning {p.terminate()}}
            try write?()
            if done.wait(timeout:.now()+Double(seconds)) == .timedOut {
                if p.isRunning {p.terminate()}
                if done.wait(timeout:.now()+1) == .timedOut && p.isRunning {kill(p.processIdentifier,SIGKILL)}
                return false
            }
            return p.terminationStatus==0
        }
        let login=task(["login","status"]),status=Pipe()
        login.standardOutput=status
        login.standardError=status
        guard try run(login,seconds:6),
              String(decoding:status.fileHandleForReading.readDataToEndOfFile(),as:UTF8.self)
                .split(separator:"\n").contains("Logged in using ChatGPT") else{return ["status":"login"]}
        let schema=dir.appendingPathComponent("schema.json")
        let output=dir.appendingPathComponent("reply.json")
        var spec:Object=["type":"object","additionalProperties":false,"required":["weights"],
             "properties":["weights":["type":"array","items":["type":"integer","enum":Array(-4...4)]]]]
        if chat {spec=["type":"object","additionalProperties":false,"required":["answer"],"properties":["answer":["type":"string"]]]}
        try JSONSerialization.data(withJSONObject:spec).write(to:schema)
        let process=task(["exec","--ignore-user-config","--ephemeral","--skip-git-repo-check",
             "--sandbox","read-only","--disable","shell_tool","--disable","unified_exec",
             "-c","forced_login_method=\"chatgpt\"","-c","web_search=\"disabled\"",
             "-c","approval_policy=\"never\"","-c","project_doc_max_bytes=0",
             "--output-schema",schema.path,"--output-last-message",output.path,"-"])
        let input=Pipe()
        process.standardInput=input
        let prompt=(chat ? Advisor.chatRule : Advisor.system)+" Use only the data below. Do not use any tools, files or external context. Simulation only.\n"+packet
        let start=DispatchTime.now().uptimeNanoseconds
        guard try run(process,seconds:55,write:{
            defer{try? input.fileHandleForWriting.close()}
            try input.fileHandleForWriting.write(contentsOf:Data(prompt.utf8))
        }) else{return ["status":"failed"]}
        if chat {
            guard let obj=try JSONSerialization.jsonObject(with:Data(contentsOf:output)) as? Object,
                let text=obj["answer"] as? String, text.utf8.count<=12000 else{throw Problem.invalid}
            return ["answer":text]
        }
        let weights=try Formula.check(String(contentsOf:output,encoding:.utf8))
        return ["model":"ChatGPT · Codex CLI","weights":weights,"ms":(DispatchTime.now().uptimeNanoseconds-start)/1_000_000]
    }
}
