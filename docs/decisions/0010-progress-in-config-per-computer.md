# 10. Progress in the config directory, one file per computer

Training happens on more than one computer, for example a desktop and a
clockwork uConsole. Dotfiles are already synced with git, and progress in
`~/.local/share` was left behind. One shared file per keyboard would conflict
as soon as both computers trained between two syncs.

Decision: keep progress under `~/.config/kugeltipp/progress/<profile>/`, one
file per computer, named after the host (on macOS the local host name). Every
computer writes only its own file and reads all of them, merging: the highest
level, best and high score, the union of the lesson history, per day the
larger count, per key the statistics with the most hits, and the settings of
the file saved last. Files are written indented and sorted so that diffs stay
readable.

Consequences: no merge conflicts. Practice done on two computers on the same
day between syncs is partly lost: a day counts the larger of the two times,
and a key keeps the statistics of the computer with more hits. Old progress
is copied over from the data directory on the first run.
