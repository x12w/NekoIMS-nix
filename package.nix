{
  lib,
  stdenvNoCC,
  callPackage,
  fetchurl,
  runCommand,
  bash,
  python3,
  makeWrapper,
  makeDesktopItem,
  desktop-file-utils,
  qt6,
  kdePackages,
  systemd,
  coreutils,
  util-linux,
  iproute2,
  curl,
  zenity,
  pcsclite,
  ccid,
  passt,
  bubblewrap,
  sing-box,
  cacert,
  pipewire,
}:
let
  nekoims = callPackage ./nekoims.nix { };
  strongSwanArchive = fetchurl {
    url = "https://github.com/MercuryWorkshop/neko-strongswan/releases/download/v0.0.0/linux-strongswan-x86_64.tar.gz";
    sha256 = "4974261ea1e3feda71d9e596441d216e2f2b6c6bb2b2f238ddff39e1e4423f1e";
  };
  # The fork includes the SIM authentication plugin and its matching VICI client.
  strongSwan = runCommand "neko-strongswan-7ce9fa0" { } ''
    mkdir -p "$out"
    tar -xzf ${strongSwanArchive} --strip-components=1 -C "$out"
  '';
  clientPython = python3.withPackages (ps: [ ps.phonenumbers ]);
  cardPython = python3.withPackages (ps: [ ps.pyscard ]);
  qtPython = python3.withPackages (ps: [ ps.pyqt6 ]);
  paths = {
    inherit
      bash
      nekoims
      strongSwan
      cardPython
      zenity
      pcsclite
      ccid
      passt
      bubblewrap
      pipewire
      ;
    python = "${clientPython}/bin/python3";
    singBox = sing-box;
    nsenter = lib.getExe' util-linux "nsenter";
    caBundle = "${cacert}/etc/ssl/certs/ca-bundle.crt";
    cliPath = lib.makeBinPath [
      systemd
      coreutils
      util-linux
      iproute2
      curl
      kdePackages.kconfig
    ];
  };
  desktop =
    name: desktopName: icon: keywords:
    makeDesktopItem {
      inherit
        name
        desktopName
        icon
        keywords
        ;
      exec = name;
      categories = [
        "Network"
        "Telephony"
      ];
    };
  sms = desktop "nekoims-sms" "NekoIMS 桌面短信" "mail-message-new" [
    "NekoIMS"
    "SMS"
    "短信"
  ];
  phone = desktop "nekoims-phone" "NekoIMS Wi-Fi 通话" "call-start" [
    "NekoIMS"
    "Wi-Fi Calling"
    "拨号"
    "通话"
  ];
in
stdenvNoCC.mkDerivation {
  pname = "nekoims";
  version = "0.1.0";
  src = ./client;
  nativeBuildInputs = [
    makeWrapper
    qt6.wrapQtAppsHook
    desktop-file-utils
  ];
  buildInputs = [
    qt6.qtbase
    qt6.qtwayland
  ];
  dontBuild = true;
  dontWrapQtApps = true;
  installPhase = ''
    runHook preInstall
    appDir="$out/libexec/nekoims"
    mkdir -p "$appDir" "$out/bin" "$out/share/applications"
    cp -- *.py asound.conf socks-tun.json "$appDir/"
    install -m755 launch phone-window start-tunnel tunnel-session run-ims reconnect "$appDir/"
    for file in "$appDir"/*; do
      substituteInPlace "$file" --replace-quiet '@appDir@' "$appDir" \
        ${lib.concatStringsSep " " (
          lib.mapAttrsToList (key: val: "--replace-quiet '@${key}@' '${val}'") paths
        )}
    done
    ln -s "$appDir/launch" "$out/bin/nekoims-sms"
    ln -s ${nekoims}/bin/nekoims "$out/bin/nekoims"
    makeWrapper "$appDir/launch" "$out/bin/nekoims-phone" --add-flags "--phone"
    for item in ${sms}/share/applications/*.desktop ${phone}/share/applications/*.desktop; do
      name=$(basename "$item" .desktop)
      substitute "$item" "$out/share/applications/$name.desktop" \
        --replace-fail "Exec=$name" "Exec=$out/bin/$name"
    done
    runHook postInstall
  '';
  preFixup = ''
    makeWrapper ${qtPython}/bin/python3 "$out/libexec/nekoims/sms-window" \
      --add-flags "$out/libexec/nekoims/sms-window.py" "''${qtWrapperArgs[@]}"
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    export XDG_RUNTIME_DIR="$TMPDIR/session" XDG_DATA_HOME="$TMPDIR/data"
    mkdir -m700 "$XDG_RUNTIME_DIR"
    PYTHONPATH="$out/libexec/nekoims:${nekoims}/share/nekoims/tools" \
      ${clientPython}/bin/python3 -B ${./tests/test_carriers.py}
    desktop-file-validate "$out"/share/applications/*.desktop
    "$out/bin/nekoims-sms" --status | grep -Fx '未注册'
    "$out/bin/nekoims-phone" --help >/dev/null
    ${cardPython}/bin/python3 -c 'from smartcard.System import readers'
    PYTHONPATH=${strongSwan}/lib/python ${cardPython}/bin/python3 -c 'import vici; assert vici.Session'
    ${sing-box}/bin/sing-box check -c "$out/libexec/nekoims/socks-tun.json"
    test -e ${pipewire}/lib/alsa-lib/libasound_module_pcm_pipewire.so
    runHook postInstallCheck
  '';
  passthru = { inherit nekoims; };
  meta = {
    description = "NekoIMS Wi-Fi calling and SMS with a PC/SC SIM reader and a local SOCKS5 proxy";
    platforms = [ "x86_64-linux" ];
    inherit (nekoims.meta) homepage license;
    mainProgram = "nekoims-sms";
  };
}
