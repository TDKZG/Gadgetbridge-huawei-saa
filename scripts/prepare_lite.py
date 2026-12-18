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
NOTIFICATION_LISTENER = PACKAGE + ".externalevents.NotificationListener"
NOTIFICATION_MONITOR = PACKAGE + ".service.NotificationCollectorMonitorService"
NOTIFICATION_BIND = "android.permission.BIND_NOTIFICATION_LISTENER_SERVICE"
NOTIFICATION_ACTION = "android.service.notification.NotificationListenerService"
ACCESSIBILITY_BIND = "android.permission.BIND_ACCESSIBILITY_SERVICE"
ACCESSIBILITY_ACTION = "android.accessibilityservice.AccessibilityService"


def component_name(name):
    if name.startswith("."):
        return PACKAGE + name
    return name if "." in name else PACKAGE + "." + name


def component_actions(component):
    return {action.get(A+"name") for action in component.findall("intent-filter/action")}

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
    # Restore native notification forwarding. The listener remains protected by
    # Android's system-only binding permission; the user grants access separately
    # in Android settings. Do not add it to the initial permissions wizard.
    listeners = [n for n in app.findall("service")
                 if component_name(n.get(A+"name", "")) == NOTIFICATION_LISTENER]
    monitors = [n for n in app.findall("service")
                if component_name(n.get(A+"name", "")) == NOTIFICATION_MONITOR]
    if (len(listeners) != 1 or len(monitors) != 1
            or listeners[0].get(A+"permission") != NOTIFICATION_BIND
            or component_actions(listeners[0]) != {NOTIFICATION_ACTION}
            or listeners[0].get(A+"exported") != "false"):
        raise ValueError("Unexpected upstream notification service declarations")
    # Keep the optional upstream recovery monitor strictly internal.
    monitors[0].set(A+"exported", "false")
    print("Keep optional notification listener and internal recovery monitor")
    queries = m.find("queries")
    if queries is None:
        queries = ET.SubElement(m, "queries")
    if not any(n.get(A+"name") == "com.urbandroid.sleep" for n in queries.findall("package")):
        ET.SubElement(queries, "package", {A+"name": "com.urbandroid.sleep"})
    # Allow listing launchable apps in the notification selection UI without
    # requesting QUERY_ALL_PACKAGES (other invisible apps stay invisible).
    launcher_query = ET.SubElement(queries, "intent")
    ET.SubElement(launcher_query, "action", {A+"name": "android.intent.action.MAIN"})
    ET.SubElement(launcher_query, "category", {A+"name": "android.intent.category.LAUNCHER"})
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
    patch_find_phone_audio(root)
    print("DvLite sensor protocol and experimental opt-in left unchanged.")


