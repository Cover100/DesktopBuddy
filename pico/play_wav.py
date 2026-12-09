import time
from machine import I2S, Pin

FILE = "hello.wav"   # 16 kHz, 16-bit, mono WAV saved on the Pico

f = open(FILE, "rb")
f.read(12)                       # skip RIFF/WAVE header
while True:                      # find the audio data chunk
    cid = f.read(4)
    size = int.from_bytes(f.read(4), "little")
    if cid == b"data":
        break
    f.read(size)

spk = I2S(0, sck=Pin(10), ws=Pin(11), sd=Pin(12),
          mode=I2S.TX, bits=16, format=I2S.MONO,
          rate=16000, ibuf=20000)

buf = bytearray(4096)
mv = memoryview(buf)
print("Playing", FILE)
while True:
    n = f.readinto(buf)
    if not n:
        break
    spk.write(mv[:n])
f.close()
time.sleep_ms(500)
spk.deinit()
print("Done")
