import AppKit
import ApplicationServices

let pid = pid_t(CommandLine.arguments[1])!
let button = CommandLine.arguments[2]
let target = AXUIElementCreateApplication(pid)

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
    for key in ["AXWindows", "AXSheets", "AXChildren"] {
        for child in attribute(node, key) as? [AXUIElement] ?? [] {
            if let result = find(child, depth: depth + 1) { return result }
        }
    }
    return nil
}
if let control = find(target, depth: 0) {
    let result = AXUIElementPerformAction(control, "AXPress" as CFString)
    print("AX action \(button), status \(result.rawValue)")
    exit(result == .success ? 0 : 1)
}
exit(1)
