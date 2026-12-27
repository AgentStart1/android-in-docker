"""Exercise a running Appium server against a disposable Android emulator."""
import json
import os
from pathlib import Path
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def webdriver(method, path, body=None):
    port = int(os.environ.get("APPIUM_PORT", "4723"))
    payload = json.dumps(body).encode() if body is not None else None
    request = Request(f"http://127.0.0.1:{port}{path}", method=method, data=payload,
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=120) as response:
            return json.load(response)["value"]
    except HTTPError as error:
        raise AssertionError(f"{method} {path}: {error.read().decode()}") from error


class AppiumSmokeTests(unittest.TestCase):
    def test_settings_and_home(self):
        capabilities = Path(__file__).resolve().parents[1] / "docker/config/appium/appium-capability.json"
        options = json.loads(capabilities.read_text())
        options.update({
            "appium:udid": os.environ.get("EMULATOR_SERIAL", "emulator-5554"),
            "appium:appPackage": "com.android.settings",
            "appium:appActivity": ".Settings",
        })
        session = webdriver("POST", "/session", {"capabilities": {"alwaysMatch": options}})
        path = "/session/" + session["sessionId"]
        self.addCleanup(webdriver, "DELETE", path)
        self.assertIn("com.android.settings", webdriver("GET", path + "/source"))
        element = webdriver("POST", path + "/element", {"using": "id", "value": "android:id/content"})
        self.assertIn("element-6066-11e4-a52e-4f735466cecf", element)
        webdriver("POST", path + "/execute/sync", {"script": "mobile: pressKey", "args": [{"keycode": 3}]})
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            package = webdriver("POST", path + "/execute/sync", {"script": "mobile: getCurrentPackage", "args": []})
            if package and package != "com.android.settings":
                return
            time.sleep(0.5)
        self.fail("Home key did not leave Settings")


if __name__ == "__main__":
    unittest.main()
