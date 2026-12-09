# Eye-concept generators

Python + Pillow scripts that render the five eye concepts (jelly, shape-shifters, orbit, one big eye, pixel spirit).

    pip install pillow numpy
    python3 build.py            # regenerates the GIFs in ../
    python3 -c "import build; build.build_sheets(); build.build_overview()"   # mood sheets + overview

jelly_host_test/ builds the C++ renderer from xiao/jelly_eyes/jelly_core.h on a PC and compares its frames with
jelly.py (moods, glance, blink stages and mood-change blends):  python3 jelly_host_test/compare.py
