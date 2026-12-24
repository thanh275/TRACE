import Foundation

// Test the real archive reader in an ephemeral session. Intercept every URL.
private final class ArchiveFixture: URLProtocol {
    static var status = 404
    static var paths = [String]()
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}
    override func startLoading() {
        let url = request.url!
        precondition(url.host == "data.binance.vision")
        Self.paths.append(url.path)
        let response = HTTPURLResponse(url: url, statusCode: Self.status, httpVersion: nil, headerFields: nil)!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocolDidFinishLoading(self)
    }
}

@main struct ArchiveBoundary {
    static func main() async throws {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [ArchiveFixture.self]
        let session = URLSession(configuration: config)
        defer { session.invalidateAndCancel() }
        for status in [404, 429, 403, 500] {
            ArchiveFixture.status = status
            ArchiveFixture.paths.removeAll()
            do {
                _ = try await ContractData.archive(1582934400, session: session)
                fatalError("Missing archive must not be accepted")
            } catch let error as HTTPError {
                precondition(error.status == status)
            }
            var expected = ["/data/futures/um/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-2020-02.zip.CHECKSUM"]
            if status == 404 {
                expected.append("/data/futures/um/daily/klines/BTCUSDT/1m/BTCUSDT-1m-2020-02-29.zip.CHECKSUM")
            }
            precondition(ArchiveFixture.paths == expected)
        }
        print("OK offline USD-M month boundary, leap day and retry limits")
    }
}
