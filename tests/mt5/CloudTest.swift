import Foundation
import CryptoKit
import Security

typealias JSON=[String:Any]

final class RAM:SecretStore {
    var items=[String:Data]()
    func get(_ key:String)throws ->Data? { items[key] }
    func put(_ key:String,_ data:Data?)throws { items[key]=data }
}

final class Fixtures {
    var tests=0
    let store=RAM()
    let key:SecKey
    let jwks:JSON
    var tokenResponse=JSON()
    var tokens=0
    var revoked=false
    var reply=Data()
    var catalog:JSON=["models":[["visibility":"hide","slug":"not-listed"],
                               ["visibility":"list","slug":"test","display_name":"Test Model"]]]
    var calls=0

    init()throws {
        let cfg:[String:Any]=[kSecAttrKeyType as String:kSecAttrKeyTypeRSA,kSecAttrKeySizeInBits as String:2048]
        key=SecKeyCreateRandomKey(cfg as CFDictionary,nil)!
        let pub=SecKeyCopyExternalRepresentation(SecKeyCopyPublicKey(key)!,nil)! as Data
        // A temporary 2048-bit Security.framework key, never added to a keychain.
        precondition(pub.count==270 && pub.suffix(5)==Data([2,3,1,0,1]))
        jwks=["keys":[["kid":"test","kty":"RSA","alg":"RS256","n":OIDC.encode(pub.subdata(in:9..<265)),"e":"AQAB"]]]
    }

