"""Offline checks against the actual upstream bundles, generator and desktop helpers."""

import importlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import mkconfig
from carriers import GatewayResolver, SetupError
from phone_numbers import number

sim = importlib.import_module("configure-sim")
prepare = importlib.import_module("prepare-line").prepare


class CarrierTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / "session"
        self.state.mkdir()
        self.user = self.root / "nekoims/carrier-bundles"
        self.user.mkdir(parents=True)
        self.enterContext(patch.object(sim, "state", self.state))
        self.enterContext(
            patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root), NEKOIMS_IMEI="")
        )
        self.enterContext(patch.object(sys, "stdin", io.StringIO()))
        self.resolve = Mock(return_value=["1.1.1.1"])

    def configure(self, prefix, mnc=None, **fields):
        ident = dict(
            where="fixture", imsi=prefix.ljust(15, "0"), mnc=mnc, numbers=[], imei=None
        )
        ident.update(fields)
        with patch.object(mkconfig, "pcsc_identity", return_value=ident) as read:
            network = sim.configure(self.resolve, 1)
            read.assert_called_once_with(1)
        plmn = network["plmn"]
        profile = self.state / "tunnel/carriers" / plmn / (plmn + ".json")
        line = json.loads((self.state / "line.json").read_text())
        return (
            network,
            json.loads(profile.read_text()),
            prepare(line, "2001:db8::1", "lo", "/tmp/test.sock"),
        )

    def test_builtin_operators(self):
        cases = [
            ("310240", "msg.pc.t-mobile.com", "3gpp", "+12063130004"),
            ("310260", "msg.pc.t-mobile.com", "3gpp", "+12063130004"),
            ("310280", "one.att.net", "3gpp", "sip:one.att.net"),
            (
                "311480",
                "vzims.com",
                "3gpp2",
                "tel:910090009000;phone-context=vzims.com",
            ),
            ("302490", "mobilefrdm.ca", "3gpp", "sip:ims.freedommobile.ca"),
        ]
        for plmn, domain, fmt, smsc in cases:
            with self.subTest(plmn=plmn):
                network, profile, line = self.configure(plmn, smsc="+441234567890")
                self.assertEqual((network["plmn"], network["reader"]), (plmn, 1))
                self.resolve.assert_called_with(profile["epdg"])
                self.assertEqual(line["domain"], domain)
                self.assertEqual(line["sms"], {"format": fmt, "smsc": smsc})
                self.assertEqual(
                    line["p_access_network_info"], profile["p_access_network_info"]
                )
                self.assertEqual(
                    line.get("contact_features"), profile.get("contact_features")
                )
                if plmn == "310280":
                    self.assertEqual(line["aka_app"], "isim")
                    self.assertTrue(line["impi"].endswith("@private.att.net"))
                if plmn == "311480":
                    self.assertEqual(line["aka_app"], "usim")
                    self.assertEqual(profile["epdg"], "wo.vzwwo.com")
                if plmn == "310240":
                    self.assertIn("mnc260", profile["epdg"])

    def test_standard_with_isim_and_without_number_or_smsc(self):
        net, profile, line = self.configure(
            "23415",
            "15",
            home_domain="ims.example",
            impi="private@ims.example",
            impus=["sip:alice@ims.example"],
        )
        self.assertEqual(net["plmn"], "23415")
        self.assertEqual(profile["epdg"], "epdg.epc.mnc015.mcc234.pub.3gppnetwork.org")
        self.assertEqual(
            (line["domain"], line["impi"], line["impu"]),
            ("ims.example", "private@ims.example", "sip:alice@ims.example"),
        )
        self.assertNotIn("sms", line)
        self.assertNotIn("msisdn", line)

    def test_three_digit_mnc_outside_north_america(self):
        self.resolve.side_effect = [[], ["2606:4700:4700::1111"]]
        net, _, line = self.configure("405854", smsc="+441234567890")
        self.assertEqual(net["plmn"], "405854")
        self.assertEqual(net["addresses"], ["2606:4700:4700::1111"])
        self.assertEqual(line["domain"], "ims.mnc854.mcc405.3gppnetwork.org")
        self.assertEqual(line["sms"]["smsc"], "+441234567890")
        self.assertEqual(
            [c.args[0].split(".")[2] for c in self.resolve.call_args_list],
            ["mnc085", "mnc854"],
        )

    def test_ef_ad_and_profile_override(self):
        (self.user / "234157.json").write_text('{"epdg":"wrong.example"}')
        (self.user / "23415.json").write_text(
            json.dumps(
                {
                    "epdg": "gateway.example",
                    "apn": "wifiims",
                    "identity": "usim",
                    "sms": {"smsc": "sip:service@ims.example"},
                }
            )
        )
        net, profile, line = self.configure("234157", "15", impi="other@ims.example")
        self.assertEqual(net["plmn"], "23415")
        self.resolve.assert_called_once_with("gateway.example")
        self.assertEqual(profile["apn"], "wifiims")
        self.assertNotEqual(line["impi"], "other@ims.example")
        self.assertEqual(line["sms"]["smsc"], "sip:service@ims.example")

    def test_partial_override_keeps_builtin_sms_format(self):
        (self.user / "311480.json").write_text(
            '{"sms":{"smsc":"sip:test@ims.example"}}'
        )
        _, _, line = self.configure("311480", "480")
        self.assertEqual(
            line["sms"], {"format": "3gpp2", "smsc": "sip:test@ims.example"}
        )

    def test_unknown_gateway_and_card_change(self):
        self.configure("23415", "15", numbers=["+447700900123"])
        _, _, line = self.configure("23415", "15")
        self.assertEqual(line["msisdn"], "+447700900123")
        _, _, line = self.configure("26202", "02")
        self.assertNotIn("msisdn", line)
        self.resolve.return_value = []
        with self.assertRaisesRegex(SetupError, "26202") as failed:
            self.configure("26202", "02")
        self.assertNotIn("262020000000000", str(failed.exception))
        self.assertFalse((self.state / "line.card.tmp").exists())

    def test_proxy_dns(self):
        responses = [
            {"Status": 0, "Answer": [{"type": 1, "data": "127.0.0.1"}]},
            {"Status": 0, "Answer": [{"type": 28, "data": "2606:4700:4700::1111"}]},
        ]
        with patch(
            "carriers.subprocess.run",
            side_effect=[
                subprocess.CompletedProcess([], 0, json.dumps(response))
                for response in responses
            ],
        ) as run:
            resolve = GatewayResolver(1080)
            self.assertEqual(resolve("epdg.example"), ["2606:4700:4700::1111"])
            resolve("epdg.example")
            self.assertEqual(run.call_count, 2)
            for call in run.call_args_list:
                args = call.args[0]
                self.assertEqual(
                    args[args.index("--proxy") + 1], "socks5h://127.0.0.1:1080"
                )
                self.assertEqual(args[args.index("--noproxy") + 1], "")
                self.assertIn("name=epdg.example", args)
        with patch(
            "carriers.subprocess.run",
            return_value=subprocess.CompletedProcess([], 1, ""),
        ):
            with self.assertRaisesRegex(SetupError, "SOCKS5"):
                GatewayResolver(1080)("epdg.example")

    def test_card_provisioned_gateways(self):
        fqdn = b"\x00epdg.operator.example"
        v4 = bytes.fromhex("01ff01010101")
        v6 = bytes.fromhex("02ff26064700470000000000000000001111")
        fields = (b"\x07reserved", fqdn, v4, v6)
        data = b"".join(bytes((0x80, len(value))) + value for value in fields)
        hosts = mkconfig.home_epdgs(data + b"\xff" * 8)
        self.assertEqual(
            hosts, ["epdg.operator.example", "1.1.1.1", "2606:4700:4700::1111"]
        )
        self.assertEqual(mkconfig.home_epdgs(b"\x80\xffabc"), [])
        net, profile, _ = self.configure(
            "405854", home_domain="ims.mnc854.mcc405.3gppnetwork.org", epdgs=hosts
        )
        self.assertEqual(net["plmn"], "405854")
        self.assertEqual(profile["epdg"], hosts[0])
        self.resolve.assert_called_once_with(hosts[0])

    def test_unresolvable_card_gateway_uses_standard(self):
        self.resolve.side_effect = [[], ["1.1.1.1"]]
        _, profile, _ = self.configure("23415", "15", epdgs=["unavailable.example"])
        self.assertEqual(profile["epdg"], "epdg.epc.mnc015.mcc234.pub.3gppnetwork.org")

    def test_smsp_record(self):
        # Optional alpha identifier followed by PI, TP-DA, TS-SCA, PID/DCS/VP.
        sca = bytes.fromhex("0591447700f1").ljust(12, b"\xff")
        tail = b"\xfd" + b"\xff" * 12 + sca + b"\xff" * 3
        self.assertEqual(mkconfig.smsp_number(b"name" + tail), "+4477001")
        for bad in (
            tail[:20],
            b"\xff" + tail[1:],
            tail.replace(b"\x91", b"\x81"),
            tail.replace(b"\x77", b"\xab"),
        ):
            self.assertIsNone(mkconfig.smsp_number(bad))

    def test_dial_and_sms_numbers(self):
        for raw, region, expected in [
            ("(202) 555-0101", "US", "+12025550101"),
            ("020 7946 0958", "GB", "+442079460958"),
            ("06 12 34 56 78", "FR", "+33612345678"),
            ("０９０-１２３４-５６７８", "JP", "+819012345678"),
            ("+49 (30) 123456", None, "+4930123456"),
            ("611", None, "611"),
            ("2025550101", None, ""),
            ("++44 123", "GB", ""),
            ("abc123", "US", ""),
        ]:
            self.assertEqual(number(raw, region), expected)
        self.assertEqual(number("611", "US", short_codes=False), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
