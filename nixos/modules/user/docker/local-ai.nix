# Local AI stack (basalt, ninfer). Enable via userSettings.docker.containers.local-ai.enable.
{ config, lib, ... }:

{
  imports = [ ./llamaswap.nix ];
  config.userSettings.docker.containers.local-ai.enable = lib.mkDefault true;
}
