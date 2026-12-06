# Sunshine: self-hosted game stream host for Moonlight.
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.systemSettings.gaming.sunshine;
in
{
  options.systemSettings.gaming.sunshine = {
    enable = lib.mkEnableOption "Sunshine game streaming server";
    autoStart = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Start Sunshine automatically on login";
    };
  };

  config = lib.mkIf cfg.enable {
    # Sunshine requires these ports to be open
    networking.firewall = {
      allowedTCPPorts = [
        47984
        47989
        47990
        48010
      ];
      allowedUDPPortRanges = [
        {
          from = 47998;
          to = 48000;
        }
        {
          from = 48002;
          to = 48010;
        }
      ];
    };

    services.sunshine = {
      enable = true;
      autoStart = cfg.autoStart;
      capSysAdmin = true; # Needed for KMS capture
      openFirewall = false; # We handle it manually above for clarity
    };

    # Uinput rules for controller support
    services.udev.extraRules = ''
      KERNEL=="uinput", SUBSYSTEM=="misc", OPTIONS+="static_node=uinput", TAG+="uaccess"
    '';

    # Ensure avahi is running for discovery
    services.avahi = {
      enable = true;
      nssmdns4 = true;
      settings.publish = {
        "disable-publishing" = false;
        "disable-user-service-publishing" = false;
        "publish-addresses" = true;
      };
    };

    # Automatically fix read-only permissions on apps.json copied from Nix store
    systemd.user.services.ensure-sunshine-writable = {
      description = "Ensure Sunshine apps.json is writable";
      before = [ "sunshine.service" ];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${pkgs.bash}/bin/bash -c 'if [ -f %h/.config/sunshine/apps.json ]; then chmod 644 %h/.config/sunshine/apps.json; fi'";
      };
    };

    systemd.user.services.sunshine.wants = [ "ensure-sunshine-writable.service" ];
  };
}
