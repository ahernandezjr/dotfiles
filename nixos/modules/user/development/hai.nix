{ config, pkgs, lib, ... }:

# `hai` — switch pi's default model between the local GPU engines and manage
# their containers (they are mutually exclusive on the 32 GB card).
#
# The script itself lives in the dotfiles at scripts/hai and is the source of
# truth; this module only reads that file and installs it. Because the path is
# repo-relative, the flake carries the script to a new machine with no extra
# step. Model definitions come from home-manager (development/default.nix);
# the script only flips settings.json defaults and stops/starts services.
let
  cfg = config.userSettings.docker.containers.local-ai or { enable = false; };
  hai = pkgs.writeShellApplication {
    name = "hai";
    text = builtins.readFile ../../../../scripts/hai;
  };
in
{
  options.userSettings.engines = lib.mkOption {
    description = "Local GPU engine switcher command.";
    type = lib.types.attrs;
    default = {};
  };

  config = lib.mkIf cfg.enable {
    home.packages = [ hai ];
  };
}