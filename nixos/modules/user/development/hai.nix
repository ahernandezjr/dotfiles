{ config, pkgs, lib, ... }:

# `hai` — switch pi's default model between the local GPU engines and
# manage their containers (they are mutually exclusive on the 32 GB card).
# Model definitions come from home-manager (see development/default.nix);
# this script only flips settings.json defaults and stops/starts services.
let
  cfg = config.userSettings.docker.containers.localai or { enable = false; };
  hai = pkgs.writeShellApplication {
    name = "hai";
    text = ''
      set -euo pipefail
      STACK_DIR="$HOME/dotfiles/docker/localai"
      SETTINGS="$HOME/.pi/agent/settings.json"

      usage() {
        echo "usage: hai [qwen4|ninfer|status]"
        echo "  qwen4   Qwen4-35B-A3B on Basalt     (port 3423, provider basalt)"
        echo "  ninfer  Qwen3.8-27B on NInfer       (port 3422, provider ninfer)"
        echo "  status  show current selection + health"
      }

      [[ $# -eq 0 ]] && { usage; exit 1; }

      set_default() { # $1=provider $2=model-id
        python3 - "$SETTINGS" "$1" "$2" <<'EOF'
      import json, sys
      p, prov, model = sys.argv[1], sys.argv[2], sys.argv[3]
      d = json.load(open(p))
      d["defaultProvider"], d["defaultModel"] = prov, model
      json.dump(d, open(p, "w"), indent=2)
      print(f"settings.json -> {prov}/{model}")
      EOF
      }

      health() { # $1=port $2=name
        local out
        if out=$(curl -s -m 5 "localhost:$1/health"); then
          echo "  $2 ($1): ${out:-up}"
        else
          echo "  $2 ($1): NOT REACHABLE"
        fi
      }

      stop_engine() { # $1=service name. Stops the container, then kills any
        # engine process that survived SIGTERM still holding GPU memory —
        # both ninfer-serve and basalt trap signals ("Ctrl+C again to force"),
        # so `docker compose stop` alone can leave an orphan eating 30 GB of VRAM.
        local svc=$1
        cd "$STACK_DIR"
        docker compose stop "$svc" >/dev/null 2>&1 || true
        sleep 2
        if nvidia-smi --query-compute-apps=pid,process_name --format=csv,noheader \| grep -qE 'ninfer-serve|basalt'; then
          echo "orphan engine holding VRAM in stopped '$svc' — removing container" >&2
          docker rm -f "$svc" >/dev/null 2>&1 || true
        fi
      }

      case "$1" in
        qwen4|basalt)
          stop_engine hai-ninfer
          sleep 2
          docker compose --profile basalt up -d basalt
          set_default basalt qwen4-35b-a3b
          echo "switched to Basalt/Qwen4 (new sessions)."
          ;;
        ninfer|qwen38)
          stop_engine hai-basalt
          sleep 2
          docker compose --profile ninfer up -d ninfer
          set_default ninfer qwen3.8-27b-ninfer
          echo "switched to NInfer/Qwen3.8 (new sessions)."
          ;;
        status)
          python3 -c 'import json;d=json.load(open("'"$SETTINGS"'"));print("pi default:",d.get("defaultProvider","?")+"/"+d.get("defaultModel","?"))'
          health 3423 hai-basalt
          health 3422 hai-ninfer
          health 3420 hai-llamacpp
          ;;
        *) usage; exit 1;;
      esac
    '';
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
