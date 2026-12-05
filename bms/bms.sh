#!/bin/bash
# =====================================================================
#  bms.sh - all-in-one helper for the AGV BMS (MDA Topic 1, AGV-AVBD1)
#  Put this file in ~/bms on the Raspberry Pi, then:
#
#     bash bms.sh setup     -> one-time: venv + libraries
#     bash bms.sh can       -> start CAN (500k, listen-only) + show 10 frames
#     bash bms.sh live      -> live decoded table (Ctrl+C to quit)
#     bash bms.sh record    -> start recording (keeps running if SSH drops)
#     bash bms.sh status    -> is it recording? how much data?
#     bash bms.sh stop      -> stop recording
#     bash bms.sh list      -> list all recordings
# =====================================================================
BMS_DIR="$HOME/bms"
DATA_DIR="$BMS_DIR/data"
PIDS="$DATA_DIR/.pids"
BITRATE=500000
cd "$BMS_DIR" || { echo "Folder $BMS_DIR not found. Unzip bms.zip in your home folder first."; exit 1; }
mkdir -p "$DATA_DIR"

venv_on() {
  if [ ! -d "$BMS_DIR/venv" ]; then echo "No venv yet -> run: bash bms.sh setup"; exit 1; fi
  source "$BMS_DIR/venv/bin/activate"
}

case "$1" in
  setup)
    echo "== Installing system packages =="
    sudo apt update
    sudo apt install -y python3-venv python3-pip can-utils
    echo "== Creating Python venv + libraries =="
    [ -d venv ] || python3 -m venv venv
    source venv/bin/activate
    pip install --upgrade pip python-can cantools
    echo "== Self-test (no BMS needed) =="
    python3 test_decode.py && echo "SETUP OK"
    ;;

  can)
    echo "== Starting can0: $BITRATE bit/s, LISTEN-ONLY (we never send) =="
    sudo ip link set can0 down 2>/dev/null
    sudo ip link set can0 type can bitrate $BITRATE listen-only on restart-ms 100
    sudo ip link set can0 up
    ip -details link show can0 | grep -E "state|bitrate"
    echo "== Waiting for BMS frames (max 5 s) =="
    if timeout 5 candump -n 10 can0; then
      echo "OK: BMS is sending data."
    else
      echo "NO FRAMES. Check: BMS/AGV switched on? H/L swapped? GND (red) to Pi pin 6?"
      ip -details -statistics link show can0
    fi
    ;;

  live)
    venv_on
    python3 bms_live.py
    ;;

  record)
    if [ -f "$PIDS" ]; then echo "Already recording. Use: bash bms.sh stop"; exit 1; fi
    venv_on
    D="$DATA_DIR/$(date +%Y-%m-%d_%H%M%S)"
    mkdir -p "$D"
    nohup candump -L can0 > "$D/raw_can.log" 2>/dev/null &
    echo $! > "$PIDS"
    nohup python3 bms_live.py --json > "$D/decoded.jsonl" 2> "$D/errors.txt" &
    echo $! >> "$PIDS"
    echo "$D" > "$DATA_DIR/.current"
    echo "RECORDING into: $D"
    echo "  raw_can.log   = every raw CAN frame"
    echo "  decoded.jsonl = decoded values, 1 line per second"
    echo "You can close SSH, it keeps running.  Stop with: bash bms.sh stop"
    ;;

  status)
    if [ -f "$PIDS" ]; then
      D=$(cat "$DATA_DIR/.current")
      echo "RECORDING into $D"
      wc -l "$D/raw_can.log" "$D/decoded.jsonl"
      echo "Last decoded line:"; tail -n 1 "$D/decoded.jsonl"
    else
      echo "Not recording."
    fi
    ;;

  stop)
    if [ -f "$PIDS" ]; then
      kill $(cat "$PIDS") 2>/dev/null
      rm -f "$PIDS"
      D=$(cat "$DATA_DIR/.current")
      echo "Recording stopped:"; ls -lh "$D"
    else
      echo "Nothing is recording."
    fi
    ;;

  list)
    ls -lh "$DATA_DIR"/*/ 2>/dev/null || echo "No recordings yet."
    echo
    echo "Copy everything to a Windows laptop (run in PowerShell, NOT in SSH):"
    echo "  scp -r $(whoami)@$(hostname).local:~/bms/data C:\\Users\\<name>\\Downloads\\bms_data"
    ;;

  *)
    sed -n '2,14p' "$0"
    ;;
esac
