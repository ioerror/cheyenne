import AppKit
import Network
import WebKit

class Handler: NSObject, WKURLSchemeHandler, WKScriptMessageHandler, WKNavigationDelegate {
    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        let request = task.request
        let url = request.url!
        let body = url.path == "/" ? try! String(contentsOfFile: CommandLine.arguments[2], encoding: .utf8) : "saved"
        let mime = url.path == "/" ? "text/html" : "text/plain"
        if request.httpMethod == "POST" {
            print("Custom POST bytes", request.httpBody?.count ?? 0)
        }
        let data = Data(body.utf8)
        task.didReceive(URLResponse(url: url, mimeType: mime, expectedContentLength: data.count, textEncodingName: "utf-8"))
        task.didReceive(data)
        task.didFinish()
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        print("Browser result", message.body)
        NSApp.terminate(nil)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        print("Load failed", (error as NSError).code)
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let handler = Handler()
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
config.userContentController.add(handler, name: "result")
let path = CommandLine.arguments[1]
let custom = path == "scheme"
print("WebKit handles HTTP", WKWebView.handlesURLScheme("http"))
if custom {
    config.setURLSchemeHandler(handler, forURLScheme: "cheyenne")
} else {
    let proxy = ProxyConfiguration(httpCONNECTProxy: .unix(path: path), tlsOptions: nil)
    config.websiteDataStore.proxyConfigurations = [proxy]
}
let view = WKWebView(frame: NSRect(x: 0, y: 0, width: 900, height: 600), configuration: config)
view.navigationDelegate = handler
let address = custom ? "cheyenne://localhost/" : "http://127.0.0.1:8642/"
view.load(URLRequest(url: URL(string: address)!))
DispatchQueue.main.asyncAfter(deadline: .now() + 15) {
    print("WebKit timeout")
    NSApp.terminate(nil)
}
app.run()
