import Foundation
import Security
import CryptoKit

private let traceService="local.trace.mt5.ai"
protocol SecretStore {
    func get(_ key:String)throws->Data?
    func put(_ key:String,_ data:Data?)throws
}

struct LocalKeychain:SecretStore {
    private func base(_ key:String)->[String:Any] {
        [kSecClass as String:kSecClassGenericPassword,
         kSecAttrService as String:traceService,kSecAttrAccount as String:key,
         kSecAttrSynchronizable as String:false]
    }
    func get(_ key:String)throws->Data? {
        var q=base(key)
        q[kSecReturnData as String]=true
        q[kSecMatchLimit as String]=kSecMatchLimitOne
        var value:CFTypeRef?
        let status=SecItemCopyMatching(q as CFDictionary,&value)
        if status==errSecItemNotFound { return nil }
        guard status==errSecSuccess,let data=value as? Data else { throw ProviderFailure.login }
        return data
    }
    func put(_ key:String,_ data:Data?)throws {
        var q=base(key)
        guard let data=data else {
            let s=SecItemDelete(q as CFDictionary)
            guard s==errSecSuccess || s==errSecItemNotFound else { throw ProviderFailure.login }
            return
        }
        let attrs=[kSecValueData as String:data]
        var status=SecItemUpdate(q as CFDictionary,attrs as CFDictionary)
        if status==errSecItemNotFound {
            q[kSecValueData as String]=data
            status=SecItemAdd(q as CFDictionary,nil)
        }
        guard status==errSecSuccess else { throw ProviderFailure.login }
    }
}

struct VerifiedAccount:Codable {
    let client:String
    let subject:String
    var email:String?
    var handle:String
    var label:String
    var hasPlan:Bool
}

struct SessionTokens:Codable {
    var access:String
    var refresh:String?
    var hint:String
    var scopes:[String]
    var expires:TimeInterval
    var earliest:TimeInterval
    var canUsePlan:Bool { scopes.contains("chatgpt.tokens.use.direct") && scopes.contains("resource.invoke") }
    init(_ raw:JSON,previous:SessionTokens?=nil,now:TimeInterval=Date().timeIntervalSince1970)throws {
        guard let accessToken=raw["access_token"] as? String,!accessToken.isEmpty,
              let expiresIn=raw["expires_in"] as? Int,expiresIn>0,
              (raw["token_type"] as? String)?.lowercased()=="bearer",
              let id=raw["id_token"] as? String ?? previous?.hint else { throw ProviderFailure.login }
        let scope=(raw["scope"] as? String)?.components(separatedBy:" ") ?? previous?.scopes ?? []
        let latest=raw["refresh_token"] as? String
        if previous != nil && (latest ?? "").isEmpty { throw ProviderFailure.login }
        access=accessToken
        refresh=latest
        hint=id
        scopes=scope
        expires=now+Double(expiresIn)
        earliest=(raw["earliest_refresh_at"] as? NSNumber)?.doubleValue ?? 0
    }
}

enum OIDC {
    static let authority="https://auth.openai.com"
    static let resource="https://api.openai.com/v1"
    static let registering="dynamic_agent_client"

    static func random()throws->String {
        var bytes=[UInt8](repeating:0,count:32)
        guard SecRandomCopyBytes(kSecRandomDefault,bytes.count,&bytes)==errSecSuccess else { throw ProviderFailure.invalid }
        return encode(Data(bytes))
    }
    static func encode(_ data:Data)->String {
        data.base64EncodedString().replacingOccurrences(of:"/",with:"_").replacingOccurrences(of:"+",with:"-").replacingOccurrences(of:"=",with:"")
    }
    static func decode(_ value:String)throws->Data {
        let s=value.replacingOccurrences(of:"_",with:"/").replacingOccurrences(of:"-",with:"+")
        guard let bytes=Data(base64Encoded:s+String(repeating:"=",count:(4-s.count%4)%4)),!bytes.isEmpty,
              encode(bytes)==value else { throw ProviderFailure.login }
        return bytes
    }
    static func form(_ values:[String:String])->Data {
        func escape(_ value:String)->String {
            value.addingPercentEncoding(withAllowedCharacters:CharacterSet(charactersIn:"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~")) ?? ""
        }
        return Data(values.keys.sorted().map{escape($0)+"="+escape(values[$0] ?? "")}.joined(separator:"&").utf8)
    }

