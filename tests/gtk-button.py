import sys
import time

import pyatspi


def find_button(element, name):
    if element.getRoleName() == "push button" and element.name == name:
        return element
    for child in element:
        if child is None:
            continue
        found = find_button(child, name)
        if found is not None:
            return found
    return None


name = sys.argv[1]
for _ in range(50):
    try:
        for app in pyatspi.Registry.getDesktop(0):
            if app is None:
                continue
            for window in app:
                if window is not None and window.name == "Update Activity Log":
                    button = find_button(window, name)
                    if button is not None and button.queryAction().doAction(0):
                        sys.exit(0)
    except (AttributeError, RuntimeError):
        pass
    time.sleep(0.2)
sys.exit(f"GTK action unavailable for {name!r}")
