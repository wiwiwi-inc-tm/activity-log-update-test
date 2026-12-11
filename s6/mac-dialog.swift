import AppKit
import ApplicationServices

let pid = pid_t(CommandLine.arguments[1])!
let button = CommandLine.arguments[2]
guard AXIsProcessTrusted() else {
    print("Accessibility trust unavailable")
    exit(2)
}
let application = NSRunningApplication(processIdentifier: pid)
_ = application?.unhide()
_ = application?.activate(options: [])
let target = AXUIElementCreateApplication(pid)
AXUIElementSetAttributeValue(target, "AXFrontmost" as CFString, kCFBooleanTrue)

func attribute(_ item: AXUIElement, _ key: String) -> CFTypeRef? {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(item, key as CFString, &value) == .success else {
        return nil
    }
    return value
}
func find(_ node: AXUIElement, depth: Int) -> AXUIElement? {
    guard depth < 8 else { return nil }
    if attribute(node, "AXRole") as? String == "AXButton",
       attribute(node, "AXTitle") as? String == button {
        return node
    }
    for key in ["AXFocusedWindow", "AXMainWindow", "AXFocusedUIElement"] where depth == 0 {
        if let value = attribute(node, key), CFGetTypeID(value) == AXUIElementGetTypeID() {
            let child = unsafeBitCast(value, to: AXUIElement.self)
            AXUIElementPerformAction(child, "AXRaise" as CFString)
            if let result = find(child, depth: depth + 1) { return result }
        }
    }
    for key in ["AXWindows", "AXSheets", "AXChildren"] {
        for child in attribute(node, key) as? [AXUIElement] ?? [] {
            if let result = find(child, depth: depth + 1) { return result }
        }
    }
    return nil
}
if button == "dump" {
    func dump(_ root: AXUIElement, depth: Int) {
        guard depth < 5 else { return }
        let role = attribute(root, "AXRole") as? String ?? "?"
        let title = attribute(root, "AXTitle") as? String ?? ""
        print(String(repeating: " ", count: depth) + role + " " + title)
        for key in ["AXWindows", "AXSheets", "AXChildren"] {
            for child in attribute(root, key) as? [AXUIElement] ?? [] {
                dump(child, depth: depth + 1)
            }
        }
    }
    dump(target, depth: 0)
    exit(0)
}
if let control = find(target, depth: 0) {
    let result = AXUIElementPerformAction(control, "AXPress" as CFString)
    print("AX action \(button), status \(result.rawValue)")
    exit(result == .success ? 0 : 1)
}
exit(1)