    // Security.framework imports RSA public keys in PKCS#1 DER form. The key comes from OpenAI JWKS.
    private static func field(_ tag:UInt8,_ value:Data)->Data {
        var v=value
        if tag==2,let b=v.first,b>=128 { v.insert(0,at:0) }
        let n=v.count
        var prefix=Data([tag])
        if n<128 { prefix.append(UInt8(n)) }
        else if n<256 { prefix.append(contentsOf:[0x81,UInt8(n)]) }
        else { prefix.append(contentsOf:[0x82,UInt8(n>>8),UInt8(n&255)]) }
        return prefix+v
    }
    static func verify(_ idToken:String,keys:JSON,client:String,nonce:String?,now:TimeInterval=Date().timeIntervalSince1970)throws -> (String,String?) {
        let parts=idToken.components(separatedBy:".")
        guard parts.count==3,idToken.utf8.count<32768 else { throw ProviderFailure.login }
        let header=try ProviderProtocol.object(decode(parts[0]))
        guard header["alg"] as? String=="RS256",header["crit"]==nil,let kid=header["kid"] as? String,!kid.isEmpty,
              let all=keys["keys"] as? [JSON],let jwk=all.first(where:{$0["kid"] as? String==kid}),
              jwk["kty"] as? String=="RSA",(jwk["use"] as? String ?? "sig")=="sig",
              (jwk["alg"] as? String ?? "RS256")=="RS256",let n=jwk["n"] as? String,let e=jwk["e"] as? String
              else { throw ProviderFailure.login }
        let modulus=try decode(n),exponent=try decode(e)
        guard (256...1024).contains(modulus.count),exponent.count<=8 else { throw ProviderFailure.login }
        let der=field(48,field(2,modulus)+field(2,exponent))
        let cfg:[String:Any]=[kSecAttrKeyType as String:kSecAttrKeyTypeRSA,kSecAttrKeyClass as String:kSecAttrKeyClassPublic]
        guard let key=SecKeyCreateWithData(der as CFData,cfg as CFDictionary,nil),
              SecKeyVerifySignature(key,.rsaSignatureMessagePKCS1v15SHA256,
                Data((parts[0]+"."+parts[1]).utf8) as CFData,try decode(parts[2]) as CFData,nil) else { throw ProviderFailure.login }
        let c=try ProviderProtocol.object(decode(parts[1]))
        let aud=(c["aud"] as? [String]) ?? [c["aud"] as? String ?? ""]
        let authorized=c["azp"] as? String
        guard c["iss"] as? String==authority,aud.contains(client),!client.isEmpty,
              (authorized==client || (authorized==nil && aud.count==1)),
              let expire=c["exp"] as? NSNumber,expire.doubleValue>now,
              ((c["nbf"] as? NSNumber)?.doubleValue ?? 0)<=now+30,
              ((c["iat"] as? NSNumber)?.doubleValue ?? 0)<=now+30,
              (nonce==nil || (c["nonce"] as? String)==nonce),let subject=c["sub"] as? String,!subject.isEmpty else {
            throw ProviderFailure.login
        }
        return (subject,c["email"] as? String)
    }
}

struct SignInAttempt {
    let state:String
    let nonce:String
    let verifier:String
    let redirect:String
    let client:String?
    let address:URL

    init(host:String,port:UInt16,account:VerifiedAccount?,hint:String?,consent:Bool=false)throws {
        state=try OIDC.random()
        nonce=try OIDC.random()
        verifier=try OIDC.random()
        redirect="http://127.0.0.1:\(port)/auth/callback"
        client=account?.client
        var q=["response_type":"code","scope":"openid profile email offline_access resource.invoke chatgpt.tokens.use.direct",
               "resource":OIDC.resource,"redirect_uri":redirect,"client_id":client ?? OIDC.registering,
               "state":state,"nonce":nonce,"code_challenge_method":"S256","ext_agent_host_id":host,
               "code_challenge":OIDC.encode(Data(SHA256.hash(data:Data(verifier.utf8))))]
        if account==nil { q["agent_name_hint"]="TRACE" }
        else if let value=hint,!value.isEmpty { q["id_token_hint"]=value }
        if consent { q["prompt"]="consent" }
        guard let url=URL(string:OIDC.authority+"/api/accounts/authorize?"+String(decoding:OIDC.form(q),as:UTF8.self)) else {
            throw ProviderFailure.invalid
        }
        address=url
    }

    func exchange(_ path:String)throws ->(String,Data) {
        guard path.hasPrefix("/auth/callback?"),let parts=URLComponents(string:path),parts.fragment==nil,
              parts.path=="/auth/callback",let pairs=parts.queryItems,Set(pairs.map{$0.name}).count==pairs.count else {
            throw ProviderFailure.invalid
        }
        let params=Dictionary(uniqueKeysWithValues:pairs.map{($0.name,$0.value ?? "")})
        guard params["state"]==state else { throw ProviderFailure.invalid }
        if params["error"] != nil { throw ProviderFailure.cancelled }
        guard let code=params["code"],!code.isEmpty,let issued=params["client_id"] ?? client,
              issued != OIDC.registering,client==nil || client==issued,
              issued.range(of:"^[A-Za-z0-9._-]{1,200}$",options:.regularExpression) != nil else { throw ProviderFailure.login }
        return (issued,OIDC.form(["grant_type":"authorization_code","code":code,"client_id":issued,
                       "code_verifier":verifier,"resource":OIDC.resource,"redirect_uri":redirect]))
    }
}
