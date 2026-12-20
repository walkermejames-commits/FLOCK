import json
import subprocess
import sys
import unittest
from dataclasses import replace
from unittest.mock import patch

from flock_app.phone_bridge import Bridge, BridgeError, Loopback, SelfTest, SelfTestGate, voice_status


class PhoneBridgeTest(unittest.TestCase):
    def test_real_entry(self):
        for mode in ("status", "review"):
            value = json.loads(subprocess.check_output([sys.executable, "-B", "-m", "flock_app", "phone", mode]))
            if mode == "status":
                self.assertEqual(value["default"], "local")
                self.assertFalse(value["paid_fallback"])
                self.assertFalse(value["live_dialing"])
                self.assertEqual(value["transports"]["sip"]["state"], "planned")
            else:
                self.assertIn("AI assistant", value["disclosure"])
                self.assertTrue(value["interruption_cleared"])
                self.assertTrue(value["stopped"])
                self.assertFalse(value["voice_rendered"])

    def test_voice_health_is_explicit_local_get_and_does_not_enable_synthesis(self):
        for status, payload, expected in (
            (200, b'{"status":"ok","engine":"omnivoice","version":"test-fixture"}', "health_ok"),
            (503, b'{"status":"starting","version":"test-fixture"}', "starting"),
            (200, b'{"status":"ok"}', "unrecognized_response"),
            (200, b'{' * 8193, "unrecognized_response"),
            (302, b'', "unrecognized_response"),
        ):
            with patch("flock_app.phone_bridge.http.client.HTTPConnection") as factory:
                client = factory.return_value
                client.getresponse.return_value.status = status
                client.getresponse.return_value.read.return_value = payload
                self.assertEqual(voice_status(), {"voice_studio": expected, "synthesis_enabled": False,
                                                  "cloud_fallback": False})
                factory.assert_called_once_with("127.0.0.1", 3900, timeout=2)
                client.request.assert_called_once_with("GET", "/health")
                client.close.assert_called_once()

    def test_only_explicitly_permitted_preset(self):
        local = Loopback()
        bridge = Bridge(local)
        with self.assertRaisesRegex(BridgeError, "approved"):
            bridge.speak("hello", preset_id="nope")
        with self.assertRaisesRegex(BridgeError, "no fallback"):
            bridge.speak("hello", preset_id="mine", permitted_presets=frozenset({"mine"}))
        self.assertEqual(local.frames, [])

    def test_voice_seam_and_interruption(self):
        local = Loopback()
        decisions = iter((None, "interrupt", "stop"))
        class Stub:
            def synthesize(self, text, preset_id):
                self.last = (text, preset_id)
                action = next(decisions)
                if action:
                    getattr(bridge, action)()
                return b"fixture"
        stub = Stub()
        bridge = Bridge(local, stub)
        for n in range(3):
            bridge.speak("hello", preset_id="mine", permitted_presets=frozenset({"mine"}))
            self.assertEqual(local.frames, [b"fixture"] if n == 0 else [])
        self.assertTrue(local.closed)
        self.assertEqual(stub.last, ("hello", "mine"))
        with self.assertRaises(BridgeError):
            bridge.speak("hello")

    def test_exact_single_use_future_gate_never_dials(self):
        target = "+12025550101"
        gate = SelfTestGate(frozenset({target}), frozenset({"mine"}))
        proposed = SelfTest("twilio", target, "mine")
        for change in ({"max_cost_minor": 1}, {"destination": "+12025550102"},
                       {"preset_id": "other"}, {"recording": True}, {"max_seconds": 31}):
            with self.assertRaisesRegex(BridgeError, "Owner-only"):
                gate.approve(replace(proposed, **change))
        token = gate.approve(proposed)
        with self.assertRaisesRegex(BridgeError, "different"):
            gate.consume(replace(proposed, max_seconds=20), token)
        with self.assertRaisesRegex(BridgeError, "expired"):
            gate.consume(proposed, token)
        token = gate.approve(proposed)
        with self.assertRaisesRegex(BridgeError, "Live dialing disabled"):
            gate.consume(proposed, token)
        with patch("flock_app.phone_bridge.time.monotonic", side_effect=[0, 121]):
            token = gate.approve(proposed)
            with self.assertRaisesRegex(BridgeError, "expired"):
                gate.consume(proposed, token)
