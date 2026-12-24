
# Cookie checker

import os
import sys
import platform
from yt_dlp.cookies import extract_cookies_from_browser, YoutubeDLCookieJar

LOGIN_COOKIE_NAMES = {'LOGIN_INFO', 'SAPISID', '__Secure-3PSID', '__Secure-1PSID', 'SID', 'SSID', 'HSID'}
LOGIN_COOKIE_DOMAINS = ('.youtube.com', '.google.com')

def resource_path(filename):
    if getattr(sys, 'frozen', False):
        base_path = os.path.dirname(sys.executable)
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))

    return os.path.join(base_path, filename)

def get_browsers():
    if os.path.exists(resource_path("assets/browsers.txt")):
        try:
            with open(resource_path("assets/browsers.txt"), "r", encoding="utf-8") as f:
                return eval(f.read())
        except:
            return ['edge', 'safari', 'firefox', 'chrome', 'brave']
    return ['edge', 'safari', 'firefox', 'chrome', 'brave']

def find_browser_with_youtube_login():
    browsers = get_browsers()
    verbose = True

    for browser in browsers:
        if browser == 'safari' and platform.system() != 'darwin':
            if verbose:
                print(f"[cookies] {browser}: Cant use {browser} (Not macOS)")
            continue

        try:
            jar = extract_cookies_from_browser(browser)
        except Exception as e:
            if verbose:
                print(f"[cookies] {browser}: Cant read cookies ({e})")
            continue

        has_login = any(
            cookie.name in LOGIN_COOKIE_NAMES
            and any(cookie.domain.endswith(d) for d in LOGIN_COOKIE_DOMAINS)
            for cookie in jar
        )

        if has_login:
            if verbose:
                print(f"[cookies] Detected Youtube login: {browser}")
            return browser

        if verbose:
            print(f"[cookies] {browser}: Detected cookies, but cant found Youtube login")
    return None

def generate_cookiefile(output_path, browsers=None, verbose=True):
    browsers = browsers or get_browsers()

    for browser in browsers:
        if browser == 'safari' and platform.system() != 'Darwin':
            if verbose:
                print(f"[cookies] {browser}: Cant use {browser} (Not macOS)")
            continue

        try:
            jar = extract_cookies_from_browser(browser)
        except Exception as e:
            if verbose:
                print(f"[cookies] {browser}: Cant read cookies ({e})")
            continue

        has_login = any(
            cookie.name in LOGIN_COOKIE_NAMES
            and any(cookie.domain.endswith(d) for d in LOGIN_COOKIE_DOMAINS)
            for cookie in jar
        )

        if not has_login:
            if verbose:
                print(f"[cookies] {browser}: Detected cookies, but cant found Youtube login")
            continue

        try:
            os.makedirs(os.path.dirname(output_path), exist_ok=True)

            out_jar = YoutubeDLCookieJar(output_path)
            for cookie in jar:
                out_jar.set_cookie(cookie)
            out_jar.save(output_path, ignore_discard=True, ignore_expires=True)

            if verbose:
                print(f"[cookies] cookiefile generated from {browser}: {output_path}")
            return output_path
        except Exception as e:
            if verbose:
                print(f"[cookies] Failed to save cookiefile from {browser}: {e}")
            return None

    if verbose:
        print("[cookies] No youtube login found in any browser, cookiefile was not generated")
    return None
