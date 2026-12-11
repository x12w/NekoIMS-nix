# NekoIMS

在 x86_64 NixOS 上，通过 PC/SC 读卡器中的 SIM 或已启用的 eSIM 配置收发短信、拨打和接听电话。两个桌面入口共用一个 IMS 注册会话，通话使用当前用户的 PipeWire 音频设备。线路需要由运营商开通 Wi-Fi Calling 和相应的语音、短信业务。

## 换卡与运营商识别

启动时读取 SIM 的归属国家和网络代码（MCC/MNC），优先使用卡上提供的 MNC 长度。当前固定版本包含以下上游配置。

| 归属网络代码 | 上游运营商配置 |
| --- | --- |
| 310240、310260 | T-Mobile US，包括使用这些归属网配置的 Tello SIM |
| 310280 | AT&T Mobility |
| 311480 | Verizon Wireless |
| 302490 | Freedom Mobile（加拿大） |

其他网络优先尝试 SIM 的 EF.ePDGId 中列出的归属网关，随后按 3GPP 规则发现 ePDG。注册时可使用卡上的 ISIM 身份和 IMS 域。同一品牌的不同 SIM 可能对应不同归属网。找到网关之后，实际注册、通话和短信仍取决于运营商授权、鉴权方式和线路业务。只有数据业务的旅行 eSIM 通常没有这些服务。

如果运营商使用专用网关、APN 或短信中心，可以在 `~/.config/nekoims/carrier-bundles/<MCCMNC>.json` 中补充相应字段。设置了 `XDG_CONFIG_HOME` 时使用该目录下的 `nekoims/carrier-bundles/`。文件名保留 MNC 的前导零，例如 MCC 262、MNC 02 对应 `26202.json`。以下使用示例域名，填写时换成运营商提供的值。

```json
{
  "epdg": "epdg.example.net",
  "domain": "ims.example.net",
  "apn": "ims",
  "sms": { "smsc": "sip:smsc@ims.example.net" }
}
```

只需填写需要覆盖的字段。短信格式和短信中心优先采用匹配的运营商配置，其次可从 SIM 的 EF.SMSP 读取国际格式的短信中心号码。若两者都没有提供短信中心，仍可尝试注册和接收，NekoIMS 也可从收到的短信中学习地址。[上游运营商配置](https://github.com/MercuryWorkshop/NekoIMS/tree/14e56c1f2a1dc30bb634b5f66e315db122dff96b/carrier-bundles) · [USIM 文件规范，第 4.2.27 和 4.2.103 节](https://www.etsi.org/deliver/etsi_ts/131100_131199/131102/18.07.00_60/ts_131102v180700p.pdf)

## 构建和使用

```sh
cd ~/projects/nix/NekoIMS
nix build .#nekoims
nix flake check
nix run .#sms
nix run .#phone
nix run . -- --status
```

安装后从应用菜单打开 **NekoIMS 桌面短信** 或 **NekoIMS Wi-Fi 通话**。命令分别是 `nekoims-sms` 和 `nekoims-phone`。上游命令行客户端保留为 `nekoims`，也可以用 `nix run .#cli -- -h` 查看帮助。

默认选择第一台插有可读卡片的读卡器。换卡后用 `nekoims-sms --reconnect` 重读新卡。多读卡器可用 `NEKOIMS_READER=1 nekoims-sms --reconnect` 选择从 0 起算的序号。如果 SIM 没有提供本机号码，可在弹窗输入国际号码，或者跳过并尝试用卡上的身份注册。个别运营商要求设备 IMEI，可通过 `NEKOIMS_IMEI` 提供实际设备的 15 位 IMEI。

拨号和发送短信都接受带 `+` 和国家代码的国际号码，以及运营商短号。知道本机号码的归属地区时，也能自动转换当地格式，例如英国号码 `020 7946 0958` 会转换为 `+442079460958`。本机号码未知时，美国和加拿大的内置归属网仍可使用十位号码，其他线路可直接输入国际格式。

桌面启动器使用支持 UDP ASSOCIATE 的本地 SOCKS5 代理。它优先读取 KDE 设置，默认端口为 2080。也可用 `NEKOIMS_SOCKS_PORT=1080 nekoims-sms` 指定端口。网关的 A 和 AAAA 查询经代理发送，IKE 和 IMS 流量经隔离网络中的代理隧道传输。

## 加入系统配置

将本目录作为独立仓库上传后，在系统 flake 的 `inputs` 中引用它。上传整个 `~/projects/nix` 时，URL 使用 `github:OWNER/REPO?dir=NekoIMS`。

```nix
nekoims = {
  url = "github:OWNER/REPO";
  inputs.nixpkgs.follows = "nixpkgs";
};
```

在能访问 `inputs` 的主机模块里加入以下配置。模块安装应用并启用 PC/SC 服务。

```nix
imports = [ inputs.nekoims.nixosModules.default ];
programs.nekoims.enable = true;
```

## 本机数据与后台服务

短信记录保存在 `${XDG_DATA_HOME:-$HOME/.local/share}/nekoims/messages.sqlite`。同一桌面用户的记录保存在同一个数据库。首次启动新版短信后台时会复制旧 `tello-desktop` 的短信库，或更早的 `$XDG_RUNTIME_DIR/tello-ims/messages.sqlite`。短信窗口离线时也能查看记录。SIM 身份、会话配置和诊断日志保存在用户私有的 `$XDG_RUNTIME_DIR/nekoims/`。

关闭窗口后，后台可继续接收短信和来电。要把卡交回手机，可以先退出桌面的注册会话。

```sh
systemctl --user stop nekoims-line.service nekoims-sms.service nekoims-tunnel.service
```

包固定了上游 NekoIMS 源码和专用 strongSwan 版本。NekoIMS 从源码编译，strongSwan 使用上游的 x86_64 构建及配套 VICI 客户端。[NekoIMS 源码](https://github.com/MercuryWorkshop/NekoIMS/tree/14e56c1f2a1dc30bb634b5f66e315db122dff96b) · [neko-strongswan](https://github.com/MercuryWorkshop/neko-strongswan/releases/tag/v0.0.0)
