{ inputs, ... }:
{
  additions = inputs.custom-pkgs.overlays.default;

  modifications = final: prev: {
    deadlock-mod-manager =
      (final.callPackage
        (builtins.fetchurl {
          url = "https://raw.githubusercontent.com/deadlock-mod-manager/deadlock-mod-manager/v2.3.0/package.nix";
          sha256 = "sha256:01v2iijwyfkbz5k1x72f5y1ym1yl8ddgaffmljj5vi5f6pc10q2k";
        })
        {
          src = final.fetchFromGitHub {
            owner = "deadlock-mod-manager";
            repo = "deadlock-mod-manager";
            rev = "v2.3.0";
            hash = "sha256-4z9nwH4otPBZKHdl6Gc+F8UpIhLudWQS3SCcY0MTfQI=";
          };
        }).overrideAttrs (old: {
          version = "2.3.0";
          __intentionallyOverridingVersion = true;

          # Prevent Nixpkgs from forcing Cargo to use system libraries.
          # aws-lc-sys will then build its bundled AWS-LC.
          dontCargoUseSystemLibs = true;
        });
  };

  unstable-packages = final: _prev: {
    unstable = import inputs.nixpkgs-unstable {
      system = final.stdenv.hostPlatform.system;
      config.allowUnfree = true;
    };
  };
}
