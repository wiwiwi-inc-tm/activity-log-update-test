import time
import sys
import pyatspi


def find(node):
    if node.name == "Export Markdown" and node.getRole() == pyatspi.ROLE_PUSH_BUTTON:
        return node
    for child in node:
        if child is None:
            continue
        result = find(child)
        if result is not None:
            return result
    return None

until = time.monotonic() + 8
while time.monotonic() < until:
    try:
        button = find(pyatspi.Registry.getDesktop(0))
        if button is not None and button.queryAction().doAction(0):
            print("Activated Export Markdown through AT-SPI")
            sys.exit(0)
    except (RuntimeError, NotImplementedError):
        pass
    time.sleep(.25)
sys.exit(1)