    func check(_ condition:Bool,_ line:Int = #line) {
        precondition(condition,"Cloud test failed at \(line)")
        tests+=1
    }
    func rejects(_ failure:ProviderFailure,_ fn:()throws->Void,_ line:Int = #line) {
        do { try fn();check(false,line) } catch { check(error as? ProviderFailure==failure,line) }
    }
    func data(_ obj:JSON)throws->Data { try JSONSerialization.data(withJSONObject:obj,options:[.sortedKeys]) }
    func issue(_ nonce:String,client:String="fixture-client",subject:String="first",ttl:Int=3600)throws->String {
        let head=try OIDC.encode(data(["alg":"RS256","kid":"test"]))
        let claims=try OIDC.encode(data(["nonce":nonce,"iss":OIDC.authority,"aud":client,"sub":subject,
                                           "exp":Int(Date().timeIntervalSince1970)+ttl]))
        let value=head+"."+claims
        let sig=SecKeyCreateSignature(key,.rsaSignatureMessagePKCS1v15SHA256,Data(value.utf8) as CFData,nil)! as Data
        return value+"."+OIDC.encode(sig)
    }
    func mock(_ url:ProviderURL,_ key:String?,_ body:Data?,_ mime:String)throws ->Data {
        switch url {
        case .token:
            check(key==nil && mime=="application/x-www-form-urlencoded")
            tokens+=1
            return try data(tokenResponse)
        case .revoke:
            check(key==nil && String(decoding:body!,as:UTF8.self).contains("token_type_hint=refresh_token"))
            revoked=true
            return Data()
        case .catalog:
            check(key != nil && body==nil)
            return try data(catalog)
        case .jwks:
            check(key==nil && body==nil)
            return try data(jwks)
        case .responses,.deep,.claude,.gemini:
            calls+=1
            check(key != nil && mime=="application/json")
            return reply
        }
    }
    func telegram()throws {
        let local=RAM()
        let stamp=1700000000
        let token="12345678:"+String(repeating:"a",count:36)
        let name="test_trace_bot",user=123456789
        let item=BotSettings(token:token,username:name,owner:Int64(user),approvedAt:stamp-1,
                             scope:String(repeating:"a",count:64),link:String(repeating:"b",count:32),
                             alerts:true,ask:false,control:false,model:"local")
        try item.save(local)
        let loaded=try BotSettings.load(local)
        check(loaded.owner==item.owner && loaded.alerts && !loaded.control && !loaded.ask)
        check(item.binding["owner"]==nil && item.binding["token"]==nil && item.binding["username"]==nil)
        check(!BotAPI.validToken(token+"\n") && !BotAPI.validToken("example") && !BotAPI.username("bot name"))
        let chat:JSON=["type":"private","id":user]
        let base:JSON=["from":["id":user,"is_bot":false],"chat":chat,"date":stamp,"text":"/status"]
        func message(_ changes:JSON=[:],seq:Any=231)->BotMessage? {
            BotMessage(["update_id":seq,"message":base.merging(changes){_,v in v}],now:stamp)
        }
        let command=message()?.command(for:item)
        check(command?["text"] as? String=="/status" && command?["seq"] as? Int==231)
        check(command?["token"]==nil && command?["from"]==nil && command?["chat"]==nil)
        check(message(["date":stamp-1])?.command(for:item)==nil)
        check(message(["date":stamp-36])==nil && message(["date":stamp+8])==nil)
        check(message(["chat":["id":user,"type":"group"]])==nil)
        check(message(["from":["id":user,"is_bot":true]])==nil && message(["from":["id":user+1,"is_bot":false]])==nil)
        check(message(["from":["id":user+1,"is_bot":false],"chat":["type":"private","id":user+1]])?.command(for:item)==nil)
        check(message(["forward_origin":["type":"user"]])==nil && message(["via_bot":true])==nil)
        check(message(["edit_date":stamp])==nil && message(seq:true)==nil && message(seq:1.5)==nil)
        let pair=BotPair(token:token,username:name,code:"fixture",issued:stamp,scope:item.scope)
        guard let start=message(["text":"/start fixture"]) else {throw BotFailure.invalid}
        check(pair.accepts(start,now:stamp) && !pair.accepts(start,now:stamp+300))
        check(!pair.accepts(message()!,now:stamp))
        var methods=[String]()
        let api=BotAPI{ req in
            guard let u=req.url,let buf=req.httpBody,
                  let body=try JSONSerialization.jsonObject(with:buf) as? JSON else {throw BotFailure.invalid}
            self.check(u.host=="api.telegram.org" && u.scheme=="https" && u.query==nil && req.httpMethod=="POST")
            let method=u.lastPathComponent
            methods.append(method)
            let result:Any
            switch method {
            case "getMe":result=["is_bot":true,"username":name] as JSON
            case "getWebhookInfo":result=["url":""]
            case "getUpdates":
                self.check(body["offset"] as? Int==232 && body["allowed_updates"] as? [String]==["message"])
                result=[["update_id":232,"message":base] as JSON]
            case "sendMessage":
                self.check(body["chat_id"] as? Int==user && body["protect_content"] as? Bool==true && body["text"] as? String=="fixture")
                result=["chat":chat]
            default:throw BotFailure.invalid
            }
            return try self.data(["ok":true,"result":result])
        }
        check(try api.verify(token)==name)
        check(try api.poll(token,offset:232).count==1)
        try api.post(loaded,text:"fixture")
        check(methods==["getMe","getWebhookInfo","getUpdates","sendMessage"])
        let withHook=BotAPI{req in
            let result:JSON=req.url?.lastPathComponent=="getMe" ? ["is_bot":true,"username":name]:["url":"https://example.invalid/"]
            return try self.data(["ok":true,"result":result])
        }
        do { _=try withHook.verify(token);check(false) } catch { check(error as? BotFailure == .webhook) }
        let conflict=BotAPI{_ in try self.data(["ok":false,"error_code":409])}
        do { _=try conflict.poll(token,offset:0);check(false) } catch { check(error as? BotFailure == .conflict) }
        var attempts=0
        let offline=BotAPI{_ in attempts+=1;throw URLError(.timedOut)}
        do {try offline.post(loaded,text:"fixture");check(false)} catch {check(attempts==1 && error as? BotFailure == .network)}
        try local.put("telegram",nil)
        do { _=try BotSettings.load(local);check(false) } catch { check(error as? BotFailure == .invalid) }
    }
    func run()throws {
        try telegram()
        let accounts=Accounts(store:store,http:mock)
        let listener=try LoginLoopback()
        let flow=try accounts.attempt(port:listener.port,handle:nil)
        let query=Dictionary(uniqueKeysWithValues:URLComponents(url:flow.address,resolvingAgainstBaseURL:false)!.queryItems!.map{($0.name,$0.value ?? "")})
        check(query["client_id"]==OIDC.registering && query["agent_name_hint"]=="TRACE")
        check(query["ext_agent_host_id"]?.hasPrefix("urn:uuid:")==true)
        check(query["code_challenge"]==OIDC.encode(Data(SHA256.hash(data:Data(flow.verifier.utf8)))))
        check(query["scope"]?.contains("chatgpt.tokens.use.direct")==true && query["resource"]==OIDC.resource)
        let path="/auth/callback?state="+flow.state
        rejects(.invalid) { _=try flow.exchange(path+"&state=x") }
        rejects(.invalid) { _=try flow.exchange("/auth/callback?state=wrong&code=x") }
        rejects(.login) { _=try flow.exchange(path+"&code=x") }
        rejects(.cancelled) { _=try flow.exchange(path+"&error=access_denied") }
        rejects(.login) { _=try flow.exchange(path+"&code=x&client_id="+OIDC.registering) }
        let url=URL(string:flow.redirect+"?state="+flow.state+"&code=sample&client_id=fixture-client")!
        let local=URLSession(configuration:.ephemeral)
        let received=DispatchSemaphore(value:0)
        local.dataTask(with:url) { data,resp,error in
            if (resp as? HTTPURLResponse)?.statusCode==200 && data != nil && error==nil { received.signal() }
        }.resume()
        let exchange=try listener.receive(flow,seconds:4)
        check(received.wait(timeout:.now()+3) == .success)
        local.invalidateAndCancel()
        check(exchange.0=="fixture-client" && String(decoding:exchange.1,as:UTF8.self).contains("code_verifier="+flow.verifier))
        let identity=try issue(flow.nonce)
        let signed=try OIDC.verify(identity,keys:jwks,client:exchange.0,nonce:flow.nonce)
        check(signed.0=="first")
        rejects(.login) { _=try OIDC.verify(identity,keys:self.jwks,client:"other",nonce:flow.nonce) }
        rejects(.login) { _=try OIDC.verify(identity,keys:self.jwks,client:exchange.0,nonce:"other") }
        rejects(.login) { _=try OIDC.verify(identity,keys:self.jwks,client:exchange.0,nonce:flow.nonce,now:Date().timeIntervalSince1970+7200) }
        rejects(.login) { _=try OIDC.verify(identity,keys:["keys":[JSON]()],client:exchange.0,nonce:flow.nonce) }
        tokenResponse=["access_token":"fixture-access","refresh_token":"fixture-refresh","token_type":"bearer",
                       "id_token":identity,"expires_in":20,"scope":"openid profile offline_access resource.invoke chatgpt.tokens.use.direct"]
        let row=try accounts.finish(flow,exchange:exchange)
        check(row.hasPlan && row.client==exchange.0)
        let saved=try accounts.accounts()
        let shared=String(decoding:try JSONSerialization.data(withJSONObject:saved),as:UTF8.self)
        check(!shared.contains(identity) && !shared.contains("fixture-"))
        tokenResponse.removeValue(forKey:"id_token")
        tokenResponse["expires_in"]=3600
        tokenResponse["refresh_token"]="fixture-rotated"
        let catalog=try accounts.models(row.handle)
        check(catalog.count==1 && catalog.first?["slug"]=="test" && tokens==2)
        let again=try accounts.attempt(port:listener.port,handle:row.handle)
        check(again.state != flow.state && again.nonce != flow.nonce && again.verifier != flow.verifier)
        check(again.client==row.client && !again.address.absoluteString.contains("agent_name_hint="))
        check(again.address.absoluteString.contains("id_token_hint="))
        rejects(.login) { _=try again.exchange("/auth/callback?state="+again.state+"&client_id=wrong&code=sample") }
        let second=try again.exchange("/auth/callback?state="+again.state+"&code=sample")
        tokenResponse["id_token"]=try issue(again.nonce,subject:"another")
        rejects(.login) { _=try accounts.finish(again,exchange:second) }
        check(try accounts.accounts().count==1)
        try requests(accounts:accounts,handle:row.handle)
        check(try accounts.signOut(row.handle))
        check(revoked && store.items["session-"+row.handle]==nil)
        let later=try accounts.attempt(port:listener.port,handle:row.handle)
        check(later.client==row.client && !later.address.absoluteString.contains("id_token_hint="))
        let new=try accounts.attempt(port:listener.port,handle:nil)
        let next=try new.exchange("/auth/callback?state="+new.state+"&code=sample&client_id=fixture-next")
        tokenResponse["id_token"]=try issue(new.nonce,client:"fixture-next")
        tokenResponse["scope"]="openid"
        let identityOnly=try accounts.finish(new,exchange:next)
        check(!identityOnly.hasPlan)
        check(try accounts.accounts().count==2)
        rejects(.permission){ _=try accounts.models(identityOnly.handle) }
        check(try accounts.attempt(port:listener.port,handle:identityOnly.handle).address.absoluteString.contains("prompt=consent"))
        listener.cancel()
        rejects(.cancelled){ _=try listener.receive(flow) }
    }

