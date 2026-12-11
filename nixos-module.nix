{
  config,
  lib,
  pkgs,
  ...
}:
{
  options.programs.nekoims.enable = lib.mkEnableOption "NekoIMS desktop SMS and Wi-Fi calling";
  config = lib.mkIf config.programs.nekoims.enable {
    environment.systemPackages = [ (pkgs.callPackage ./package.nix { }) ];
    services.pcscd.enable = true;
  };
}
