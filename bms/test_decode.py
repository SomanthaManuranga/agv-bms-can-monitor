"""Check bms.dbc against frames captured in PCAN-View (24.11.2026),
compared with the professor's BatteryDataViewer screenshot."""
import cantools
db = cantools.database.load_file("bms.dbc")
frames = {
    0x174: "75 75 75 74 00 00 00 00",
    0x176: "C8 AA B4 AA D2 00 D5 00",
    0x17C: "3C 0E 3D 0E 3C 0E 37 0E",
    0x17D: "3B 0E 3A 0E 3A 0E 37 0E",
    0x17E: "3B 0E 3A 0E 3B 0E 38 0E",
    0x17F: "00 00 00 00 00 00 00 00",
}
for fid, hexdata in frames.items():
    m = db.get_message_by_frame_id(fid)
    print(f"0x{fid:03X} ({fid} dec) {m.name}:")
    for k, v in m.decode(bytes.fromhex(hexdata)).items():
        print(f"    {k:20s} = {round(v, 4)}")