    func requests(accounts:Accounts,handle:String)throws {
        check(BoundedTransfer.limits(.deep)==(180,210))
        check(BoundedTransfer.limits(.responses)==(40,88))
        check(BoundedTransfer.limits(.token)==(40,15))
        var job:JSON=["provider":"chatgpt","model":"test","prompt":"Sample JSON","instructions":"Text",
                      "json":true,"maximum":1024]
        let models:[JSON]=[["slug":"demo","visibility":"list","supported_reasoning_levels":[["effort":"low"],["effort":"xhigh"],["effort":"bogus"]]],
                           ["slug":"auto","visibility":"list"],["slug":"unused","visibility":"hide"]]
        let choices=try ProviderProtocol.models(data(["models":models]))
        check(choices.count==2 && choices[0]["efforts"]=="low,xhigh" && choices[1]["efforts"]=="")
        var thinking=job
        thinking["effort"]="xhigh"
        let request=try ProviderProtocol.object(ProviderProtocol.payload(thinking,deep:false))
        check((request["reasoning"] as? JSON)?["effort"] as? String=="xhigh")
        thinking["effort"]="invalid"
        rejects(.model){ _=try ProviderProtocol.payload(thinking,deep:false) }
        let open=try ProviderProtocol.object(ProviderProtocol.payload(job,deep:false))
        check(Set(open.keys)==Set(["instructions","input","model","stream","store"]))
        check(open["stream"] as? Bool==true && open["store"] as? Bool==false)
        func event(_ obj:JSON)throws->String {
            "data: "+String(decoding:try data(obj),as:UTF8.self)+"\r\n\r\n"
        }
        let delta=try event(["type":"response.output_text.delta","delta":"Hi"])
        let done=try event(["type":"response.completed","response":["status":"completed","usage":["input_tokens":100,"output_tokens":14]] as JSON])
        reply=Data((delta+done).utf8)
        let answer=accounts.infer(job,handle:handle)
        check(answer["text"] as? String=="Hi" && (answer["usage"] as? JSON)?["output"] as? Int==14)
        rejects(.interrupted){ _=try ProviderProtocol.openAIResult(Data(delta.utf8)) }
        let failure=try event(["type":"response.failed","response":["error":["code":"subscription_sharing_usage_limit_exceeded"]]])
        rejects(.quota){ _=try ProviderProtocol.openAIResult(Data((delta+failure).utf8)) }
        let incomplete=try event(["type":"response.incomplete"])
        rejects(.invalid){ _=try ProviderProtocol.openAIResult(Data((delta+incomplete).utf8)) }
        let capped=try event(["type":"response.incomplete","response":["usage":["input_tokens":20,"output_tokens":12]]])
        let used=try ProviderProtocol.openAIResult(Data((delta+capped).utf8))
        check(used["error"] as? String=="invalid" && (used["usage"] as? JSON)?["output"] as? Int==12)
        check(ProviderFailure.status(429,["code":"rate_limit_exceeded"]) == .throttled)
        check(ProviderFailure.status(429,["code":"insufficient_quota"]) == .quota)
        check(ProviderFailure.status(429,deep:true) == .throttled && ProviderFailure.status(402,deep:true) == .billing)
        for (code,kind) in [(400,ProviderFailure.model),(401,.login),(402,.billing),(403,.permission),(429,.quota),(503,.unavailable)] {
            check(ProviderFailure.status(code)==kind)
        }
        for api in [APIService.openai,.claude,.gemini] {
            var call=job
            call["provider"]=api.rawValue
            call["model"]=api.models[0]
            let prefix=api == .gemini ? "AIza":api == .claude ? "sk-ant-api03-":"sk-proj-"
            let fake=prefix+String(repeating:"q",count:28)
            let baseline=calls
            check(accounts.infer(call,handle:handle)["unsent"] as? Bool==true && calls==baseline)
            try accounts.saveKey(api,fake)
            check(try accounts.keyStatus()[api.rawValue]==true)
            let body=try ProviderProtocol.payload(call,deep:false)
            let object=try ProviderProtocol.object(body)
            let req=try BoundedTransfer.request(api.endpoint,fake,body,"application/json")
            check(!(req.url?.absoluteString.contains(fake) ?? true) && !String(decoding:body,as:UTF8.self).contains(fake))
            if api == .openai {
                check(req.value(forHTTPHeaderField:"Authorization")=="Bearer "+fake)
                check(object["max_output_tokens"] as? Int==1024 && object["store"] as? Bool==false)
                reply=Data((delta+done).utf8)
            } else if api == .claude {
                check(req.value(forHTTPHeaderField:"x-api-key")==fake && req.value(forHTTPHeaderField:"Authorization")==nil)
                check(req.value(forHTTPHeaderField:"anthropic-version")=="2023-06-01" && object["max_tokens"] as? Int==1024)
                reply=try data(["type":"message","role":"assistant","stop_reason":"end_turn",
                    "content":[["type":"text","text":"Hi"]],"usage":["input_tokens":100,"output_tokens":14]])
            } else {
                check(req.value(forHTTPHeaderField:"x-goog-api-key")==fake && req.value(forHTTPHeaderField:"Authorization")==nil)
                check((object["generationConfig"] as? JSON)?["maxOutputTokens"] as? Int==1024 && object["model"]==nil)
                let parts:[JSON]=[["thought":true,"text":"internal"],["text":"Hi"]]
                let content:JSON=["role":"model","parts":parts]
                let candidate:JSON=["content":content,"finishReason":"STOP"]
                reply=try data(["candidates":[candidate],"usageMetadata":["promptTokenCount":100,"totalTokenCount":114]])
            }
            let result=accounts.infer(call,handle:"")
            check(result["text"] as? String=="Hi" && (result["usage"] as? JSON)?["output"] as? Int==14)
            check(calls==baseline+1)
            call["model"]="deepseek-flash"
            check(accounts.infer(call,handle:"")["unsent"] as? Bool==true && calls==baseline+1)
            try accounts.saveKey(api,nil)
            check(try accounts.keyStatus()[api.rawValue]==false)
        }
        rejects(.login){ try accounts.saveKey(.claude,"sk-proj-"+String(repeating:"x",count:32)) }
        rejects(.login){ try accounts.saveKey(.deepseek,"sk-ant-api03-"+String(repeating:"x",count:32)) }
        job["provider"]="deepseek"
        job["model"]="deepseek-flash"
        var deeper=job
        deeper["maximum"]=8192
        for level in ["low","high","max"] {
            deeper["effort"]=level
            let deepBody=try ProviderProtocol.object(ProviderProtocol.payload(deeper,deep:true))
            check((deepBody["thinking"] as? JSON)?["type"] as? String=="enabled" && deepBody["reasoning_effort"] as? String==level)
        }
        deeper["effort"]="medium"
        rejects(.model){ _=try ProviderProtocol.payload(deeper,deep:true) }
        let deep=try ProviderProtocol.object(ProviderProtocol.payload(job,deep:true))
        check((deep["thinking"] as? JSON)?["type"] as? String=="disabled")
        check(deep["max_tokens"] as? Int==1024 && deep["stream"] as? Bool==false)
        check((deep["response_format"] as? JSON)?["type"] as? String=="json_object")
        let count=calls
        check(accounts.infer(job,handle:"")["unsent"] as? Bool==true && calls==count)
        try accounts.deepKey("sk-"+String(repeating:"x",count:28))
        reply=try data(["choices":[["finish_reason":"stop","message":["content":"Đã xong","reasoning_content":"unpublished"]] as JSON],
                        "usage":["prompt_tokens":1300,"prompt_cache_hit_tokens":600,"completion_tokens":88]])
        let text=accounts.infer(job,handle:"")
        check(text["text"] as? String=="Đã xong" && (text["usage"] as? JSON)?["hit"] as? Int==600)
        check(!String(describing:text).contains("unpublished"))
        check(calls==count+1)
        let partial=try ProviderProtocol.deepResult(data(["choices":[["finish_reason":"length","message":["content":"partial","reasoning_content":"unpublished"]] as JSON],
                        "usage":["prompt_tokens":1300,"completion_tokens":8192]]))
        check(partial["error"] as? String=="length" && (partial["usage"] as? JSON)?["output"] as? Int==8192)
        check(partial["text"]==nil && !String(describing:partial).contains("unpublished"))
        try accounts.deepKey(nil)
        check(try !accounts.hasDeep())
        rejects(.invalid){ _=try ProviderProtocol.response("Sample",usage:["prompt_tokens":22,"completion_tokens":12,"prompt_cache_hit_tokens":50],deep:true) }
    }
}

@main struct Integration {
    static func main() {
        do {
            let f=try Fixtures()
            try f.run()
            print("Cloud adapters + OpenID + Telegram, synthetic/loopback only",f.tests,"assertions")
        } catch {
            print("Synthetic provider test failed",String(describing:type(of:error)))
            exit(1)
        }
    }
}
