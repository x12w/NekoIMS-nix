{
  lib,
  stdenv,
  fetchurl,
  cmake,
  ninja,
  gitMinimal,
  pkg-config,
  alsa-lib,
  opencore-amr,
  vo-amrwbenc,
}:
let
  # CMake verifies these archives again against the hashes in the pinned upstream tree.
  archive =
    name: url: sha256:
    fetchurl { inherit name url sha256; };
  deps = {
    mbedtls =
      archive "mbedtls-3.6.7.tar.bz2"
        "https://github.com/Mbed-TLS/mbedtls/releases/download/mbedtls-3.6.7/mbedtls-3.6.7.tar.bz2"
        "a7e8bcbec0e6f761b4af24f25677626b35f762f68eef79c08677a363212d11f6";
    curl =
      archive "curl-8.22.0.tar.xz" "https://curl.se/download/curl-8.22.0.tar.xz"
        "f7ef3ae8a22e521f289803fe93543eb64c329b58aa73a9e224dfd915a2a5f4f7";
    json =
      archive "json-3.12.0.tar.xz"
        "https://github.com/nlohmann/json/releases/download/v3.12.0/json.tar.xz"
        "42f6e95cad6ec532fd372391373363b62a14af6d771056dbfc86160e6dfff7aa";
    re =
      archive "re-4.13.0.tar.gz" "https://codeload.github.com/baresip/re/tar.gz/refs/tags/v4.13.0"
        "3e62b66cb833f22561ec3351647efb3c488766978d72f56de1039a7e5ddf70a9";
    baresip =
      archive "baresip-4.13.0.tar.gz"
        "https://codeload.github.com/baresip/baresip/tar.gz/refs/tags/v4.13.0"
        "688dbb92844340c2dd8dab7d93aaebccb3aa433af9215bb099ca598fafc0e0a2";
    libg722 =
      archive "libg722-1.2.8.tar.gz" "https://codeload.github.com/sippy/libg722/tar.gz/refs/tags/v1.2.8"
        "953bf2ead9b0b0dde32fcbc022a2cf5029155405737eba203499e30b18610706";
  };
in
stdenv.mkDerivation {
  pname = "nekoims";
  version = "0.1.0-unstable-2026-11-10";
  src =
    archive "nekoims-14e56c1.tar.gz"
      "https://codeload.github.com/MercuryWorkshop/NekoIMS/tar.gz/14e56c1f2a1dc30bb634b5f66e315db122dff96b"
      "2bc80509558cbed869d5703e592d778cfbe0e90832e8d58133cab01761b0f6e1";
  patches = [
    ./system-audio.patch
    ./carrier-selection.patch
  ];
  nativeBuildInputs = [
    cmake
    ninja
    gitMinimal
    pkg-config
  ];
  buildInputs = [
    alsa-lib
    opencore-amr
    vo-amrwbenc
  ];
  postPatch = lib.concatStringsSep "\n" (
    lib.mapAttrsToList (name: file: ''
      sed -i '/^FetchContent_Declare(${name}$/,/^)/s|^  URL .*$|  URL ${file}|' CMakeLists.txt
    '') deps
  );
  cmakeFlags = [
    "-DNEKOIMS_FULLY_STATIC=OFF"
    "-DNEKOIMS_SYSTEM_AUDIO=ON"
  ];
  postInstall = ''
    for dir in tools simcard-server dialers carrier-bundles; do
      install -d "$out/share/nekoims/$dir"
    done
    install -m644 "$srcRoot"/tools/mkconfig.py "$out/share/nekoims/tools/"
    install -m644 "$srcRoot"/simcard-server/server.py "$out/share/nekoims/simcard-server/"
    install -m644 "$srcRoot"/dialers/strongswan-dialer.py "$out/share/nekoims/dialers/"
    install -m644 "$srcRoot"/carrier-bundles/*.json "$out/share/nekoims/carrier-bundles/"
    install -Dm644 "$srcRoot/LICENSE" "$out/share/licenses/nekoims/LICENSE"
  '';
  preConfigure = ''srcRoot="$PWD"'';
  meta = {
    description = "IMS calling and messaging client built on Baresip";
    homepage = "https://github.com/MercuryWorkshop/NekoIMS";
    license = lib.licenses.agpl3Only;
    platforms = [ "x86_64-linux" ];
    mainProgram = "nekoims";
  };
}
