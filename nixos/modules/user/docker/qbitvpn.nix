# qbittorrent + gluetun VPN stack. Enable via userSettings.docker.containers.qbitvpn.enable.
{ config, lib, ... }:

{
  config.userSettings.docker.containers.qbitvpn.enable = lib.mkDefault true;
}
