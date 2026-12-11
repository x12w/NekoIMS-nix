"""Select one home network for both IMS and the ePDG dialer."""

import ipaddress
import json
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import mkconfig


class SetupError(Exception):
    """A diagnostic safe to display without exposing the subscriber identity."""


class GatewayResolver:
    def __init__(self, port):
        self.port = port

    @lru_cache(maxsize=8)
    def __call__(self, host):
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            return [str(address)] if address.is_global else []

        if not isinstance(host, str) or not re.fullmatch(
            r"(?=.{1,253}$)(?:[a-zA-Z0-9-]+\.)+[a-zA-Z0-9-]+\.?", host
        ):
            raise SetupError("运营商配置中的 ePDG 网关名称无效。")
        addresses = []
        failed = False
        for kind, code in (("A", 1), ("AAAA", 28)):
            # DoH resolves only the ePDG name. socks5h resolves the DoH endpoint remotely.
            reply = subprocess.run(
                [
                    "curl",
                    "--disable",
                    "--silent",
                    "--fail",
                    "--proto",
                    "=https",
                    "--proxy",
                    f"socks5h://127.0.0.1:{self.port}",
                    "--noproxy",
                    "",
                    "--max-time",
                    "8",
                    "--get",
                    "--data-urlencode",
                    "name=" + host,
                    "--data",
                    "type=" + kind,
                    "https://dns.google/resolve",
                ],
                capture_output=True,
                text=True,
            )
            try:
                if reply.returncode:
                    raise ValueError
                response = json.loads(reply.stdout)
                if response["Status"] == 3:  # NXDOMAIN for this name, all record types
                    break
                if response["Status"] != 0:
                    raise ValueError
                for rr in response.get("Answer", []):
                    if rr.get("type") == code:
                        addr = ipaddress.ip_address(rr["data"])
                        if addr.version == (4 if code == 1 else 6) and addr.is_global:
                            addresses.append(str(addr))
            except (KeyError, TypeError, ValueError):
                failed = True
        if failed and not addresses:
            raise SetupError("经本地 SOCKS5 代理查询运营商网关失败，请检查代理。")
        return list(dict.fromkeys(addresses))


def load_profile(path):
    try:
        data = json.loads(path.read_text())
        if not isinstance(data, dict) or not isinstance(data.get("sms", {}), dict):
            raise ValueError
        return data
    except (OSError, ValueError) as exc:
        raise SetupError(f"无法读取运营商配置 {path.name}，请检查 JSON 格式。") from exc


def select_network(ident, builtin_dir, user_dir, resolve):
    imsi = ident["imsi"]
    if not re.fullmatch(r"[0-9]{6,15}", imsi):
        raise SetupError("无法读取这张卡的归属网络，请检查读卡器和 SIM 配置。")
    mcc = imsi[:3]
    if ident.get("mnc"):
        candidates = [mcc + ident["mnc"]]
    else:
        lengths = (6, 5) if mcc in mkconfig.NANP_MCCS else (5, 6)
        candidates = [imsi[:length] for length in lengths]
        # The standard IMS realm also encodes MCC/MNC when EF.AD is unreadable.
        realm = ident.get("home_domain") or ""
        match = re.fullmatch(
            r"ims\.mnc([0-9]{3})\.mcc([0-9]{3})\.3gppnetwork\.org\.?", realm, re.I
        )
        if match and match[2] == mcc:
            from_realm = [plmn for plmn in candidates if plmn[3:].zfill(3) == match[1]]
            candidates = from_realm or candidates

    # A profile filename is the actual PLMN. An alias may declare its parent's MCC/MNC.
    matched = [
        plmn
        for plmn in candidates
        if any((d / (plmn + ".json")).is_file() for d in (builtin_dir, user_dir))
    ]
    for plmn in sorted(matched, key=len, reverse=True) or candidates:
        mnc = plmn[3:]
        profile = {
            "domain": ident.get("home_domain")
            or f"ims.mnc{mnc.zfill(3)}.mcc{mcc}.3gppnetwork.org",
            "epdg": mkconfig.discovery_epdg(mcc, mnc),
            "apn": "ims",
        }
        builtin = builtin_dir / (plmn + ".json")
        custom = user_dir / (plmn + ".json")
        standard_host = profile["epdg"]
        card_hosts = ident.get("epdgs") or []
        hosts = [*card_hosts, standard_host]
        for path in (builtin, custom):
            if path.is_file():
                overlay = load_profile(path)
                if "epdg" in overlay:
                    # A user override is authoritative; a built-in has card/standard fallbacks.
                    hosts = (
                        [overlay["epdg"]]
                        if path == custom
                        else [overlay["epdg"], *hosts]
                    )
                if "sms" in overlay:
                    overlay["sms"] = {**profile.get("sms", {}), **overlay["sms"]}
                profile.update(overlay)
        if ident.get("smsc"):
            profile.setdefault("sms", {}).setdefault("smsc", ident["smsc"])
        for host in dict.fromkeys(hosts):
            addresses = resolve(host)
            if addresses:
                profile["epdg"] = host
                standard_identity = not builtin.is_file() and "identity" not in profile
                return plmn, profile, standard_identity, addresses

    raise SetupError(
        "找不到归属网络 "
        + " / ".join(matched or candidates)
        + " 的可用 ePDG。请核对这条线路是否支持 Wi-Fi Calling，"
        "或在 ~/.config/nekoims/carrier-bundles/ 补充运营商网关。"
    )
