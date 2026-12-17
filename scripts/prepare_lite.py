#!/usr/bin/env python3
"""Experimental Fit 3 privacy profile; never modifies Android security settings."""
from pathlib import Path
import argparse
import subprocess
import xml.etree.ElementTree as ET

BASE = "bbee6dbbc64717b4302a90092217c5e14d028d2c"
A = "{http://schemas.android.com/apk/res/android}"
T = "{http://schemas.android.com/tools}"
ET.register_namespace("android", A[1:-1])
ET.register_namespace("tools", T[1:-1])
PACKAGE = "nodomain.freeyourgadget.gadgetbridge"
ALLOWED = {"android.permission." + p for p in """BLUETOOTH BLUETOOTH_ADMIN BLUETOOTH_SCAN BLUETOOTH_CONNECT ACCESS_COARSE_LOCATION ACCESS_FINE_LOCATION SCHEDULE_EXACT_ALARM WAKE_LOCK REQUEST_IGNORE_BATTERY_OPTIMIZATIONS RECEIVE_BOOT_COMPLETED FOREGROUND_SERVICE FOREGROUND_SERVICE_CONNECTED_DEVICE FOREGROUND_SERVICE_DATA_SYNC FOREGROUND_SERVICE_SPECIAL_USE REQUEST_COMPANION_RUN_IN_BACKGROUND REQUEST_OBSERVE_COMPANION_DEVICE_PRESENCE VIBRATE POST_NOTIFICATIONS""".split()}
PERM_TAGS = {"uses-permission", "uses-permission-sdk-23", "uses-permission-sdk-m"}
BLOCKED = {".externalevents.NotificationListener", ".service.NotificationCollectorMonitorService"}

def patch(root):
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    if actual != BASE:
        raise SystemExit(f"Unexpected upstream commit: {actual}")
    path = root / "app/src/main/AndroidManifest.xml"
    tree = ET.parse(path, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    m = tree.getroot()
    for node in list(m):
        if node.tag in PERM_TAGS and node.get(A+"name") not in ALLOWED:
            name = node.get(A+"name")
            if not name:
                raise ValueError("Unnamed permission")
            node.attrib.clear()
            node.set(A+"name", name)
            node.set(T+"node", "remove")
            print("Remove:", name)
    app = m.find("application")
    if app is None:
        raise ValueError("Missing application")
    found = set()
    for node in app.findall("service"):
        name = node.get(A+"name")
        if name in BLOCKED:
            found.add(name)
            # This Lite variant does not relay notifications. Remove registration
            # completely; a disabled service still declares a sensitive binding.
            node.clear()
            node.set(A+"name", name)
            node.set(T+"node", "remove")
            print("Remove notification service registration:", name)
    if found != BLOCKED:
        raise ValueError(f"Unexpected notification service declarations: {found}")
    queries = m.find("queries")
    if queries is None:
        queries = ET.SubElement(m, "queries")
    if not any(n.get(A+"name") == "com.urbandroid.sleep" for n in queries.findall("package")):
        ET.SubElement(queries, "package", {A+"name": "com.urbandroid.sleep"})
    tree.write(path, encoding="utf-8", xml_declaration=True)

    java = root / "app/src/main/java/nodomain/freeyourgadget/gadgetbridge/util/PermissionsUtils.java"
    s = java.read_text(encoding="utf-8")
    anchor = "        return permissionsList;"
    if s.count(anchor) != 1:
        raise ValueError("Unexpected permission wizard implementation")
    requested = ["CUSTOM_PERM_IGNORE_BATT_OPTIM", "Manifest.permission.ACCESS_FINE_LOCATION",
                 "Manifest.permission.BLUETOOTH", "Manifest.permission.BLUETOOTH_ADMIN",
                 "Manifest.permission.BLUETOOTH_SCAN", "Manifest.permission.BLUETOOTH_CONNECT",
                 "Manifest.permission.POST_NOTIFICATIONS"]
    replacement = ("        // Fit 3 Lite: initial Bluetooth/background permissions only.\n"
                   "        permissionsList.removeIf(p -> !java.util.Arrays.asList(\n"
                   + ",\n".join("                "+p for p in requested)
                   + "\n        ).contains(p.permission()));\n" + anchor)
    java.write_text(s.replace(anchor, replacement), encoding="utf-8")
    print("DvLite sensor protocol and experimental opt-in left unchanged.")

def verify(path):
    root = ET.parse(path).getroot()
    if root.get("package") != PACKAGE:
        raise ValueError(f"Unexpected package: {root.get('package')}")
    perms = {n.get(A+"name") for n in root if n.tag in PERM_TAGS}
    # AndroidX WorkManager declares ACCESS_NETWORK_STATE to evaluate job constraints.
    # This normal permission cannot open network sockets; INTERNET remains forbidden.
    allowed = ALLOWED | {"android.permission.ACCESS_NETWORK_STATE", PACKAGE+".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"}
    unexpected = perms - allowed
    missing = {"android.permission.BLUETOOTH_SCAN", "android.permission.BLUETOOTH_CONNECT"} - perms
    app = root.find("application")
    if app is None:
        raise ValueError("Missing application")
    active = []
    sensitive_bindings = {
        "android.permission.BIND_NOTIFICATION_LISTENER_SERVICE",
        "android.permission.BIND_ACCESSIBILITY_SERVICE",
    }
    sensitive_actions = {
        "android.service.notification.NotificationListenerService",
        "android.accessibilityservice.AccessibilityService",
    }
    for component in app.iter():
        name = component.get(A+"name", "")
        declared = (component.get(A+"permission") in sensitive_bindings
                    or (component.tag == "service" and
                        (name in BLOCKED or any(name == PACKAGE+b for b in BLOCKED)))
                    or any(a.get(A+"name") in sensitive_actions
                           for a in component.findall("intent-filter/action")))
        if declared:
            active.append(name or component.tag)
    for declaration in root.findall("permission"):
        if declaration.get(A+"name") in sensitive_bindings:
            active.append(declaration.get(A+"name"))
    print("Final APK permissions:", *sorted(str(p) for p in perms), sep="\n")
    print("Unexpected:", sorted(str(p) for p in unexpected), "Missing:", sorted(missing), "Sensitive component declarations:", active)
    if unexpected or missing or active or app.get(A+"debuggable") == "true":
        raise SystemExit("FAIL: manifest gate; review required. Do not distribute or install.")
    print("PASS: selected manifest privacy checks. Not a complete security audit.")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("patch"); a.add_argument("source", type=Path)
    a = sub.add_parser("verify"); a.add_argument("manifest", type=Path)
    args = p.parse_args()
    patch(args.source) if args.command == "patch" else verify(args.manifest)
