# dnd-kit stack (Foundry VTT, STT, optional summarizer/image-api). Enable via
# userSettings.docker.containers.dnd-kit.enable. Runs on its own default
# network.
{ config, lib, ... }:

{
  config.userSettings.docker.containers.dnd-kit.enable = lib.mkDefault false;
}
