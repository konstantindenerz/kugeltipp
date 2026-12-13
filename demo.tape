# vhs demo.tape
# On a slow machine vhs drops frames; lower the framerate there.
# Then: gifsicle -b -O3 --lossy=40 --colors 64 docs/demo.gif
Output docs/demo.gif

Set FontSize 12
Set FontFamily "JetBrains Mono, DejaVu Sans Mono, Menlo"
Set Theme "Catppuccin Mocha"
Set Width 1120
Set Height 608
Set Padding 10
Set Framerate 15

Hide
Type "python3 tools/demo.py" Enter
Show
Sleep 38s
