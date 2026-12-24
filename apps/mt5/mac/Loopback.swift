import Foundation
import Darwin

/// A short-lived OAuth redirect receiver, available only on IPv4 loopback during user sign-in.
final class LoginLoopback {
    let port:UInt16
    private let socketFD:Int32
    private let lock=NSLock()
    private var stop=false

    init()throws {
        let fd=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP)
        guard fd>=0 else { throw ProviderFailure.unavailable }
        var local=sockaddr_in()
        local.sin_family=sa_family_t(AF_INET)
        local.sin_len=UInt8(MemoryLayout<sockaddr_in>.size)
        local.sin_addr.s_addr=inet_addr("127.0.0.1")
        var size=socklen_t(MemoryLayout<sockaddr_in>.size)
        let bound=withUnsafeMutablePointer(to:&local) { addr in
            addr.withMemoryRebound(to:sockaddr.self,capacity:1) { pointer in
                Darwin.bind(fd,pointer,size)==0 && listen(fd,3)==0 && getsockname(fd,pointer,&size)==0
            }
        }
        guard bound,fcntl(fd,F_SETFL,O_NONBLOCK)==0,fcntl(fd,F_SETFD,FD_CLOEXEC)==0 else {
            Darwin.close(fd);throw ProviderFailure.unavailable
        }
        socketFD=fd
        port=UInt16(bigEndian:local.sin_port)
    }
    deinit { Darwin.close(socketFD) }
    func cancel() { lock.lock();stop=true;lock.unlock() }
    var cancelled:Bool { lock.lock();defer { lock.unlock() };return stop }

    private func waitForData(_ fd:Int32,timeout:Int32)->Bool {
        var value=pollfd(fd:fd,events:Int16(POLLIN),revents:0)
        return poll(&value,1,timeout)>0 && value.revents & Int16(POLLIN) != 0
    }

    private func readPath(_ fd:Int32)->String? {
        let end=ProcessInfo.processInfo.systemUptime+2
        var raw=Data()
        var buf=[UInt8](repeating:0,count:4096)
        while !cancelled && raw.count<32768 && ProcessInfo.processInfo.systemUptime<end {
            guard waitForData(fd,timeout:250) else { continue }
            let n=recv(fd,&buf,buf.count,0)
            guard n>0 else { break }
            raw.append(contentsOf:buf.prefix(n))
            guard let header=String(data:raw,encoding:.utf8),header.contains("\r\n\r\n") else { continue }
            let lines=header.components(separatedBy:"\r\n")
            let parts=lines[0].split(separator:" ")
            let hosts=lines.filter{$0.lowercased().hasPrefix("host:")}
            guard parts.count==3,parts[0]=="GET",parts[2]=="HTTP/1.1",
                  hosts.count==1,hosts[0].dropFirst(5).trimmingCharacters(in:.whitespaces)=="127.0.0.1:\(port)" else { return nil }
            return String(parts[1])
        }
        return nil
    }

    private func finish(_ fd:Int32,valid:Bool) {
        let status=valid ? "200 OK":"400 Bad Request"
        let body=valid ? "TRACE đã nhận phản hồi. Hãy quay lại ứng dụng để xem kết quả và đóng thẻ này." :
            "TRACE không nhận được xác nhận hợp lệ. Hãy quay lại ứng dụng."
        let data="HTTP/1.1 \(status)\r\nCache-Control: no-store\r\nReferrer-Policy: no-referrer\r\nContent-Type: text/plain; charset=UTF-8\r\nContent-Security-Policy: default-src 'none'\r\nConnection: close\r\nContent-Length: \(body.utf8.count)\r\n\r\n"+body
        var yes:Int32=1
        _=setsockopt(fd,SOL_SOCKET,SO_NOSIGPIPE,&yes,socklen_t(MemoryLayout<Int32>.size))
        _=data.withCString{Darwin.send(fd,$0,strlen($0),0)}
    }

    func receive(_ attempt:SignInAttempt,seconds:Double=180)throws -> (String,Data) {
        let end=ProcessInfo.processInfo.systemUptime+seconds
        while !cancelled && ProcessInfo.processInfo.systemUptime<end {
            guard waitForData(socketFD,timeout:250) else { continue }
            let fd=accept(socketFD,nil,nil)
            if fd<0 { continue }
            defer { Darwin.close(fd) }
            _=fcntl(fd,F_SETFD,FD_CLOEXEC)
            _=fcntl(fd,F_SETFL,O_NONBLOCK)
            guard let path=readPath(fd) else { finish(fd,valid:false);continue }
            do {
                let result=try attempt.exchange(path)
                finish(fd,valid:true)
                return result
            } catch ProviderFailure.invalid {
                finish(fd,valid:false)
            } catch {
                finish(fd,valid:false)
                throw error
            }
        }
        throw ProviderFailure.cancelled
    }
}
