{
  description = "NekoIMS desktop SMS and Wi-Fi calling for NixOS";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  outputs =
    { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      package = pkgs.callPackage ./package.nix { };
      app = name: {
        type = "app";
        program = "${package}/bin/${name}";
        meta.description = package.meta.description;
      };
    in
    {
      packages.${system} = {
        default = package;
        nekoims = package;
      };
      apps.${system} = {
        default = app "nekoims-sms";
        cli = app "nekoims";
        sms = app "nekoims-sms";
        phone = app "nekoims-phone";
      };
      checks.${system}.nekoims = package;
      nixosModules.default = import ./nixos-module.nix;
    };
}
