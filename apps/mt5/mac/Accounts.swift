import Foundation

/// Single-writer account store. Invoked on the native provider queue, never on the trading loop.
final class Accounts {
    private let store:SecretStore
    private let http:TraceHTTP
    private let json="application/json"
    private let form="application/x-www-form-urlencoded"
    init(store:SecretStore=LocalKeychain(),http:@escaping TraceHTTP=BoundedTransfer.send) {
        self.store=store
        self.http=http
    }

    private func rows()throws->[VerifiedAccount] {
        guard let data=try store.get("registrations") else { return [] }
        return try JSONDecoder().decode([VerifiedAccount].self,from:data)
    }
    private func lookup(_ handle:String)throws -> VerifiedAccount {
        guard let account=try rows().first(where:{$0.handle==handle}) else { throw ProviderFailure.login }
        return account
    }
    private func read(_ account:VerifiedAccount)throws -> SessionTokens? {
        guard let data=try store.get("session-"+account.handle) else { return nil }
        return try JSONDecoder().decode(SessionTokens.self,from:data)
    }
    private func replace(_ account:VerifiedAccount,_ tokens:SessionTokens?)throws {
        let data=try tokens.map{try JSONEncoder().encode($0)}
        try store.put("session-"+account.handle,data)
    }
    func accounts()throws -> [JSON] {
        try rows().map { row in
            let current=try read(row)
            return ["id":row.handle,"label":row.label,"signedIn":current != nil,"canUse":current?.canUsePlan ?? false]
        }
    }
    func saveKey(_ service:APIService,_ text:String?)throws {
        let name=service.rawValue
        guard let text=text else { try store.put(name,nil);return }
        let key=text.trimmingCharacters(in:.whitespacesAndNewlines)
        guard key.range(of:service.keyPattern,options:.regularExpression) != nil else { throw ProviderFailure.login }
        try store.put(name,Data(key.utf8))
    }
    func keyStatus()throws->[String:Bool] {
        var keys=[String:Bool]()
        for service in APIService.allCases { keys[service.rawValue]=try store.get(service.rawValue) != nil }
        return keys
    }
    func deepKey(_ text:String?)throws { try saveKey(.deepseek,text) }
    func hasDeep()throws->Bool { try store.get("deepseek") != nil }
    func attempt(port:UInt16,handle:String?)throws -> SignInAttempt {
        let account=try handle.map{try lookup($0)}
        let current=try account.flatMap{try read($0)}
        let host:String
        if let data=try store.get("host"),let value=String(data:data,encoding:.utf8),value.hasPrefix("urn:uuid:"),
           UUID(uuidString:String(value.dropFirst(9))) != nil { host=value }
        else {
            host="urn:uuid:"+UUID().uuidString.lowercased()
            try store.put("host",Data(host.utf8))
        }
        return try SignInAttempt(host:host,port:port,account:account,hint:current?.hint,
                                 consent:current != nil && current?.canUsePlan==false)
    }

    func finish(_ attempt:SignInAttempt,exchange:(String,Data))throws -> VerifiedAccount {
        let (client,body)=exchange
        guard client != OIDC.registering,attempt.client==nil || client==attempt.client else { throw ProviderFailure.login }
        let raw=try ProviderProtocol.object(http(.token,nil,body,form))
        let set=try SessionTokens(raw)
        let keys=try ProviderProtocol.object(http(.jwks,nil,nil,json))
        let (sub,email)=try OIDC.verify(set.hint,keys:keys,client:client,nonce:attempt.nonce)
        var all=try rows()
        let row:VerifiedAccount
        if let index=all.firstIndex(where:{$0.client==client}) {
            guard all[index].subject==sub else { throw ProviderFailure.login }
            all[index].hasPlan=set.canUsePlan
            all[index].email=email
            row=all[index]
        } else {
            guard attempt.client==nil else { throw ProviderFailure.login }
            row=VerifiedAccount(client:client,subject:sub,email:email,handle:UUID().uuidString,
                                label:"ChatGPT "+String(all.count+1),hasPlan:set.canUsePlan)
            all.append(row)
        }
        try store.put("registrations",JSONEncoder().encode(all))
        try replace(row,set)
        return row
    }

    func signOut(_ handle:String)throws -> Bool {
        let account=try lookup(handle)
        var revoked=false
        if let refresh=try read(account)?.refresh {
            let body=OIDC.form(["token":refresh,"client_id":account.client,"token_type_hint":"refresh_token"])
            for i in 0..<2 {
                do {
                    _=try http(.revoke,nil,body,form)
                    revoked=true
                    break
                } catch {
                    if let reason=error as? ProviderFailure,reason != .interrupted && reason != .unavailable { break }
                    if i==0 { Thread.sleep(forTimeInterval:0.4) }
                }
            }
        }
        try replace(account,nil)
        return revoked
    }

    private func access(_ handle:String)throws->String {
        let account=try lookup(handle)
        guard let current=try read(account) else { throw ProviderFailure.login }
        guard current.canUsePlan else { throw ProviderFailure.permission }
        let t=Date().timeIntervalSince1970
        if current.expires>t+120 { return current.access }
        guard let refresh=current.refresh,t>=current.earliest else { throw ProviderFailure.login }
        let body=OIDC.form(["grant_type":"refresh_token","client_id":account.client,
                          "resource":OIDC.resource,"refresh_token":refresh])
        // Commit the replacement atomically. A lost refresh response must never replay the previous grant.
        do {
            let data=try ProviderProtocol.object(http(.token,nil,body,form))
            let next=try SessionTokens(data,previous:current)
            if let id=data["id_token"] as? String {
                let keys=try ProviderProtocol.object(http(.jwks,nil,nil,json))
                let (subject,_)=try OIDC.verify(id,keys:keys,client:account.client,nonce:nil)
                guard subject==account.subject else { throw ProviderFailure.login }
            }
            try replace(account,next)
            guard next.canUsePlan else { throw ProviderFailure.permission }
            return next.access
        } catch ProviderFailure.permission { throw ProviderFailure.permission }
        catch {
            try replace(account,nil)
            throw ProviderFailure.login
        }
    }

    func models(_ handle:String)throws -> [[String:String]] {
        let key=try access(handle)
        return try ProviderProtocol.models(http(.catalog,key,nil,json))
    }

    func infer(_ job:JSON,handle:String)->JSON {
        var sent=false
        do {
            guard let name=job["provider"] as? String else { throw ProviderFailure.invalid }
            let api=APIService(rawValue:name)
            let key:String
            if let api=api {
                guard let data=try store.get(api.rawValue),let k=String(data:data,encoding:.utf8),
                      k.range(of:api.keyPattern,options:.regularExpression) != nil else { throw ProviderFailure.login }
                key=k
            } else {
                guard name=="chatgpt" else { throw ProviderFailure.invalid }
                key=try access(handle)
            }
            let payload=try ProviderProtocol.payload(job,deep:api == .deepseek)
            sent=true
            let data=try http(api?.endpoint ?? .responses,key,payload,json)
            switch api {
            case .deepseek:return try ProviderProtocol.deepResult(data)
            case .claude:return try ProviderProtocol.claudeResult(data)
            case .gemini:return try ProviderProtocol.geminiResult(data)
            default:return try ProviderProtocol.openAIResult(data)
            }
        } catch {
            let reason=(error as? ProviderFailure) ?? .invalid
            return ["error":reason.rawValue,"unsent":!sent || reason == .offline]
        }
    }
}
