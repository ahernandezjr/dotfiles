# Input and gestures
{ lib }: {
  input = {
    keyboard = {
      xkb.layout = "us";
      numlock = true;
    };
    touchpad = {
      tap = true;
      natural-scroll = true;
    };
    # mouse.scroll-method = "on-button-down";
    mouse.scroll-method = "no-scroll";
    focus-follows-mouse.enable = true;
    workspace-auto-back-and-forth = true;
  };

  clipboard.disable-primary = true;

  gestures."dnd-edge-view-scroll" = {
    trigger-width = 30;
    delay-ms = 500;
    max-speed = 1500;
  };
}
