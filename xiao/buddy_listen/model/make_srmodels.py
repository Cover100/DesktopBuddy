#!/usr/bin/env python3
"""Rebuild srmodels.bin for buddy_listen (ESP-SR 2.6.2, matches Arduino-ESP32 core 4.0.0).

Default contents = exactly what the core's own ESP-SR build expects:
  wn9_hiesp (wake word "Hi ESP"), mn7_en + fst (English MultiNet 7), vadnet1_medium (VAD).

Swap the wake word:   python3 make_srmodels.py --wake wn9_jarvis_tts
Use a local esp-sr:   python3 make_srmodels.py --esp-sr /path/to/esp-sr
Without --esp-sr it downloads espressif/esp-sr 2.6.2 from the ESP Component Registry (~190 MB, stdlib only).
Output: srmodels.bin next to this script. Then copy it into the core (see ../README.md, step 2).
"""
import argparse, os, shutil, sys, tempfile, urllib.request, zipfile

URL = "https://components-file.espressif.com/components/espressif/esp-sr/2.6.2/espressif__esp-sr-v2.6.2.zip"
HERE = os.path.dirname(os.path.abspath(__file__))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wake", default="wn9_hiesp", help="folder name under model/wakenet_model (wn9_* English models)")
    ap.add_argument("--esp-sr", help="path to an unpacked esp-sr 2.6.2 (skips the download)")
    ap.add_argument("--out", default=os.path.join(HERE, "srmodels.bin"))
    a = ap.parse_args()

    tmp = tempfile.mkdtemp(prefix="srmodels_")
    try:
        root = a.esp_sr
        if not root:
            z = os.path.join(tmp, "esp-sr.zip")
            print("downloading", URL)
            urllib.request.urlretrieve(URL, z)
            root = os.path.join(tmp, "esp-sr")
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    if n.startswith("model/"):
                        zf.extract(n, root)
        model = os.path.join(root, "model")
        picks = [("wakenet_model", a.wake), ("multinet_model", "mn7_en"), ("multinet_model", "fst"),
                 ("vadnet_model", "vadnet1_medium")]
        stage = os.path.join(tmp, "srmodels")
        os.makedirs(stage)
        for sub, name in picks:
            src = os.path.join(model, sub, name)
            if not os.path.isdir(src):
                sys.exit("missing model folder: " + src)
            shutil.copytree(src, os.path.join(stage, name))
        sys.path.insert(0, model)
        from pack_model import pack_models          # esp-sr's own packer
        pack_models(stage, "srmodels.bin")
        shutil.copyfile(os.path.join(stage, "srmodels.bin"), a.out)
        size = os.path.getsize(a.out)
        print("wrote %s (%d bytes, model partition holds %d)" % (a.out, size, 0x3E0000))
        if size > 0x3E0000:
            sys.exit("too big for the ESP SR 16M model partition")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    main()
