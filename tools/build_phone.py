import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = {'android': 'android/gradle', 'iOS': 'ios/xcode', 'macOS': 'macos/app'}
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from tools import mobile_maps, stage_mobile


def protect_android(project):
    gradle = (project / 'app/build.gradle').read_text(encoding='utf-8')
    required = ('androidx.webkit:webkit:', 'androidx.activity:activity:', 'com.google.android.material:material:',
                'staticProxy("toga_android.widgets.internal.webview")', 'staticProxy("cheyenne_phone._renderer")',
                'extractPackages("cheyenne_phone")')
    if not all(item in gradle for item in required):
        raise ValueError('Create a new Android project with WebView support.')
    manifest = project / 'app/src/main/AndroidManifest.xml'
    activity = manifest.parent / 'java/org/beeware/android/MainActivity.java'
    source = activity.read_text(encoding='utf-8')
    for key in ('ENVIRON', 'ARGV'):
        source = source.replace(f'getIntent().getStringExtra("org.beeware.{key}")', 'null')
    if 'getStringExtra(' in source:
        raise ValueError('Check the Android launcher arguments.')
    activity.write_text(source, encoding='utf-8')
    text = manifest.read_text(encoding='utf-8')
    if text.count('android:allowBackup="true"') == 1:
        text = text.replace('android:allowBackup="true"', 'android:allowBackup="false"')
    if text.count('android:allowBackup="false"') != 1 or 'android:allowBackup="true"' in text:
        raise ValueError('Check the Android backup policy.')
    manifest.write_text(text, encoding='utf-8')
    policy = manifest.parent / 'res/xml/network_security_config.xml'
    policy.write_text("""<network-security-config>
    <base-config cleartextTrafficPermitted="false"/>
    <domain-config cleartextTrafficPermitted="true">
        <domain>127.0.0.1</domain>
    </domain-config>
</network-security-config>
""", encoding='ascii')
    apk = project / 'app/build/outputs/apk/debug/app-debug.apk'
    if apk.resolve() != apk:
        raise ValueError('Keep the debug package in the Android build directory.')
    apk.unlink(missing_ok=True)


def protect_ios(project, unix_socket=False):
    import tomllib

    paths = tomllib.loads((project / 'briefcase.toml').read_text(encoding='utf-8'))['paths']
    path = project / paths['info_plist_path']
    if (path.parent.parent != project or path.resolve() != path
            or path.name not in ('Info.plist', f'{path.parent.name}-Info.plist')):
        raise ValueError('Check the iOS app settings.')
    limit_http(path, unix_socket)


def limit_http(path, unix_socket=False):
    if path.resolve() != path:
        raise ValueError('Keep the app settings in the build directory.')
    info = plistlib.loads(path.read_bytes())
    info['NSAppTransportSecurity'] = {} if unix_socket else {
        'NSExceptionDomains': {'127.0.0.1': {'NSExceptionAllowsInsecureHTTPLoads': True}}
    }
    path.write_bytes(plistlib.dumps(info))


def main():
    parser = argparse.ArgumentParser(description='Build Cheyenne with Briefcase.')
    parser.add_argument('platform', choices=PROJECTS)
    parser.add_argument('--land', type=Path)
    parser.add_argument('--simulator')
    parser.add_argument('--unix-socket', action='store_true')
    args = parser.parse_args()
    if args.simulator and args.platform != 'iOS':
        parser.error('Use --simulator only for iOS.')
    if args.unix_socket and args.platform == 'android':
        parser.error('Use --unix-socket only for macOS or iOS.')
    stage_mobile.stage(unix_socket=args.unix_socket)
    if args.land:
        mobile_maps.build(args.land)
    android = args.platform == 'android'
    if android:
        os.environ.setdefault('SOURCE_DATE_EPOCH', '315532800')
    project = ROOT / 'build/cheyenne_phone' / PROJECTS[args.platform]
    cmd = 'update' if project.exists() else 'create'
    options = ['-r'] if cmd == 'update' else []
    if args.platform == 'macOS':
        options.append('--no-input')
    subprocess.run([sys.executable, '-m', 'briefcase', cmd, args.platform, *options], cwd=ROOT, check=True)
    if android:
        protect_android(project)
    elif args.platform == 'macOS':
        limit_http(project / 'Cheyenne.app/Contents/Info.plist', args.unix_socket)
    else:
        protect_ios(project, args.unix_socket)
    target = ['-d', args.simulator, '--no-input'] if args.simulator else []
    if args.platform == 'macOS':
        target.append('--no-input')
    subprocess.run([sys.executable, '-m', 'briefcase', 'build', args.platform, *target], cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