def patch_find_phone_audio(root):
    """Import one user-selected audio document privately; no broad media permission."""
    activities = root / "app/src/main/java/nodomain/freeyourgadget/gadgetbridge/activities"
    patches = {
        "NotificationManagementActivity.java": [
        ("import android.content.Intent;\n", "import android.app.Activity;\nimport android.content.Context;\nimport android.content.Intent;\nimport android.database.Cursor;\nimport android.media.MediaPlayer;\nimport android.os.Handler;\nimport android.os.Looper;\nimport android.provider.OpenableColumns;\nimport android.widget.Toast;\nimport androidx.appcompat.app.AlertDialog;\n\nimport java.io.File;\nimport java.io.FileInputStream;\nimport java.io.FileOutputStream;\nimport java.io.IOException;\nimport java.io.InputStream;\nimport java.util.concurrent.atomic.AtomicBoolean;\n"),
        ("    private static final int RINGTONE_REQUEST_CODE = 4712;\n", "    private static final int RINGTONE_REQUEST_CODE = 4712;\n    static final String LOCAL_PING_TONE = \"fit3lite:custom-local-audio\";\n    private static final String LOCAL_PING_NAME = \"fit3lite_ping_tone_name\";\n    private static final long MAX_TONE_BYTES = 20L * 1024 * 1024;\n    private static final AtomicBoolean IMPORTING = new AtomicBoolean(false);\n\n    static File localPingToneFile(Context context) {\n        return new File(context.getFilesDir(), \"fit3-lite-ping-tone.audio\");\n    }\n"),
        ("                    // This fails on some ROMs. The actual implementation falls-back to an internal ping tone\n                    preference.setSummary(RingtoneManager.getRingtone(requireContext(), Uri.parse(prefs.getString(GBPrefs.PING_TONE, DEFAULT_RINGTONE_URI))).getTitle(requireContext()));", "                    final String selected = prefs.getString(GBPrefs.PING_TONE, DEFAULT_RINGTONE_URI);\n                    if (LOCAL_PING_TONE.equals(selected)) {\n                        preference.setSummary(prefs.getString(LOCAL_PING_NAME, \"Custom audio file\"));\n                    } else if (DEFAULT_RINGTONE_URI.equals(selected)) {\n                        preference.setSummary(\"Phone's default ringtone\");\n                    } else {\n                        // Compatibility with a ringtone selected in an older version.\n                        final android.media.Ringtone ringtone = RingtoneManager.getRingtone(requireContext(), Uri.parse(selected));\n                        preference.setSummary(ringtone != null ? ringtone.getTitle(requireContext()) : \"Select audio file or default\");\n                    }"),
        ("            pref.setOnPreferenceClickListener(preference -> {\n                final Intent intent = new Intent(RingtoneManager.ACTION_RINGTONE_PICKER);\n                intent.putExtra(RingtoneManager.EXTRA_RINGTONE_TITLE, \"Set Ping tone\");\n                intent.putExtra(RingtoneManager.EXTRA_RINGTONE_SHOW_SILENT, false);\n                intent.putExtra(RingtoneManager.EXTRA_RINGTONE_SHOW_DEFAULT, true);\n                intent.putExtra(RingtoneManager.EXTRA_RINGTONE_TYPE, RingtoneManager.TYPE_ALL);\n                startActivityForResult(intent, RINGTONE_REQUEST_CODE);\n                return true;\n            });", "            onSharedPreferenceChanged(pref);\n            pref.setOnPreferenceClickListener(preference -> {\n                if (IMPORTING.get()) {\n                    Toast.makeText(requireContext(), \"Audio import in progress\", Toast.LENGTH_SHORT).show();\n                    return true;\n                }\n                new AlertDialog.Builder(requireContext())\n                        .setTitle(\"Find phone sound\")\n                        .setItems(new String[]{\"Choose audio file\", \"Use phone's default ringtone\"}, (dialog, which) -> {\n                            if (which == 0) {\n                                final Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);\n                                intent.addCategory(Intent.CATEGORY_OPENABLE);\n                                intent.setType(\"audio/*\");\n                                intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);\n                                try {\n                                    startActivityForResult(intent, RINGTONE_REQUEST_CODE);\n                                } catch (android.content.ActivityNotFoundException e) {\n                                    Toast.makeText(requireContext(), \"No audio file picker available\", Toast.LENGTH_LONG).show();\n                                }\n                            } else if (!IMPORTING.get()) {\n                                GBApplication.getPrefs().getPreferences().edit()\n                                        .putString(GBPrefs.PING_TONE, DEFAULT_RINGTONE_URI)\n                                        .remove(LOCAL_PING_NAME).apply();\n                                final File oldTone = localPingToneFile(requireContext());\n                                if (oldTone.exists() && !oldTone.delete()) {\n                                    LOG.warn(\"Could not remove previous private ping tone\");\n                                }\n                                onSharedPreferenceChanged(preference);\n                            }\n                        })\n                        .setNegativeButton(android.R.string.cancel, null)\n                        .show();\n                return true;\n            });"),
        ("        // TODO: Migrate this to ActivityResultContract\n        @Override\n        public void onActivityResult(final int requestCode, final int resultCode, final Intent intent) {\n            if (requestCode == RINGTONE_REQUEST_CODE && intent != null) {\n                if (intent.getExtras().getParcelable(RingtoneManager.EXTRA_RINGTONE_PICKED_URI) != null) {\n                    final Uri uri = intent.getExtras().getParcelable(RingtoneManager.EXTRA_RINGTONE_PICKED_URI);\n                    GBApplication.getPrefs()\n                            .getPreferences()\n                            .edit()\n                            .putString(GBPrefs.PING_TONE, uri.toString())\n                            .apply();\n                }\n            }\n        }", "        @Override\n        public void onActivityResult(final int requestCode, final int resultCode, final Intent intent) {\n            super.onActivityResult(requestCode, resultCode, intent);\n            if (requestCode != RINGTONE_REQUEST_CODE || resultCode != Activity.RESULT_OK\n                    || intent == null || intent.getData() == null) {\n                return;\n            }\n            final Uri uri = intent.getData();\n            if (!\"content\".equals(uri.getScheme()) || !IMPORTING.compareAndSet(false, true)) {\n                return;\n            }\n            final Context context = requireContext().getApplicationContext();\n            new Thread(() -> {\n                boolean success = false;\n                File temporary = null;\n                try {\n                    // The document picker grants access to this selected file only.\n                    // Copy it immediately; the ringtone keeps working after the grant expires.\n                    String name = \"Custom audio file\";\n                    try (Cursor cursor = context.getContentResolver().query(uri,\n                            new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {\n                        if (cursor != null && cursor.moveToFirst() && !cursor.isNull(0)) {\n                            name = cursor.getString(0);\n                        }\n                    } catch (Exception e) {\n                        LOG.debug(\"Selected document has no display name\");\n                    }\n                    if (name.length() > 160) {\n                        name = name.substring(0, 160);\n                    }\n                    temporary = File.createTempFile(\"fit3-tone-\", \".tmp\", context.getFilesDir());\n                    try (InputStream input = context.getContentResolver().openInputStream(uri);\n                         FileOutputStream output = new FileOutputStream(temporary)) {\n                        if (input == null) {\n                            throw new IOException(\"Unable to open selected audio\");\n                        }\n                        final byte[] buffer = new byte[16384];\n                        long total = 0;\n                        int count;\n                        while ((count = input.read(buffer)) != -1) {\n                            total += count;\n                            if (total > MAX_TONE_BYTES) {\n                                throw new IOException(\"Selected audio exceeds 20 MiB\");\n                            }\n                            output.write(buffer, 0, count);\n                        }\n                        if (total == 0) {\n                            throw new IOException(\"Empty audio file\");\n                        }\n                    }\n                    // Verify that Android can decode it before replacing the previous tone.\n                    final MediaPlayer validator = new MediaPlayer();\n                    try (FileInputStream input = new FileInputStream(temporary)) {\n                        validator.setDataSource(input.getFD());\n                        validator.prepare();\n                        if (validator.getDuration() <= 0) {\n                            throw new IOException(\"Selected audio has no duration\");\n                        }\n                    } finally {\n                        validator.release();\n                    }\n                    if (!temporary.renameTo(localPingToneFile(context))) {\n                        throw new IOException(\"Unable to replace private ping tone\");\n                    }\n                    GBApplication.getPrefs().getPreferences().edit()\n                            .putString(LOCAL_PING_NAME, name)\n                            .putString(GBPrefs.PING_TONE, LOCAL_PING_TONE).apply();\n                    success = true;\n                } catch (Exception e) {\n                    LOG.warn(\"Unable to import selected ping tone\", e);\n                } finally {\n                    if (temporary != null && temporary.exists()) {\n                        temporary.delete();\n                    }\n                    final boolean imported = success;\n                    new Handler(Looper.getMainLooper()).post(() -> {\n                        IMPORTING.set(false);\n                        if (isAdded()) {\n                            final Preference ping = findPreference(GBPrefs.PING_TONE);\n                            if (ping != null) {\n                                onSharedPreferenceChanged(ping);\n                            }\n                        }\n                        Toast.makeText(context, imported ? \"Find phone sound saved\"\n                                : \"Could not import audio. Previous sound kept. (Max 20 MiB)\",\n                                Toast.LENGTH_LONG).show();\n                    });\n                }\n            }, \"fit3-ping-tone-import\").start();\n        }"),
        ],
        "FindPhoneActivity.java": [
        ("import android.widget.Button;\n", "import android.widget.Button;\n\nimport java.io.FileInputStream;\n"),
        ("        if (!playConfiguredRingtone()) {\n            playFallbackRingtone();\n        }", "        if (!playConfiguredRingtone()) {\n            mp.reset();\n            playFallbackRingtone();\n        }"),
        ("            Uri ringtoneUri = Uri.parse(GBApplication.getPrefs().getString(GBPrefs.PING_TONE, RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE).toString()));\n            mp.setDataSource(this, ringtoneUri);", "            final String selected = GBApplication.getPrefs().getString(GBPrefs.PING_TONE,\n                    RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE).toString());\n            if (NotificationManagementActivity.LOCAL_PING_TONE.equals(selected)) {\n                try (FileInputStream input = new FileInputStream(NotificationManagementActivity.localPingToneFile(this))) {\n                    mp.setDataSource(input.getFD());\n                }\n            } else {\n                mp.setDataSource(this, Uri.parse(selected));\n            }"),
        ("        try {\n            final AssetFileDescriptor afd = getBaseContext().getResources().openRawResourceFd(R.raw.ping_tone);", "        try (AssetFileDescriptor afd = getBaseContext().getResources().openRawResourceFd(R.raw.ping_tone)) {"),
        ("            mp.stop();\n            mp.reset();\n            mp.release();", "            // release() is safe even if both ringtone sources failed to prepare.\n            mp.release();"),
        ],
    }
    for filename, replacements in patches.items():
        path = activities / filename
        source = path.read_text(encoding="utf-8")
        for before, after in replacements:
            if source.count(before) != 1:
                raise ValueError(f"Unexpected Find phone source: {filename}")
            source = source.replace(before, after, 1)
        path.write_text(source, encoding="utf-8")
    print("Find phone: private audio import, default ringtone reset, safe fallback.")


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
    listener_count = 0
    monitor_count = 0
    sensitive_bindings = {NOTIFICATION_BIND, ACCESSIBILITY_BIND}
    sensitive_actions = {NOTIFICATION_ACTION, ACCESSIBILITY_ACTION}
    for component in app.iter():
        raw_name = component.get(A+"name", "")
        name = component_name(raw_name)
        binding = component.get(A+"permission")
        actions = component_actions(component)
        if component.tag == "service" and name == NOTIFICATION_LISTENER:
            listener_count += 1
            if (binding != NOTIFICATION_BIND
                    or actions != {NOTIFICATION_ACTION}
                    or component.get(A+"exported") != "false"
                    or component.get(A+"enabled") == "false"):
                active.append("Invalid notification listener: " + name)
            continue
        if component.tag == "service" and name == NOTIFICATION_MONITOR:
            monitor_count += 1
            if (binding is not None or actions
                    or component.get(A+"exported") != "false"):
                active.append("Invalid notification monitor: " + name)
            continue
        if binding in sensitive_bindings or actions & sensitive_actions:
            active.append(raw_name or component.tag)
    for declaration in root.findall("permission"):
        if declaration.get(A+"name") in sensitive_bindings:
            active.append(declaration.get(A+"name"))
    if app.get(A+"permission") in sensitive_bindings:
        active.append("Application-level sensitive binding")
    if listener_count != 1 or monitor_count != 1:
        active.append(f"Expected one listener and one internal monitor; got {listener_count}/{monitor_count}")
    print("Final APK permissions:", *sorted(str(p) for p in perms), sep="\n")
    print("Optional notification access: exactly one protected listener and internal monitor")
    print("Unexpected:", sorted(str(p) for p in unexpected), "Missing:", sorted(missing), "Unexpected sensitive component declarations:", active)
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
